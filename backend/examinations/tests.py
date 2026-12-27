from datetime import timedelta

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Institution, User
from .models import Examination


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
