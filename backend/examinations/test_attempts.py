from unittest.mock import patch
from datetime import timedelta

from django.core.management import call_command
from rest_framework.test import APITestCase

from . import test_publication
from .models import AnswerKey, Attempt, Examination, Question


class AttemptFixture:
    base = test_publication.PublicationTests
    fixtures_base = base.fixtures_base
    link, change, enroll = base.link, base.change, base.enroll
    prepare, publish = base.prepare, base.publish
    base = base.base

    def setUp(self):
        self.fixtures_base.setUp(self)
        self.prepare()
        for i, kind in enumerate(['SINGLE', 'MULTIPLE'], 2):
            q = Question.objects.create(examination=self.exam, position=i, kind=kind,
                                        text=kind, options=['A', 'B', 'C'], marks=1, difficulty='EASY')
            AnswerKey.objects.create(question=q, correct_answers=[0] if i == 2 else [0, 1])
        Examination.objects.update(randomize_questions=True, randomize_options=True, auto_submit=False)
        self.publish()
        self.client.force_authenticate(self.people[0].user)
        self.path = f'/api/assigned-examinations/{self.exam.pk}/'
        self.now = self.exam.start_time
        self.clock = patch('django.utils.timezone.now', side_effect=lambda: self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def start(self):
        return self.client.post(self.path + 'attempt/', {'confirm': True}, format='json')

    def save(self, **data):
        return self.client.post(self.path + 'progress/', data, format='json')


class AttemptTests(AttemptFixture, APITestCase):
    def test_access(self):
        self.now -= timedelta(seconds=1)
        self.assertEqual(self.start().status_code, 403)
        self.now = self.exam.start_time
        self.assertEqual(self.client.post(self.path + 'attempt/').status_code, 400)
        self.client.force_authenticate(self.people[1].user)
        self.assertEqual(self.start().status_code, 404)
        user = self.people[0].user
        self.client.force_authenticate(user)
        user.is_active = False
        user.save()
        self.assertEqual(self.start().status_code, 404)
        user.is_active, user.institution = True, self.other
        user.save()
        self.assertEqual(self.start().status_code, 404)
        self.assertFalse(Attempt.objects.exists())

    def test_resume_and_submit(self):
        with patch('examinations.attempts.rng.shuffle', side_effect=lambda rows: rows.reverse()):
            result = self.start()
        self.assertEqual(result.status_code, 200, result.data)
        items = result.data['items']
        self.assertEqual([q['kind'] for q in items], ['MULTIPLE', 'SINGLE', 'TRUE_FALSE'])
        self.assertEqual([o['text'] for o in items[0]['options']], ['C', 'B', 'A'])
        self.assertEqual([o['text'] for o in items[2]['options']], ['True', 'False'])
        for field in ['correct', 'explanation', 'source', 'answer_key', 'Private']:
            self.assertNotIn(field, str(result.data))
        self.now += timedelta(minutes=1)
        self.assertEqual(self.start().data['items'], items)
        self.assertEqual(Attempt.objects.count(), 1)
        self.assertEqual(Examination.objects.get().first_attempt_at, self.exam.start_time)
        for revision, q in enumerate(items):
            ids = [o['id'] for o in q['options']]
            data = dict(item=q['id'], marked=True, revision=revision)
            self.assertEqual(self.save(**data, selected=['bad']).status_code, 400)
            if revision:
                self.assertEqual(self.save(**data, selected=ids).status_code, 400)
            self.assertEqual(self.save(**data, selected=ids[:1 if revision else 2]).status_code, 200)
            self.assertEqual(self.save(**data, selected=[]).status_code, 409)
        restored = self.client.get(self.path + 'attempt/').data
        self.assertEqual(restored['current'], 2)
        self.assertTrue(all(q['marked'] and q['visited'] and q['selected'] for q in restored['items']))
        self.assertEqual(self.save(item=items[0]['id'], selected=[], marked=False, revision=3).status_code, 200)
        self.assertFalse(self.start().data['items'][0]['selected'])
        self.assertEqual(self.save(revision=4, submit=True).data['reason'], 'MANUAL')
        self.now += timedelta(minutes=1)
        self.assertEqual(self.save(revision=4, submit=True).data['revision'], 5)
        self.assertEqual(self.save(revision=5).status_code, 410)
        self.assertNotIn('items', self.start().data)

    def test_separate_candidate_presentations(self):
        first = self.start().data
        self.client.force_authenticate(self.people[1].user)
        self.assertEqual(self.client.get(self.path + 'attempt/').status_code, 404)
        self.assertEqual(self.save(submit=True, revision=0).status_code, 404)
        self.client.force_authenticate(self.people[0].user)
        a, b = first['items'][:2]
        self.assertEqual(self.save(item=a['id'], marked=False, revision=0,
                                   selected=[b['options'][0]['id']]).status_code, 400)
        self.assertEqual(self.save(item=9999, marked=False, revision=0, selected=[]).status_code, 404)

    def test_expiry(self):
        deadline = self.start().data['deadline']
        self.assertEqual(deadline, self.now + timedelta(minutes=40))
        self.now = deadline
        self.assertEqual(self.save(revision=0).status_code, 410)
        self.assertEqual(Attempt.objects.get().reason, 'TIME_EXPIRED')

    def test_late_disconnected(self):
        self.now = self.exam.end_time - timedelta(minutes=1)
        self.assertEqual(self.start().data['deadline'], self.exam.end_time)
        self.now += timedelta(minutes=3)
        call_command('expire_attempts')
        self.assertEqual(Attempt.objects.get().submitted_at, self.exam.end_time)
        self.assertEqual(self.client.get(self.path).data['attempt_status'], 'EXPIRED')
