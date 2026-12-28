import json
from unittest.mock import patch

import httpx2
from django.test import override_settings
from rest_framework.test import APITestCase

from accounts.models import Institution, User
from .generation import GenerationRequest, windows
from .gemini import GeminiProvider
from .models import (BankQuestion, GeneratedDraft, GenerationRun, MaterialPage,
                     Question, StudyMaterial)


TEXT = ('Plants absorb sunlight using chlorophyll. Mitochondria produce energy in cells. '
        'Oxygen is released during photosynthesis. Roots absorb water from soil. '
        'Leaves exchange gases through stomata. Carbon dioxide enters through stomata.')
STEMS = [
    'Which pigment captures sunlight in plants?', 'Identify organelles responsible for energy production.',
    'Photosynthesis releases oxygen.', 'Where does a plant obtain water?',
    'Select the structures involved in exchanging gases.', 'Carbon dioxide enters through stomata.',
]


def question(**changes):
    return dict({
        'text': STEMS[0], 'options': ['Chlorophyll', 'Water'], 'correct_answers': [0],
        'kind': 'SINGLE', 'difficulty': 'EASY', 'marks': 1.5, 'topic': 'Plants',
        'explanation': 'Plants absorb sunlight using chlorophyll.',
        'references': [{'page': 2, 'quote': 'Plants absorb sunlight using chlorophyll.'}],
    }, **changes)


def response(*items):
    return json.dumps({'insufficient': False, 'questions': items})


@override_settings(GEMINI_API_KEY='mock-key', GEMINI_FREE_TIER_CONFIRMED=True,
                   GEMINI_MODEL='gemini-3.8-flash')
class GenerationTests(APITestCase):
    def setUp(self):
        self.school = Institution.objects.create(name='School', code='N', contact_email='a@example.org')
        self.user = User.objects.create_user(username='owner', role='EXAMINER', institution=self.school)
        self.client.force_authenticate(self.user)
        self.pdf = StudyMaterial.objects.create(
            creator=self.user, institution=self.school, filename='botany.pdf', original=b'test',
            page_count=2, status='PARTIAL', subject='Science', topic='Plants',
            question_count=1, difficulty='EASY', marks_per_question='1.50',
        )
        MaterialPage.objects.create(material=self.pdf, number=2, text=TEXT)
        self.path = f'/api/study-materials/{self.pdf.pk}/'
        self.url = self.path + 'generations/'
        # All tests fail closed even if a real local .env exists.
        blocker = patch('socket.socket.connect', side_effect=AssertionError('Network disabled'))
        blocker.start()
        self.addCleanup(blocker.stop)

    def post(self):
        return self.client.post(self.url, {'consent': True}, format='json')

    def test_sdk_contract_and_snapshot(self):
        def send(client, request, **kwargs):
            payload = json.loads(request.content)
            self.assertEqual(payload['model'], 'gemini-3.8-flash')
            self.assertFalse(payload['store'])
            self.assertEqual(payload['response_format']['mime_type'], 'application/json')
            self.assertIn('schema', payload['response_format'])
            self.assertEqual(json.loads(payload['input'])['sources'][0]['page'], 2)
            return httpx2.Response(200, request=request, json={
                'id': 'mock', 'status': 'completed', 'model': payload['model'],
                'steps': [{'type': 'model_output', 'content': [{'type': 'text', 'text': response(question())}]}],
            })
        with patch('httpx2.Client.send', send):
            result = self.post()
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data['drafts'][0]['review_status'], 'PENDING')
        self.assertEqual(result.data['drafts'][0]['references'][0]['page'], 2)
        self.client.patch(self.path, {'topic': 'Other'}, format='json')
        history = self.client.get(self.url)
        self.assertEqual(history.data[0]['preferences']['topic'], 'Plants')
        self.assertNotIn('mock-key', str(history.data))
        self.assertFalse(BankQuestion.objects.exists())
        self.assertFalse(Question.objects.exists())

    @patch.object(GeminiProvider, '_call')
    def test_malformed_or_unsupported(self, call):
        for bad in [
            'invalid', '{"insufficient":true,"questions":[]}', response(), response(question(extra='x')),
            response(question(marks=4.71)), response(question(topic='unrelated')),
            response(question(difficulty='HARD')), response(question(correct_answers=[2])),
            response(question(options=['same', 'Same'])), response(question(explanation='')),
            response(question(references=[{'page': 1, 'quote': TEXT}])),
            response(question(references=[{'page': 2, 'quote': 'Invented evidence.'}])),
            response(question(kind='TRUE_FALSE')), response(question(text='')),
            response(question(text='What is the capital of France?', options=['Paris','Tokyo'])),
        ]:
            call.return_value = bad
            self.assertEqual(self.post().status_code, 422)
        self.assertFalse(GeneratedDraft.objects.exists())

    @patch.object(GeminiProvider, '_call')
    def test_mixed_batches_and_progress(self, call):
        self.client.patch(self.path, dict(question_count=6, kind='MIXED', difficulty='MIXED', topic=''), format='json')
        MaterialPage.objects.create(material=self.pdf, number=1, text=TEXT * 100)
        def build(batch):
            offset = len(batch['avoid'])
            if offset:
                self.assertEqual(GenerationRun.objects.get().progress, 5)
            source = batch['sources'][0]
            items = []
            for idx, slot in enumerate(batch['slots']):
                item = question(**slot, text=STEMS[offset + idx], references=[{'page': source['page'], 'quote': TEXT}])
                if slot['kind'] == 'MULTIPLE':
                    item.update(options=['First', 'Second', 'Third'], correct_answers=[0, 1])
                if slot['kind'] == 'TRUE_FALSE':
                    item.update(options=['True', 'False'])
                items.append(item)
            return response(*items)
        call.side_effect = build
        result = self.post()
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(len(result.data['drafts']), 6)
        self.assertEqual(call.call_count, 2)
        self.assertEqual({q.kind for q in GeneratedDraft.objects.all()}, {'SINGLE', 'MULTIPLE', 'TRUE_FALSE'})
        self.assertEqual({q.difficulty for q in GeneratedDraft.objects.all()}, {'EASY', 'MEDIUM', 'HARD'})

    @patch.object(GeminiProvider, '_call')
    def test_duplicates_and_no_partial_results(self, call):
        self.client.patch(self.path, {'question_count': 2}, format='json')
        for text in [STEMS[0], STEMS[0].upper() + '!', 'Which pigment captures sunlight in a plant?']:
            call.return_value = response(question(), question(text=text))
            self.assertEqual(self.post().status_code, 422)
        self.client.patch(self.path, {'question_count': 6}, format='json')
        call.side_effect = [response(*(question(text=t) for t in STEMS[:5])), 'bad-json']
        self.assertEqual(self.post().status_code, 422)
        self.assertFalse(GeneratedDraft.objects.exists())

    @patch('examinations.gemini.time.sleep')
    @patch.object(GeminiProvider, '_call')
    def test_provider_failures(self, call, sleep):
        for code, attempts, message in [(429, 1, 'quota'), (403, 1, 'credentials'), (503, 3, 'overloaded'),
                                        (404, 1, 'unavailable'), (408, 3, 'timed out')]:
            failure = TimeoutError() if code == 408 else Exception('mock-key ' + TEXT)
            failure.status_code = code
            call.reset_mock()
            call.side_effect = failure
            result = self.post()
            self.assertEqual(call.call_count, attempts)
            self.assertIn(message, result.data['detail'])
            self.assertNotIn('mock-key', str(result.data))
            self.assertNotIn(TEXT, str(result.data))
        call.side_effect = [TimeoutError(), response(question())]
        self.assertEqual(self.post().status_code, 201)

    @patch.object(GeminiProvider, '_call')
    def test_config_consent_and_lock(self, call):
        self.assertEqual(self.client.post(self.url, {}, format='json').status_code, 400)
        for config in [{'GEMINI_MODEL': 'paid-only'}, {'GEMINI_FREE_TIER_CONFIRMED': False}, {'GEMINI_API_KEY': ''}]:
            with override_settings(**config):
                self.assertEqual(self.post().status_code, 503)
        GenerationRun.objects.create(material=self.pdf, model_name='mock', provider='mock', preferences={})
        self.assertEqual(self.post().status_code, 409)
        self.assertEqual(self.client.delete(self.path).status_code, 400)
        self.assertEqual(self.client.patch(self.path, {'topic': 'change'}, format='json').status_code, 400)
        call.assert_not_called()

    @patch.object(GeminiProvider, '_call', return_value=response(question()))
    def test_isolation(self, call):
        self.assertEqual(self.post().status_code, 201)
        other = Institution.objects.create(name='Other', code='S', contact_email='o@example.org')
        for name, school, role, expected in [('peer', self.school, 'EXAMINER', 404),
                                            ('other', other, 'EXAMINER', 404),
                                            ('student', self.school, 'CANDIDATE', 403),
                                            ('admin', None, 'ADMIN', 403)]:
            self.client.force_authenticate(User.objects.create_user(username=name, institution=school, role=role))
            self.assertEqual(self.client.get(self.url).status_code, expected)
            self.assertEqual(self.post().status_code, expected)
        self.user.institution = other
        self.user.save()
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(call.call_count, 1)

    @patch.object(GeminiProvider, '_call')
    def test_insufficient_source(self, call):
        self.pdf.pages.update(text='Too little')
        self.assertEqual(self.post().status_code, 422)
        call.assert_not_called()

    def test_chunk_budget_and_late_topic(self):
        self.pdf.pages.all().delete()
        for page in range(1, 25):
            text = 'a' * 3900 + (' chlorophyll' if page == 23 else '')
            MaterialPage.objects.create(material=self.pdf, number=page, text=text)
        self.pdf.topic = ''
        request = GenerationRequest.from_material(self.pdf)
        batch = windows(request, 1)[0]
        self.assertEqual(batch[-1]['page'], 24)
        self.assertLessEqual(sum(len(p['text']) for p in batch), 24000)
        self.pdf.topic = 'chlorophyll'
        batch = windows(GenerationRequest.from_material(self.pdf), 1)[0]
        self.assertEqual(batch[0]['page'], 23)
