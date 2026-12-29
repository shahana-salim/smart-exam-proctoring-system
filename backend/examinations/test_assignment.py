from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Institution, User
from academics.models import Department, Programme, Semester, Batch, Subject, Allocation, Enrollment
from .models import Examination, CandidateAssignment, Question
from .assignment import eligible_assignments


class DraftAssignmentTests(APITestCase):
    base = '/api/examinations/'

    def setUp(self):
        self.school = Institution.objects.create(name='North', code='N')
        self.other = Institution.objects.create(name='South', code='S')
        self.owner = User.objects.create(username='owner', role='EXAMINER', institution=self.school)
        self.peer = User.objects.create(username='peer', role='EXAMINER', institution=self.school)
        self.client.force_authenticate(self.owner)
        department = Department.objects.create(institution=self.school, name='Arts', code='A')
        programme = Programme.objects.create(department=department, name='Design', code='D',
                                             duration_months=12, semester_count=2)
        self.term = Semester.objects.create(programme=programme, number=1, name='First')
        self.subject = Subject.objects.create(semester=self.term, name='Drawing', code='DR')
        self.extra = Subject.objects.create(semester=self.term, name='Painting', code='PA')
        self.links = []
        self.people = []
        for index in range(3):
            batch = Batch.objects.create(programme=programme, current_semester=self.term,
                                         admission_year=2026, completion_year=2027, name=f'Group {index}')
            self.links.append(Allocation.objects.create(user=self.owner if index < 2 else self.peer,
                                                        subject=self.subject, batch=batch))
            self.people.append(self.enroll(batch, index))
        self.target = dict(subject=self.subject.pk, allocations=[link.pk for link in self.links[:2]])
        start = timezone.now() + timedelta(days=1)
        self.payload = dict(title='Draft', start_time=start, end_time=start + timedelta(hours=1),
                            duration_minutes=40, pass_marks='1.50', instructions='Read', auto_submit=True)
        self.exam = Examination.objects.create(creator=self.owner, institution=self.school,
                                               subject='Original text', **self.payload)
        self.url = f'{self.base}{self.exam.pk}/'
        self.roster = self.url + 'candidates/'

    def enroll(self, batch, index):
        user = User.objects.create(username=f'student{index}', institution=self.school)
        return Enrollment.objects.create(user=user, batch=batch, roll_number=f'R{index}')

    def link(self, expected=200, **changes):
        response = self.client.patch(self.url, {'target': {**self.target, **changes}}, format='json')
        self.assertEqual(response.status_code, expected, response.data)
        return response.data

    def change(self, ids, expected=200, operation='assign'):
        response = self.client.post(self.roster, dict(operation=operation, ids=ids), format='json')
        self.assertEqual(response.status_code, expected, response.data)
        return response.data

    def test_new_and_legacy(self):
        self.assertEqual(self.client.post(self.base, {**self.payload, 'subject': 'Free'}, format='json').status_code, 400)
        response = self.client.post(self.base, {**self.payload, 'target': self.target}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['subject'], 'Drawing')
        self.assertEqual(len(response.data['batches']), 2)
        self.assertEqual(self.client.get(self.url).data['original_subject'], 'Original text')
        Question.objects.create(examination=self.exam, text='Test', difficulty='EASY', kind='TRUE_FALSE',
                                options=['True', 'False'], marks=2, position=1)
        self.link()
        self.change([p.pk for p in self.people[:2]])
        data = self.client.get(self.url).data
        self.assertEqual((data['assigned_count'], data['question_count'], data['total_marks']), (2, 1, '2.00'))
        self.assertEqual((data['original_subject'], data['instructions'], data['auto_submit']),
                         ('Original text', 'Read', True))
        self.assertEqual(self.client.get(self.roster).data['rows'][0]['issue'], '')

    def test_authorized_options(self):
        for target in [{}, {'subject': self.subject.pk}, {'allocations': []}]:
            self.assertEqual(self.client.patch(self.url, {'target': target}, format='json').status_code, 400)
        self.assertEqual(len(self.client.get(self.base + 'academic-options/').data), 2)
        self.link(400, allocations=[self.links[2].pk])
        self.link(400, subject=self.extra.pk)
        self.link(400, allocations=[self.links[0].pk] * 2)
        self.link(400, subject=None)
        self.link(allocations=[])
        self.assertFalse(self.client.get(self.roster).data['rows'])
        self.link()
        self.assertEqual(len(self.client.get(self.roster).data['rows']), 2)

    def test_atomic_assignment_and_removal(self):
        a, b, c = [p.pk for p in self.people]
        self.change([a], 400)
        self.link()
        self.change([a, c], 400)
        self.change([a, a], 400)
        self.assertFalse(CandidateAssignment.objects.exists())
        self.change([a])
        self.change([b, a], 400)
        self.assertEqual(CandidateAssignment.objects.count(), 1)
        self.change([b])
        ids = list(CandidateAssignment.objects.values_list('pk', flat=True))
        self.change([ids[0], 9999], 400, 'remove')
        self.change(ids, operation='remove')
        self.assertEqual(CandidateAssignment.objects.filter(removed_at__isnull=False).count(), 2)
        self.change([a])

    def test_whole_batch_is_explicit(self):
        batch = self.links[0].batch
        self.enroll(batch, 3)
        self.link()
        rows = self.client.get(self.roster).data['rows']
        self.change([row['enrollment'] for row in rows if row['batch_id'] == batch.pk])
        self.enroll(batch, 4)
        rows = self.client.get(self.roster).data['rows']
        self.assertEqual(len(rows), 4)
        self.assertEqual(sum(bool(row['assignment']) for row in rows), 2)

    def test_confirm_exact_removals(self):
        self.link()
        self.change([p.pk for p in self.people[:2]])
        first, second = [CandidateAssignment.objects.get(enrollment=p).pk for p in self.people[:2]]
        ids = [self.links[0].pk]
        self.link(400, allocations=ids)
        self.link(400, allocations=ids, confirm_removals=[first])
        self.assertEqual(self.exam.allocations.count(), 2)
        self.link(allocations=ids, confirm_removals=[second])
        self.assertEqual(self.exam.assignments.get(removed_at=None).pk, first)
        self.link(400, subject=None, allocations=[])
        self.link(subject=None, allocations=[], confirm_removals=[first])
        self.assertEqual(self.client.get(self.url).data['subject'], 'Original text')

    def test_stale_assignments(self):
        self.link()
        self.change([p.pk for p in self.people[:2]])
        self.assertEqual(eligible_assignments(self.exam).count(), 2)
        Enrollment.objects.filter(pk=self.people[0].pk).update(ended_at=timezone.now())
        Allocation.objects.filter(pk=self.links[1].pk).update(ended_at=timezone.now())
        data = self.client.get(self.roster).data
        self.assertFalse(eligible_assignments(self.exam).exists())
        self.assertEqual(data['authorized'], [self.links[0].pk])
        self.assertTrue(all(row['issue'] for row in data['rows']))
        self.assertEqual(self.client.patch(self.url, {'title': 'Revised'}).status_code, 200)
        self.link(400)
        self.change([row['assignment'] for row in data['rows']], operation='remove')
        for person in self.people:
            self.change([person.pk], 400)

    def test_inactive_and_isolation(self):
        self.link()
        person = self.people[0]
        for item in (person.user, self.term, self.subject, person.batch):
            item.is_active = False
            item.save()
            self.change([person.pk], 400)
            item.is_active = True
            item.save()
        person.user.institution = self.other
        person.user.save()
        self.change([person.pk], 400)
        self.assertEqual(len(self.client.get(self.roster).data['rows']), 1)
        department = self.term.programme.department
        department.institution = self.other
        department.save()
        self.link(400)
        self.change([self.people[1].pk], 400)

    def test_access(self):
        self.link()
        for account, code in [(self.people[0].user, 403), (self.peer, 404),
                              (User.objects.create_superuser(username='admin'), 403)]:
            self.client.force_authenticate(account)
            self.assertEqual(self.client.get(self.roster).status_code, code)
            self.change([self.people[0].pk], code)
        self.client.force_authenticate(self.owner)
        Examination.objects.filter(pk=self.exam.pk).update(status='SCHEDULED')
        self.change([self.people[0].pk], 404)
        self.assertEqual(self.client.get(self.roster).status_code, 404)
