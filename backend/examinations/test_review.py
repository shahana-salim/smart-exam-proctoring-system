from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Institution, User
from .gemini import GeminiProvider
from .models import (BankQuestion, DraftVersion, Examination, GeneratedDraft, GenerationRun,
                     MaterialPage, Question, StudyMaterial)
from .test_generation import TEXT, question, response


@override_settings(GEMINI_API_KEY='mock', GEMINI_FREE_TIER_CONFIRMED=True,
                   GEMINI_MODEL='gemini-3.6-flash')
class ReviewTests(APITestCase):
    def setUp(self):
        mock = patch.object(GeminiProvider, '_call')
        self.call = mock.start()
        self.addCleanup(mock.stop)
        self.org = Institution.objects.create(name='School', code='ONE', contact_email='a@example.org')
        self.other = Institution.objects.create(name='Other', code='TWO', contact_email='b@example.org')
        self.user = self.person('owner')
        self.login(self.user)
        self.pdf = StudyMaterial.objects.create(
            creator=self.user, institution=self.org, filename='plants.pdf', original=b'private',
            subject='Changed after generating', page_count=2, status='EXTRACTED',
        )
        MaterialPage.objects.create(material=self.pdf, number=1, text='Unrelated page')
        MaterialPage.objects.create(material=self.pdf, number=2, text=TEXT)
        self.run_row = GenerationRun.objects.create(
            material=self.pdf, preferences={'subject': 'Science'}, status='COMPLETE',
            provider='Google Gemini', model_name='gemini-3.6-flash',
        )
        self.a = self.run_row.drafts.create(**question())
        self.b = self.run_row.drafts.create(**question(text='Which organelles make energy?', marks=2))
        self.base = f'/api/generation-runs/{self.run_row.pk}/'
        self.versions = self.base + f'questions/{self.a.pk}/versions/'
        self.changes = question(text='Edited statement', kind='TRUE_FALSE', options=['True', 'False'],
                                correct_answers=[1], topic='Energy', difficulty='HARD', marks=2.5)
        self.changes.pop('references')
        self.exam = Examination.objects.create(
            creator=self.user, institution=self.org, title='Botany', subject='Science',
            start_time=timezone.now() + timedelta(days=1), end_time=timezone.now() + timedelta(days=2),
            duration_minutes=30, pass_marks=1,
        )

    def person(self, name, role='EXAMINER', org=None):
        return User.objects.create_user(username=name, role=role, institution=org or self.org)

    def login(self, user):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + str(RefreshToken.for_user(user).access_token))

    def post(self, op, *items, **attrs):
        selected = []
        for row in items or [self.a]:
            row.refresh_from_db()
            selected.append({'id': row.pk, 'revision': row.revision, 'review_status': row.review_status})
        return self.client.post(self.base + 'review/', {
            'operation': op, 'selection': selected, **attrs,
        }, format='json')

    def test_review_edit_versions_and_stale_approval(self):
        result = self.post('approve', self.a, self.b)
        self.assertEqual(result.status_code, 200, result.data)
        for invalid in [{'marks': 4.71}, {'correct_answers': [2]}, {'references': []}, {'text': ' '}]:
            self.assertEqual(self.post('edit', changes={**self.changes, **invalid}).status_code, 400)
        self.assertEqual(self.post('edit', changes=self.changes).status_code, 200)
        self.a.refresh_from_db()
        self.assertEqual((self.a.review_status, self.a.origin, self.a.revision), ('PENDING', 'EDITED', 2))
        self.assertEqual(self.a.references, question()['references'])
        original = self.client.get(self.versions).data[0]
        self.assertEqual(original['text'], question()['text'])
        self.assertEqual(original['review_status'], 'APPROVED')
        stale = {'id': self.a.pk, 'revision': 1, 'review_status': 'PENDING'}
        self.assertEqual(self.post('approve', selection=[stale]).status_code, 400)
        self.assertEqual(self.post('reject', self.a, self.b).status_code, 200)
        self.assertEqual(GeneratedDraft.objects.filter(review_status='REJECTED').count(), 2)
        self.assertEqual(self.post('bank').status_code, 400)
        self.assertEqual(self.post('exam', exam_id=self.exam.pk).status_code, 400)

    def test_regeneration(self):
        self.post('approve')
        self.assertEqual(self.post('regenerate').status_code, 400)
        self.call.assert_not_called()
        self.call.return_value = response(question(text='How do plants capture sunlight?'))
        result = self.post('regenerate', consent=True, feedback='Use a more precise stem')
        self.assertEqual(result.status_code, 200, result.data)
        batch = self.call.call_args.args[0]
        self.assertEqual(batch['feedback'], 'Use a more precise stem')
        self.assertEqual([s['page'] for s in batch['sources']], [2])
        self.assertEqual(len(batch['slots']), 1)
        self.a.refresh_from_db()
        self.assertEqual((self.a.review_status, self.a.origin), ('PENDING', 'REGENERATED'))
        self.assertEqual(self.a.versions.get().snapshot['text'], question()['text'])
        self.assertEqual(self.b.versions.count(), 0)
        self.post('edit', changes=self.changes)
        self.assertEqual(len(self.client.get(self.versions).data), 2)

    def test_failed_regeneration_keeps_approved_original(self):
        self.post('approve')
        for bad in ['not-json', response(question(text=self.b.text)), response(question()),
                    response(question(references=[{'page': 1, 'quote': TEXT}]))]:
            self.call.return_value = bad
            self.assertEqual(self.post('regenerate', consent=True).status_code, 400)
        with override_settings(GEMINI_FREE_TIER_CONFIRMED=False):
            self.assertEqual(self.post('regenerate', consent=True).status_code, 400)
        self.a.refresh_from_db()
        self.assertEqual(self.a.text, question()['text'])
        self.assertEqual(self.a.review_status, 'APPROVED')
        self.assertIsNone(self.a.regenerating_at)
        self.assertFalse(DraftVersion.objects.exists())

    def test_snapshot_imports_and_deletion(self):
        self.post('approve', self.a, self.b)
        result = self.post('bank', self.a, self.b)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertTrue(result.data['run']['drafts'][0]['bank_id'])
        result = self.post('exam', self.b, self.a, exam_id=self.exam.pk)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['exam']['question_count'], 2)
        self.assertEqual(float(result.data['exam']['total_marks']), 3.5)
        self.assertEqual(result.data['run']['drafts'][0]['exam_ids'], [self.exam.pk])
        self.assertEqual(self.post('bank').status_code, 400)
        self.assertEqual(self.post('exam', exam_id=self.exam.pk).status_code, 400)
        self.post('edit', changes=self.changes)
        self.assertEqual(self.client.delete(f'/api/study-materials/{self.pdf.pk}/').status_code, 204)
        self.assertFalse(GeneratedDraft.objects.exists())
        for snapshot in [BankQuestion.objects.get(origin_draft_id=self.a.pk), self.exam.questions.get(position=2)]:
            self.assertEqual(snapshot.text, question()['text'])
            self.assertEqual(snapshot.source_metadata['references'], question()['references'])
            self.assertEqual(snapshot.source_metadata['subject'], 'Science')
        self.assertEqual(self.exam.questions.get(position=2).answer_key.correct_answers, [0])
        self.assertEqual(self.exam.status, 'DRAFT')

    def test_cross_path_duplicates_and_all_or_nothing(self):
        self.post('approve')
        self.assertEqual(self.post('bank', self.a, self.b).status_code, 400)
        self.assertEqual(self.post('exam', self.a, self.b, exam_id=self.exam.pk).status_code, 400)
        self.assertFalse(BankQuestion.objects.exists())
        self.assertFalse(Question.objects.exists())
        self.post('approve', self.b)
        self.post('bank')
        url = f'/api/examinations/{self.exam.pk}/questions/'
        data = {'ids': [BankQuestion.objects.get().pk]}
        self.assertEqual(self.client.post(url + 'import/', data, format='json').status_code, 201)
        self.assertEqual(self.post('exam', self.b, self.a, exam_id=self.exam.pk).status_code, 400)
        self.assertEqual(self.exam.questions.count(), 1)
        self.post('exam', self.b, exam_id=self.exam.pk)
        self.post('bank', self.b)
        data = {'ids': [BankQuestion.objects.get(origin_draft_id=self.b.pk).pk]}
        self.assertEqual(self.client.post(url + 'import/', data, format='json').status_code, 400)

    def test_invalid_second_item_rolls_back(self):
        self.post('approve', self.a, self.b)
        self.run_row.drafts.filter(pk=self.b.pk).update(correct_answers=[99])
        self.assertEqual(self.post('bank', self.a, self.b).status_code, 400)
        self.assertEqual(self.post('exam', self.a, self.b, exam_id=self.exam.pk).status_code, 400)
        self.assertFalse(BankQuestion.objects.exists())
        self.assertFalse(Question.objects.exists())

    def test_only_owned_draft_targets(self):
        self.post('approve')
        for changes in [dict(status='SCHEDULED'), dict(status='DRAFT', institution=self.other),
                        dict(institution=self.org, creator=self.person('peer'))]:
            Examination.objects.filter(pk=self.exam.pk).update(**changes)
            self.assertEqual(self.post('exam', exam_id=self.exam.pk).status_code, 404)
        self.assertFalse(Question.objects.exists())

    def test_isolation(self):
        self.client.credentials()
        self.assertEqual(self.post('approve').status_code, 401)
        for user, expected in [(self.person('peer'), 404), (self.person('other', org=self.other), 404),
                               (self.person('admin', 'ADMIN'), 403), (self.person('student', 'CANDIDATE'), 403)]:
            self.login(user)
            self.assertEqual(self.client.get(self.versions).status_code, expected)
            for op in ['edit', 'approve', 'reject', 'bank', 'exam', 'regenerate']:
                with self.subTest(user=user.username, op=op):
                    result = self.post(op, changes=self.changes, exam_id=self.exam.pk, consent=True)
                    self.assertEqual(result.status_code, expected)
        self.call.assert_not_called()
        self.login(self.user)
        self.user.institution = self.other
        self.user.save()
        self.assertEqual(self.post('approve').status_code, 404)
