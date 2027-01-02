from datetime import timedelta
from unittest.mock import patch

from rest_framework.test import APITestCase

from . import test_assignment
from .models import AnswerKey, Examination, Question


class PublicationTests(APITestCase):
    fixtures_base = test_assignment.DraftAssignmentTests
    setUp = fixtures_base.setUp
    base = fixtures_base.base
    enroll = fixtures_base.enroll
    link = fixtures_base.link
    change = fixtures_base.change
    feed = '/api/assigned-examinations/'

    def prepare(self):
        self.link()
        self.change([self.people[0].pk])
        question = Question.objects.create(examination=self.exam, text='Secret', difficulty='EASY',
                                           kind='TRUE_FALSE', options=['True', 'False'], marks=2, position=1)
        AnswerKey.objects.create(question=question, correct_answers=[0], explanation='Private')

    def publish(self, expected=200):
        response = self.client.post(self.url + 'publish/')
        self.assertEqual(response.status_code, expected, response.data)
        return response.data

    def test_changed_roster_requires_fresh_confirmation(self):
        self.prepare()
        previous = self.client.get(self.url).data['updated_at']
        self.change([self.people[1].pk])
        response = self.client.post(self.url + 'publish/', {'updated_at': previous})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Examination.objects.get().status, 'DRAFT')
        self.assertEqual(self.publish()['assigned_count'], 2)

    def test_allocation_and_schedule_rechecked(self):
        self.prepare()
        self.links[1].ended_at = self.exam.start_time - timedelta(days=1)
        self.links[1].save()
        self.publish(400)
        self.links[1].ended_at = None
        self.links[1].save()
        Examination.objects.update(duration_minutes=61)
        self.publish(400)
        Examination.objects.update(duration_minutes=60, pass_marks=3)
        self.publish(400)
        Examination.objects.update(pass_marks=2)
        with patch('django.utils.timezone.now', return_value=self.exam.start_time):
            self.publish(400)

    def test_invalid(self):
        self.publish(400)
        self.prepare()
        AnswerKey.objects.update(correct_answers=[3])
        self.publish(400)
        AnswerKey.objects.update(correct_answers=[0])
        self.people[0].user.is_active = False
        self.people[0].user.save()
        self.publish(400)
        self.assertIsNone(Examination.objects.get().published_at)

    def test_visibility_and_boundaries(self):
        self.prepare()
        candidate = self.people[0].user
        self.client.force_authenticate(candidate)
        self.assertEqual(self.client.get(self.feed).data, [])
        self.publish(403)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.publish()['status'], 'SCHEDULED')
        self.subject.name = 'Renamed'
        self.subject.is_active = False
        self.subject.save()
        self.client.force_authenticate(self.enroll(self.links[0].batch, 5).user)
        self.assertEqual(self.client.get(self.feed).data, [])
        self.assertEqual(self.client.get(self.feed + str(self.exam.pk) + '/').status_code, 404)
        self.client.force_authenticate(candidate)
        row, = self.client.get(self.feed).data
        self.assertEqual(row['subject'], 'Drawing')
        self.assertEqual(set(row), set('id title subject examiner start_time end_time duration_minutes total_marks instructions status attempt_status question_count auto_submit webcam_monitoring'.split()))
        for instant, status in [(self.exam.start_time, 'ONGOING'), (self.exam.end_time, 'COMPLETED')]:
            with patch('django.utils.timezone.now', return_value=instant):
                self.assertEqual(self.client.get(self.feed).data[0]['status'], status)
                self.client.force_authenticate(self.owner)
                self.assertEqual(self.client.post(self.url + 'unpublish/').status_code, 400)
                self.client.force_authenticate(candidate)
        candidate.institution = self.other
        candidate.save()
        self.assertEqual(self.client.get(self.feed).data, [])

    def test_locks_and_reversal(self):
        self.prepare()
        self.client.force_authenticate(self.peer)
        self.publish(404)
        self.client.force_authenticate(self.owner)
        self.publish()
        self.publish(404)
        self.assertEqual(self.client.patch(self.url, {'pass_marks': 1}).status_code, 404)
        self.assertEqual(self.client.delete(self.url).status_code, 404)
        self.change([self.people[1].pk], 404)
        self.assertEqual(self.client.post(self.url + 'questions/').status_code, 404)
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.post(self.url + 'unpublish/').status_code, 404)
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.url + 'unpublish/')
        self.assertEqual(response.data['status'], 'DRAFT')
        self.assertTrue(response.data['readiness']['ready'])
        self.publish()
        Examination.objects.update(first_attempt_at=self.exam.start_time - timedelta(minutes=1))
        self.assertEqual(self.client.post(self.url + 'unpublish/').status_code, 400)
