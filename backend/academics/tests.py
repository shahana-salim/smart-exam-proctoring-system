from django.db.models import ProtectedError
from rest_framework.test import APITestCase

from accounts.models import Institution, User
from .models import Department, Programme, Batch, Semester, Subject


class AcademicTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser(username='owner')
        cls.school = Institution.objects.create(name='North', code='N')
        cls.other = Institution.objects.create(name='South', code='S')
        cls.root = f'/api/institutions/{cls.school.pk}/academics/'
        cls.dep = Department.objects.create(institution=cls.school, name='Computing', code='CO')
        cls.programme = Programme.objects.create(department=cls.dep, name='Diploma', code='D',
                                                 duration_months=18, semester_count=3)
        cls.sem = Semester.objects.create(programme=cls.programme, number=1, name='First')
        cls.batch = dict(programme=cls.programme.pk, name='Spring', admission_year=2026,
                         completion_year=2027, current_semester=cls.sem.pk)

    def setUp(self):
        self.client.force_authenticate(self.owner)

    def post(self, resource, data, expected=201):
        response = self.client.post(self.root + resource + '/', data, format='json')
        self.assertEqual(response.status_code, expected, response.data)
        return response.data

    def patch(self, resource, pk, data, expected=200):
        response = self.client.patch(f'{self.root}{resource}/{pk}/', data, format='json')
        self.assertEqual(response.status_code, expected, response.data)
        return response.data

    def test_permissions(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.root).status_code, 401)
        for role in ['EXAMINER', 'CANDIDATE']:
            user = User.objects.create(username=role, role=role, institution=self.school, is_staff=True)
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(self.root).status_code, 403)
            self.post('batches', self.batch, 403)
            self.patch('departments', self.dep.pk, {'is_active': False}, 403)

    def test_generation_and_edit(self):
        dep = self.post('departments', dict(name='Arts', code='ar'))
        data = dict(department=dep['id'], name='Certificate', code='C', duration_months=9,
                    semester_count=2, generate_semesters=True)
        programme = self.post('programmes', data)
        semesters = Semester.objects.filter(programme=programme['id'])
        self.assertEqual(list(semesters.values_list('number', flat=True)), [1, 2])
        self.patch('programmes', programme['id'], {'semester_count': 1}, 400)
        self.patch('programmes', programme['id'], {'duration_months': 0}, 400)
        self.patch('programmes', programme['id'], {'department': self.dep.pk}, 400)
        self.patch('semesters', semesters.first().pk, {'name': 'Foundation'})
        self.post('semesters', dict(programme=programme['id'], name='Third', number=3), 400)
        self.post('programmes', {**data, 'code': 'c'}, 400)
        self.post('programmes', {**data, 'code': 'Z', 'semester_count': 101}, 400)
        self.assertEqual(semesters.count(), 2)

    def test_duplicates_and_curriculum_reuse(self):
        self.post('departments', dict(name='Other', code=' co '), 400)
        self.post('semesters', dict(name='Duplicate', programme=self.programme.pk, number=1), 400)
        second = self.post('semesters', dict(name='Next', programme=self.programme.pk, number=2))
        self.patch('semesters', second['id'], {'number': 1}, 400)
        subject = dict(semester=self.sem.pk, name='Logic', code='L')
        self.post('subjects', subject)
        self.post('subjects', {**subject, 'code': 'l'}, 400)
        self.post('subjects', {**subject, 'semester': second['id']})
        first = self.post('batches', self.batch)
        self.post('batches', {**self.batch, 'name': 'spring'}, 400)
        self.post('batches', {**self.batch, 'name': 'Autumn'})
        self.patch('batches', first['id'], {'current_semester': second['id']})
        self.assertEqual(Batch.objects.get(name='Autumn').current_semester, self.sem)
        self.assertEqual(Subject.objects.count(), 2)

    def test_invalid_batch(self):
        other = Programme.objects.create(department=self.dep, name='Other', code='O',
                                         duration_months=8, semester_count=1)
        sem = Semester.objects.create(programme=other, number=1, name='Other')
        for changes in [dict(admission_year=999), dict(completion_year=10000),
                        dict(completion_year=2025), dict(current_semester=sem.pk)]:
            self.post('batches', {**self.batch, **changes}, 400)
        batch = self.post('batches', self.batch)
        self.patch('batches', batch['id'], {'current_semester': sem.pk}, 400)
        self.patch('batches', batch['id'], {'admission_year': 2030}, 400)

    def test_institution_scope(self):
        foreign = Department.objects.create(institution=self.other, name='Other', code='CO')
        programme = Programme.objects.create(department=foreign, name='Diploma', code='D',
                                             duration_months=18, semester_count=3)
        semester = Semester.objects.create(programme=programme, number=1, name='First')
        overview = self.client.get(self.root).data
        for resource in ['departments', 'programmes', 'semesters']:
            self.assertEqual(len(overview[resource]), 1)
        self.patch('departments', foreign.pk, {'name': 'Invalid'}, 404)
        self.patch('departments', self.dep.pk, {'institution': self.other.pk}, 400)
        self.post('programmes', dict(department=foreign.pk, name='Bad', code='B',
                                     duration_months=18, semester_count=3), 400)
        self.post('subjects', dict(semester=semester.pk, name='Bad', code='B'), 400)
        self.post('batches', {**self.batch, 'current_semester': semester.pk}, 400)

    def test_archival_and_protection(self):
        batch = self.post('batches', self.batch)
        for resource, item in [('departments', self.dep), ('programmes', self.programme), ('semesters', self.sem)]:
            self.assertEqual(self.client.delete(f'{self.root}{resource}/{item.pk}/').status_code, 405)
            with self.assertRaises(ProtectedError):
                item.delete()
            self.patch(resource, item.pk, {'is_active': False})
            self.post('subjects', dict(semester=self.sem.pk, name='Blocked', code='B'), 400)
            self.post('batches', {**self.batch, 'name': 'New'}, 400)
            self.patch(resource, item.pk, {'is_active': True})
        self.patch('batches', batch['id'], {'is_active': False})
        self.school.is_active = False
        self.school.save()
        self.patch('batches', batch['id'], {'is_active': True}, 400)
        self.post('departments', dict(name='Other', code='OT'), 400)
        self.assertEqual(self.client.get(self.root).data['batches'][0]['name'], 'Spring')
