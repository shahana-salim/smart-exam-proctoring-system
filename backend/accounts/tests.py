from django.test import override_settings
from rest_framework.test import APITestCase

from .models import Enquiry, Institution, User


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PlatformTests(APITestCase):
    credentials = dict(username='operator', password='River!394Oak')
    school = dict(name='North College', code='north', contact_email='office@example.org')
    member = dict(username='staff', email='staff@example.org', role='EXAMINER')

    def setUp(self):
        self.admin = User.objects.create_superuser(**self.credentials)
        self.org = Institution.objects.create(**{**self.school, 'code': 'NORTH'})

    def login(self, **data):
        self.client.credentials()
        response = self.client.post('/api/auth/login/', data or self.credentials)
        if 'access' in response.data:
            self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + response.data['access'])
        return response

    def test_superuser_and_refresh(self):
        tokens = self.login().data
        self.assertEqual(self.client.get('/api/auth/profile/').data['role'], 'ADMIN')
        self.assertIn('access', self.client.post('/api/auth/token/refresh/', {'refresh': tokens['refresh']}).data)
        self.assertEqual(self.client.get('/api/institutions/').status_code, 200)

    def test_registration_removed(self):
        self.assertEqual(self.client.post('/api/auth/register/', self.member).status_code, 404)
        self.assertEqual(self.client.post('/api/auth/login/', self.member).status_code, 400)
        self.assertEqual(self.login(username='operator', password='wrong').status_code, 401)
        self.assertEqual(User.objects.count(), 1)

    def test_admin_boundary(self):
        paths = ['/api/institutions/', '/api/members/', '/api/admin/enquiries/']
        for role in [None, 'CANDIDATE', 'EXAMINER']:
            if role:
                self.client.force_authenticate(User.objects.create_user(
                    username=role, role=role, institution=self.org))
            status = 403 if role else 401
            for path in paths:
                self.assertEqual(self.client.get(path).status_code, status)
            for path in ['/api/institutions/', '/api/members/', '/api/auth/examiners/']:
                self.assertEqual(self.client.post(path, {}).status_code, status)
            self.assertEqual(self.client.patch(f'/api/institutions/{self.org.pk}/', {}).status_code, status)
            self.assertEqual(self.client.put('/api/members/1/assign/', {}).status_code, status)

    def test_institution_management(self):
        self.client.force_authenticate(User.objects.create_user(username='platform', role='ADMIN'))
        path = '/api/institutions/'
        self.assertEqual(self.client.post(path, self.school).status_code, 400)
        response = self.client.post(path, {**self.school, 'code': 'second'})
        self.assertEqual(response.status_code, 201)
        detail = path + str(response.data['id']) + '/'
        self.assertEqual(self.client.get(detail).data['code'], 'SECOND')
        self.assertEqual(self.client.patch(detail, {'name': 'Updated'}).data['name'], 'Updated')
        self.assertEqual(self.client.delete(detail).status_code, 405)

    def test_provision_and_first_login(self):
        self.login()
        issued = []
        for role in ['EXAMINER', 'CANDIDATE']:
            data = {**self.member, 'role': role, 'username': role, 'institution': self.org.pk}
            response = self.client.post('/api/members/', data)
            self.assertEqual(response.status_code, 201)
            self.assertIn('no-store', response['Cache-Control'])
            issued.append(response.data['temporary_password'])
            self.assertNotIn('temporary_password', self.client.get('/api/members/').data[0])
            user = User.objects.get(username=role)
            self.assertTrue(user.check_password(issued[-1]))
            credentials = dict(username=role, password=issued[-1])
            self.assertEqual(self.login(**credentials).data, {'must_change_password': True})
            self.assertEqual(self.client.get('/api/auth/profile/').status_code, 401)
            for invalid in [issued[-1], '12345678']:
                self.assertEqual(self.login(**credentials, new_password=invalid).status_code, 400)
            self.assertIn('access', self.login(**credentials, new_password='Maple!874Lake').data)
            self.assertEqual(self.client.get('/api/auth/profile/').data['role'], role)
            self.assertEqual(self.login(**credentials).status_code, 401)
            self.login()
        self.assertNotEqual(*issued)

    def test_deactivation_blocks_existing_tokens(self):
        User.objects.create_user(username='student', password='sample', institution=self.org)
        credentials = dict(username='student', password='sample')
        tokens = self.login(**credentials).data
        self.login()
        self.assertEqual(self.client.patch(f'/api/institutions/{self.org.pk}/',
                                           {'is_active': False}).status_code, 200)
        self.assertEqual(self.client.post('/api/members/', {
            **self.member, 'institution': self.org.pk}).status_code, 400)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + tokens['access'])
        self.assertEqual(self.client.get('/api/auth/profile/').status_code, 401)
        self.assertEqual(self.client.post('/api/auth/token/refresh/', {'refresh': tokens['refresh']}).status_code, 401)
        self.assertEqual(self.login(**credentials).status_code, 401)

    def test_legacy_assignment(self):
        user = User.objects.create_user(username='legacy', password='sample')
        credentials = dict(username='legacy', password='sample')
        self.assertEqual(self.login(**credentials).status_code, 401)
        self.login()
        path = f'/api/members/{user.pk}/assign/'
        data = {'institution': self.org.pk}
        self.assertEqual(self.client.put(path, data).status_code, 200)
        self.assertEqual(self.client.put(path, data).status_code, 404)
        self.assertEqual(self.client.put(f'/api/members/{self.admin.pk}/assign/', data).status_code, 404)
        self.assertIn('access', self.login(**credentials).data)

    def test_provisioning_constraints(self):
        self.login()
        self.assertEqual(self.client.post('/api/members/', self.member).status_code, 400)
        data = {**self.member, 'institution': self.org.pk, 'role': 'ADMIN'}
        self.assertEqual(self.client.post('/api/members/', data).status_code, 400)
        response = self.client.post('/api/auth/examiners/', data)
        self.assertEqual(response.data['role'], 'EXAMINER')
        self.assertEqual(self.client.post('/api/auth/examiners/', data).status_code, 400)

    def test_enquiry_does_not_create_accounts(self):
        data = dict(institution_name='College', email='office@example.org', message='Please contact us.')
        self.assertEqual(self.client.post('/api/enquiries/', data).status_code, 201)
        self.assertEqual(self.client.get('/api/enquiries/').status_code, 405)
        self.assertEqual(Enquiry.objects.count(), 1)
        self.assertEqual(User.objects.count(), 1)
        self.login()
        self.assertEqual(self.client.get('/api/admin/enquiries/').data[0]['message'], data['message'])
