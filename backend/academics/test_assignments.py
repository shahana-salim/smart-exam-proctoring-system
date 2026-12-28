from rest_framework.test import APITestCase

from accounts.models import Institution, User
from .models import Allocation, Batch, Department, Enrollment, Programme, Semester, Subject


class AssignmentTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = Institution.objects.create(name='North', code='N')
        cls.other = Institution.objects.create(name='South', code='S')
        cls.admin = User.objects.create_superuser(username='owner')
        cls.candidates = [User.objects.create(username=f'c{i}', institution=cls.school) for i in range(2)]
        cls.examiners = [User.objects.create(username=f'e{i}', role='EXAMINER', institution=cls.school)
                         for i in range(2)]
        cls.root = f'/api/institutions/{cls.school.pk}/academics/'
        cls.department = Department.objects.create(institution=cls.school, name='Science', code='SCI')
        cls.programme = Programme.objects.create(department=cls.department, name='Course', code='C',
                                                duration_months=12, semester_count=2)
        cls.first, cls.second = [Semester.objects.create(programme=cls.programme, number=i, name=f'Term {i}')
                                 for i in (1, 2)]
        cls.subject, cls.extra, cls.later = [
            Subject.objects.create(semester=term, name=name, code=name)
            for term, name in [(cls.first, 'Math'), (cls.first, 'Logic'), (cls.second, 'Art')]]
        cls.batch, cls.next = [Batch.objects.create(programme=cls.programme, name=name, admission_year=2026,
                                                   completion_year=2027, current_semester=cls.first)
                               for name in ['Summer', 'Winter']]
        cls.enroll = dict(operation='add', batch=cls.batch.pk, entries=[
            dict(user=u.pk, roll_number=f'R{i}', registration_number=f'ID{i}') for i, u in enumerate(cls.candidates)])
        cls.allocate = dict(operation='add', batch=cls.batch.pk, subject=cls.subject.pk,
                            entries=[dict(user=u.pk) for u in cls.examiners])

    def setUp(self):
        self.client.force_authenticate(self.admin)

    def send(self, data, status=200, resource='enrollments'):
        response = self.client.post(self.root + resource + '/', data, format='json')
        self.assertEqual(response.status_code, status, response.data)
        return response.data

    def assign(self, data, status=200):
        return self.send(data, status, 'allocations')

    def mine(self, user):
        self.client.force_authenticate(user)
        response = self.client.get('/api/academics/me/')
        self.assertEqual(response.status_code, 200)
        self.client.force_authenticate(self.admin)
        return response.data

    def test_bulk_and_profiles(self):
        self.assertEqual(self.mine(self.candidates[0]), [])
        self.assertEqual(self.mine(self.examiners[0]), [])
        self.send(self.enroll)
        self.assign(self.allocate)
        self.assign({**self.allocate, 'subject': self.extra.pk, 'entries': self.allocate['entries'][:1]})
        self.assign({**self.allocate, 'batch': self.next.pk})
        self.assertEqual(len(self.mine(self.examiners[0])), 3)
        self.assertEqual(sorted(row['candidate_count'] for row in self.mine(self.examiners[1])), [0, 2])
        self.assertNotIn('roll_number', self.mine(self.examiners[0])[0])
        self.assertEqual(self.mine(self.candidates[0])[0]['roll_number'], 'R0')
        self.assertEqual(self.mine(self.candidates[1])[0]['roll_number'], 'R1')

    def test_atomic_conflicts(self):
        first, second = self.enroll['entries']
        self.send({**self.enroll, 'entries': [first, {**second, 'roll_number': ' r0 '}]}, 400)
        self.send({**self.enroll, 'entries': [first, first]}, 400)
        self.send({**self.enroll, 'entries': [first, {**second, 'roll_number': ' '}]}, 400)
        self.send({**self.enroll, 'entries': []}, 400)
        self.assertFalse(Enrollment.objects.exists())
        self.send(self.enroll)
        self.send({**self.enroll, 'batch': self.next.pk}, 400)
        self.assign({**self.allocate, 'entries': self.allocate['entries'][1:]})
        self.assign(self.allocate, 400)
        self.assertEqual(Allocation.objects.count(), 1)

    def test_invalid_payloads(self):
        for entries in [None, [None], 'invalid', [{'user': 2**80}], [{'user': -1}]]:
            self.send({**self.enroll, 'entries': entries}, 400)
        self.assign({**self.allocate, 'subject': 2**80}, 400)
        self.assertFalse(Enrollment.objects.exists())
        self.assertFalse(Allocation.objects.exists())

    def test_transfer_edit_and_reactivation(self):
        self.send(self.enroll)
        entry = self.enroll['entries'][0]
        original = Enrollment.objects.get(user_id=entry['user'])
        edit = dict(operation='edit', record=original.pk, entries=[dict(entry, roll_number='R1')],
                    batch=self.batch.pk)
        self.send(edit, 400)
        original.refresh_from_db()
        self.assertIsNone(original.ended_at)
        self.send({**edit, 'batch': self.next.pk})
        self.assertEqual(self.mine(original.user)[0]['batch'], 'Winter')
        self.send(dict(operation='reactivate', record=original.pk), 400)
        latest = Enrollment.objects.get(batch=self.next)
        self.send(dict(operation='deactivate', record=latest.pk))
        self.assertEqual(self.mine(original.user), [])
        self.send(dict(operation='reactivate', record=original.pk))
        self.assertEqual(self.mine(original.user)[0]['roll_number'], 'R0')
        self.assertEqual(Enrollment.objects.filter(user=original.user, ended_at__isnull=False).count(), 2)

    def test_semester_advancement(self):
        self.send(self.enroll)
        self.assign(self.allocate)
        self.assign({**self.allocate, 'subject': self.later.pk}, 400)
        response = self.client.patch(self.root + f'batches/{self.batch.pk}/',
                                     {'current_semester': self.second.pk}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.mine(self.examiners[0]), [])
        self.assertEqual(self.mine(self.candidates[0])[0]['semester'], 'Term 2')
        self.assertEqual(Allocation.objects.filter(ended_at__isnull=False).count(), 2)
        self.assign(dict(operation='reactivate', record=Allocation.objects.first().pk), 400)
        self.assign({**self.allocate, 'subject': self.later.pk})
        self.assertEqual(self.mine(self.examiners[0])[0]['subject'], 'Art')

    def test_allocation_changes(self):
        self.assign(self.allocate)
        old = Allocation.objects.first()
        self.assign(dict(operation='edit', record=old.pk, subject=self.extra.pk, batch=self.batch.pk,
                         entries=[dict(user=old.user_id)]))
        self.assertEqual(self.mine(old.user)[0]['subject'], 'Logic')
        self.assign(dict(operation='deactivate', record=Allocation.objects.first().pk))
        self.assertEqual(self.mine(old.user), [])
        self.assign(dict(operation='reactivate', record=old.pk))
        self.assertEqual(self.mine(old.user)[0]['subject'], 'Math')

    def test_permissions_and_isolation(self):
        self.send(self.enroll)
        foreign = f'/api/institutions/{self.other.pk}/academics/'
        for resource, body in [('enrollments', self.enroll), ('allocations', self.allocate)]:
            url = foreign + resource + '/'
            self.assertEqual(self.client.get(url).data, {'users': [], 'rows': []})
            self.assertEqual(self.client.post(url, body, format='json').status_code, 404)
            self.assertEqual(self.client.post(url, dict(operation='deactivate', record=1)).status_code, 404)
        for user in [self.candidates[0], self.examiners[0]]:
            self.client.force_authenticate(user)
            self.send(self.enroll, 403)
            self.assign(self.allocate, 403)
            self.assertEqual(self.client.get(self.root + 'enrollments/').status_code, 403)
            self.assertEqual(self.client.post('/api/academics/me/', {}).status_code, 405)
        self.client.force_authenticate(None)
        self.send(self.enroll, 401)

    def test_invalid_members_and_inactive_records(self):
        outsider = User.objects.create(username='outside', institution=self.other)
        for user in [outsider, self.admin, self.examiners[0]]:
            self.send({**self.enroll, 'entries': [dict(user=user.pk, roll_number='10')]}, 400)
        self.assign({**self.allocate, 'entries': [dict(user=self.candidates[0].pk)]}, 400)
        for obj in [self.school, self.department, self.programme, self.first, self.batch,
                    self.examiners[0], self.subject, self.candidates[0]]:
            obj.is_active = False
            obj.save()
            if obj != self.candidates[0]:
                self.assign(self.allocate, 400)
            if obj not in [self.examiners[0], self.subject]:
                self.send(self.enroll, 400)
            obj.is_active = True
            obj.save()
        self.assertFalse(Allocation.objects.exists())
        self.assertFalse(Enrollment.objects.exists())
