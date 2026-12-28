from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Institution, User
from .models import BankQuestion, Examination, Question


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ExaminationTests(APITestCase):
    url = '/api/examinations/'

    def setUp(self):
        self.school = Institution.objects.create(name='North', code='N', contact_email='n@example.org')
        self.other = Institution.objects.create(name='South', code='S', contact_email='s@example.org')
        self.owner = self.account('owner', self.school)
        self.authenticate(self.owner)
        start = timezone.now().replace(microsecond=0) + timedelta(days=2)
        self.data = {
            'title': 'Final assessment', 'subject': 'Networks',
            'description': 'Written test', 'instructions': 'Read all questions.',
            'start_time': start.isoformat(), 'end_time': (start + timedelta(hours=2)).isoformat(),
            'duration_minutes': 120, 'pass_marks': '24.50', 'randomize_questions': True,
            'randomize_options': True, 'auto_submit': True, 'webcam_monitoring': True,
            'browser_monitoring': True,
        }

    def account(self, name, institution, role='EXAMINER'):
        return User.objects.create_user(username=name, institution=institution, role=role)

    def authenticate(self, user):
        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')

    def create(self):
        response = self.client.post(self.url, self.data, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.detail = f"{self.url}{response.data['id']}/"
        return Examination.objects.get(pk=response.data['id'])

    def test_draft_lifecycle(self):
        exam = self.create()
        self.assertEqual((exam.creator, exam.institution, exam.status), (self.owner, self.school, 'DRAFT'))
        response = self.client.get(self.detail)
        self.assertEqual(self.client.get(self.url).data, [response.data])
        for key, value in self.data.items():
            if not key.endswith('_time'):
                self.assertEqual(response.data[key], value)
        updated = self.client.patch(self.detail, {'title': 'Revised'}, format='json')
        self.assertEqual(updated.data['title'], 'Revised')
        self.assertEqual(self.client.put(self.detail, self.data, format='json').status_code, 200)
        self.assertEqual(self.client.delete(self.detail).status_code, 204)
        self.assertFalse(Examination.objects.exists())

    def test_isolation(self):
        self.create()
        for user in (self.account('peer', self.school), self.account('outsider', self.other)):
            self.authenticate(user)
            self.assert_hidden()
        self.owner.institution = self.other
        self.owner.save()
        self.authenticate(self.owner)
        self.assert_hidden()

    def assert_hidden(self):
        self.assertEqual(self.client.get(self.url).data, [])
        for method in ('get', 'patch', 'put', 'delete'):
            self.assertEqual(getattr(self.client, method)(self.detail).status_code, 404)
        self.assertEqual(Examination.objects.count(), 1)

    def test_roles(self):
        self.create()
        self.client.credentials()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        for user in (self.account('student', self.school, 'CANDIDATE'),
                     self.account('owner_admin', None, 'ADMIN'),
                     User.objects.create_superuser(username='root')):
            self.authenticate(user)
            self.assertEqual(self.client.get(self.url).status_code, 403)
            self.assertEqual(self.client.post(self.url, self.data, format='json').status_code, 403)
            self.assertEqual(self.client.delete(self.detail).status_code, 403)

    def test_live_access(self):
        self.create()
        self.school.is_active = False
        self.school.save()
        self.assertEqual(self.client.get(self.detail).status_code, 401)
        self.assertEqual(self.client.post(self.url, self.data, format='json').status_code, 401)
        self.authenticate(self.account('unassigned', None))
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_server_fields_and_publication(self):
        self.create()
        for key, value in [('creator', 99), ('institution', self.other.pk),
                           ('status', 'SCHEDULED'), ('total_marks', 100)]:
            data = {key: value}
            self.assertEqual(self.client.post(self.url, {**self.data, **data}, format='json').status_code, 400)
            self.assertEqual(self.client.patch(self.detail, data, format='json').status_code, 400)
        self.assertEqual(self.client.post(self.detail + 'publish/').status_code, 404)
        self.assertEqual(Examination.objects.get().status, 'DRAFT')

    def test_future_states_are_protected(self):
        exam = self.create()
        self.add_question(marks='25.00')
        for state in Examination.Status.values:
            if state != 'DRAFT':
                exam.status = state
                exam.save()
                self.assert_hidden()

    def test_schedule_and_marks(self):
        exam = self.create()
        for field, value in [
            ('title', '  '), ('subject', ''), ('pass_marks', 0), ('pass_marks', '-0.5'),
            ('duration_minutes', 0), ('duration_minutes', 121), ('duration_minutes', 1.5),
            ('start_time', timezone.now().isoformat()), ('end_time', self.data['start_time']),
            ('end_time', (exam.end_time - timedelta(seconds=1)).isoformat()),
        ]:
            with self.subTest(field=field, value=value):
                change = {field: value}
                self.assertEqual(self.client.post(self.url, {**self.data, **change}, format='json').status_code, 400)
                self.assertEqual(self.client.patch(self.detail, change, format='json').status_code, 400)
        self.assertEqual(self.client.patch(self.detail, {'duration_minutes': 90}, format='json').status_code, 200)

    def add_question(self, **changes):
        self.questions = self.detail + 'questions/'
        self.payload = {
            'text': 'Choose the first letter.', 'kind': 'SINGLE', 'options': ['A', 'B', 'C'],
            'correct_answers': [0], 'marks': '1.50', 'difficulty': 'EASY',
            'explanation': 'Private answer rationale', **changes,
        }
        response = self.client.post(self.questions, self.payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data['id']

    def test_questions_and_totals(self):
        exam = self.create()
        self.assertEqual(self.client.get(self.detail).data['total_marks'], '0.00')
        first = self.add_question()
        self.add_question(kind='MULTIPLE', correct_answers=[0, 2], marks='2.50')
        self.add_question(kind='TRUE_FALSE', options=['True', 'False'])
        detail = self.client.get(self.detail).data
        self.assertEqual((detail['question_count'], detail['total_marks']), (3, '5.50'))
        url = self.questions + str(first) + '/'
        self.assertEqual(self.client.get(url).data['source'], 'MANUAL')
        result = self.client.put(url, {**self.payload, 'marks': '3.00', 'correct_answers': [1]}, format='json')
        self.assertEqual(result.data['correct_answers'], [1])
        self.assertEqual(self.client.get(self.url).data[0]['total_marks'], '7.00')
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(self.detail).data['total_marks'], '4.00')
        self.assertEqual(list(exam.questions.values_list('position', flat=True)), [1, 2])

    def test_preview_is_allowlisted(self):
        self.create()
        self.add_question()
        preview = self.client.get(self.questions + 'preview/').data
        self.assertEqual(set(preview[0]), {'id', 'position', 'text', 'kind', 'options', 'marks'})
        self.assertEqual(preview[0]['options'], ['A', 'B', 'C'])
        self.assertNotIn('Private answer rationale', str(preview))
        self.assertNotIn('questions', self.client.get(self.detail).data)

    def test_question_validation(self):
        self.create()
        self.add_question()
        for change in [
            {'text': '   '}, {'options': ['A']}, {'options': ['A', ' a ']}, {'options': ['A', ' ']},
            {'options': [{'answer': True}, 'B']}, {'correct_answers': []}, {'correct_answers': [-1]},
            {'correct_answers': [3]}, {'correct_answers': [0, 2]}, {'kind': 'MULTIPLE'},
            {'kind': 'MULTIPLE', 'correct_answers': [0, 0]}, {'kind': 'TRUE_FALSE'},
            {'marks': 0}, {'marks': -1}, {'difficulty': 'INVALID'}, {'source': 'AI_PDF'},
            {'source_metadata': {}}, {'position': 4}, {'examination': 1},
        ]:
            with self.subTest(change=change):
                response = self.client.post(self.questions, {**self.payload, **change}, format='json')
                self.assertEqual(response.status_code, 400, response.data)

    def test_reorder_is_exact_and_scoped(self):
        exam = self.create()
        a, b, c = [self.add_question() for _ in range(3)]
        path = self.questions
        other = self.client.post(self.url, self.data, format='json').data
        other_url = self.url + str(other['id']) + '/questions/'
        foreign = self.client.post(other_url, self.payload, format='json').data['id']
        self.assertEqual(self.client.delete(path + str(foreign) + '/').status_code, 404)
        for ids in [[a, b], [a, a, c], [a, b, foreign]]:
            self.assertEqual(self.client.put(path + 'reorder/', {'ids': ids}, format='json').status_code, 400)
        self.assertEqual(list(exam.questions.values_list('pk', flat=True)), [a, b, c])
        self.assertEqual(self.client.put(path + 'reorder/', {'ids': [c, a, b]}, format='json').status_code, 204)
        self.assertEqual([q['id'] for q in self.client.get(path + 'preview/').data], [c, a, b])

    def test_marks_guard_and_draft_only_access(self):
        exam = self.create()
        question = self.add_question()
        exam.full_clean()
        exam.status = Examination.Status.SCHEDULED
        with self.assertRaises(ValidationError):
            exam.save()
        self.add_question(marks='23.00')
        exam.save()
        self.assert_questions_blocked(question, 404)

    def assert_questions_blocked(self, question, code):
        path = self.questions
        detail = f'{path}{question}/'
        self.assertEqual(self.client.get(path).status_code, code)
        self.assertEqual(self.client.get(path + 'preview/').status_code, code)
        self.assertEqual(self.client.get(detail).status_code, code)
        self.assertEqual(self.client.post(path, self.payload, format='json').status_code, code)
        self.assertEqual(self.client.put(detail, self.payload, format='json').status_code, code)
        self.assertEqual(self.client.put(path + 'reorder/', {'ids': [question]}, format='json').status_code, code)
        self.assertEqual(self.client.delete(detail).status_code, code)

    def test_question_access(self):
        self.create()
        question = self.add_question()
        self.client.credentials()
        self.assert_questions_blocked(question, 401)
        for user in [self.account('peer', self.school), self.account('other', self.other)]:
            self.authenticate(user)
            self.assert_questions_blocked(question, 404)
        for user in [self.account('student', self.school, 'CANDIDATE'), self.account('admin', None, 'ADMIN')]:
            self.authenticate(user)
            self.assert_questions_blocked(question, 403)
        self.owner.institution = self.other
        self.owner.save()
        self.authenticate(self.owner)
        self.assert_questions_blocked(question, 404)

    def test_half_mark_validation(self):
        self.create()
        question = self.add_question(marks='0.50')
        url = f'{self.questions}{question}/'
        for value in ['4.71', '24.79', '1.25', '0.01', '0', '-0.5', '1.501']:
            with self.subTest(value=value):
                draft = {**self.data, 'pass_marks': value}
                item = {**self.payload, 'marks': value}
                self.assertEqual(self.client.post(self.url, draft, format='json').status_code, 400)
                self.assertEqual(self.client.put(self.detail, draft, format='json').status_code, 400)
                self.assertEqual(self.client.patch(self.detail, {'pass_marks': value}, format='json').status_code, 400)
                self.assertEqual(self.client.post(self.questions, item, format='json').status_code, 400)
                self.assertEqual(self.client.put(url, item, format='json').status_code, 400)
        for value in ['0.5', '1', '1.5', '2', '2.5', '5.00']:
            self.assertEqual(self.client.patch(self.detail, {'pass_marks': value}, format='json').status_code, 200)
            self.assertEqual(self.client.put(url, {**self.payload, 'marks': value}, format='json').status_code, 200)

    def test_legacy_marks_preserved_until_corrected(self):
        exam = self.create()
        question = self.add_question()
        self.add_question(marks='2.50')
        # Simulate records saved before half-mark validation.
        Examination.objects.filter(pk=exam.pk).update(pass_marks='24.79')
        exam.questions.filter(pk=question).update(marks='4.71')
        url = f'{self.questions}{question}/'
        detail = self.client.get(self.detail).data
        self.assertEqual(detail['pass_marks'], '24.79')
        self.assertEqual(detail['total_marks'], '7.21')
        self.assertEqual(self.client.get(url).data['marks'], '4.71')
        self.assertEqual(self.client.patch(self.detail, {'pass_marks': '5'}, format='json').status_code, 200)
        exam.refresh_from_db()
        with self.assertRaises(ValidationError):
            exam.validate_publication_marks()
        corrected = {**self.payload, 'marks': '4.5'}
        self.assertEqual(self.client.put(url, corrected, format='json').status_code, 200)
        self.assertEqual(self.client.get(self.detail).data['total_marks'], '7.00')
        exam.validate_publication_marks()

    bank = '/api/question-bank/'
    entry = {
        'subject': 'Computing', 'topic': 'Logic', 'kind': 'SINGLE', 'difficulty': 'MEDIUM',
        'text': 'Select one.', 'options': ['Yes', 'No'], 'correct_answers': [0],
        'marks': '1.50', 'explanation': 'Private rationale',
    }

    def add_entry(self, **changes):
        result = self.client.post(self.bank, {**self.entry, **changes}, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        return result.data['id']

    def import_ids(self, ids, expected=201):
        result = self.client.post(self.detail + 'questions/import/', {'ids': ids}, format='json')
        self.assertEqual(result.status_code, expected, result.data)

    def test_bank_crud_and_filters_without_exam(self):
        key = self.add_entry()
        self.add_entry(subject='Math', topic='Sets', difficulty='HARD',
                       kind='MULTIPLE', correct_answers=[0, 1], text='Both')
        for field, value in [('subject', 'computing'), ('topic', 'Logic'), ('search', 'ONE'),
                             ('difficulty', 'MEDIUM'), ('kind', 'SINGLE')]:
            rows = self.client.get(self.bank, {field: value}).data
            self.assertEqual([row['id'] for row in rows], [key])
        self.assertEqual(self.client.get(self.bank, {'topic': 'Logic', 'subject': 'Math'}).data, [])
        url = f'{self.bank}{key}/'
        self.assertEqual(self.client.get(url).data['correct_answers'], [0])
        self.assertEqual(self.client.put(url, {**self.entry, 'topic': 'New'}, format='json').data['topic'], 'New')
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertFalse(Examination.objects.exists())

    def test_bank_validation(self):
        for change in [{'topic': ' '}, {'subject': ''}, {'marks': '4.71'}, {'marks': 0},
                       {'correct_answers': [4]}, {'kind': 'MULTIPLE'}, {'options': ['x', 'x']},
                       {'source': 'AI_PDF'}, {'approved_at': timezone.now()}, {'creator': 1},
                       {'institution': self.other.pk}, {'source_metadata': {'bank_id': 1}}]:
            with self.subTest(change=change):
                response = self.client.post(self.bank, {**self.entry, **change}, format='json')
                self.assertEqual(response.status_code, 400)

    def test_import_snapshot_and_duplicates(self):
        exam = self.create()
        self.add_question()
        a = self.add_entry()
        b = self.add_entry(kind='TRUE_FALSE', options=['True', 'False'], marks='2')
        c = self.add_entry(text='Third')
        self.import_ids([a, a], 400)
        self.import_ids([b, a])
        self.import_ids([c, a], 400)
        self.assertEqual(list(exam.questions.values_list('bank_question_id', flat=True)), [None, b, a])
        detail = self.client.get(self.detail).data
        self.assertEqual((detail['question_count'], detail['total_marks']), (3, '5.00'))
        url = f'{self.bank}{a}/'
        changes = dict(self.entry, text='Changed', options=['A', 'B'], correct_answers=[1], marks=7)
        self.assertEqual(self.client.put(url, changes, format='json').status_code, 200)
        self.assertEqual(self.client.delete(url).status_code, 204)
        snapshot = exam.questions.get(position=3)
        self.assertEqual(snapshot.text, self.entry['text'])
        self.assertEqual(snapshot.options, ['Yes', 'No'])
        self.assertEqual(snapshot.answer_key.correct_answers, [0])
        self.assertEqual(snapshot.answer_key.explanation, 'Private rationale')
        self.assertEqual(snapshot.source_metadata['bank_id'], a)
        self.assertEqual(self.client.get(self.detail).data['total_marks'], '5.00')
        self.assertNotIn('bank_question', self.client.get(self.questions + 'preview/').data[-1])

    def test_save_to_bank_and_import_in_another_exam(self):
        exam = self.create()
        key = self.add_question()
        url = self.questions + str(key) + '/save-to-bank/'
        data = {'topic': 'Letters', 'subject': 'English'}
        result = self.client.post(url, data, format='json')
        self.assertEqual(result.status_code, 201)
        self.assertEqual(self.client.post(url, data, format='json').status_code, 400)
        self.import_ids([result.data['id']], 400)
        self.create()
        self.import_ids([result.data['id']])
        exam.delete()
        self.assertEqual(Question.objects.get().answer_key.explanation, self.payload['explanation'])
        self.assertEqual(BankQuestion.objects.count(), 1)

    def test_bank_authorization(self):
        exam = self.create()
        question = self.add_question()
        key = self.add_entry()
        url = f'{self.bank}{key}/'
        save = self.questions + str(question) + '/save-to-bank/'
        self.client.credentials()
        self.assertEqual(self.client.get(self.bank).status_code, 401)
        for role in ['ADMIN', 'CANDIDATE']:
            self.authenticate(self.account(role, self.school, role))
            self.assertEqual(self.client.get(self.bank).status_code, 403)
            self.assertEqual(self.client.post(self.bank, self.entry, format='json').status_code, 403)
            self.import_ids([key], 403)
        for user in [self.account('peer', self.school), self.account('external', self.other)]:
            self.authenticate(user)
            self.assertEqual(self.client.get(self.bank).data, [])
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.put(url, self.entry, format='json').status_code, 404)
            self.assertEqual(self.client.delete(url).status_code, 404)
            self.assertEqual(self.client.post(save).status_code, 404)
            foreign = self.add_entry()
            self.import_ids([foreign], 404)
            self.authenticate(self.owner)
            self.import_ids([key, foreign], 400)
        self.assertEqual(exam.questions.count(), 1)
        self.owner.institution = self.other
        self.owner.save()
        self.assertEqual(self.client.get(self.bank).data, [])

    def test_bank_approval_and_draft_only(self):
        exam = self.create()
        question = self.add_question(marks=25)
        key = self.add_entry()
        BankQuestion.objects.filter(pk=key).update(source='AI_PDF')
        self.assertEqual(self.client.get(self.bank).data, [])
        self.import_ids([key], 400)
        BankQuestion.objects.filter(pk=key).update(approved_at=timezone.now())
        self.import_ids([key])
        exam.status = Examination.Status.SCHEDULED
        exam.save()
        self.import_ids([key], 404)
        self.assertEqual(self.client.post(self.questions + str(question) + '/save-to-bank/').status_code, 404)
