from decimal import Decimal
from unittest.mock import patch

from django.core.management import call_command
from rest_framework.test import APITestCase

from .evaluation import evaluate
from .models import AnswerKey, Attempt, Evaluation, Examination, Question, QuestionEvaluation
from .test_attempts import AttemptFixture


class EvaluationTests(AttemptFixture, APITestCase):
    def prepare(self):
        super().prepare()
        self.change([self.people[1].pk])
        Question.objects.filter(kind='TRUE_FALSE').update(marks='0.50')

    def answer(self, **choices):
        with patch('examinations.attempts.rng.shuffle', side_effect=lambda rows: rows.reverse()):
            items = self.start().data['items']
        for rev, item in enumerate(items):
            selected = [o['id'] for o in item['options'] if o['text'] in choices.get(item['kind'], [])]
            self.assertEqual(self.save(item=item['id'], marked=False, revision=rev,
                                       selected=selected).status_code, 200)
        return self.save(submit=True, revision=len(items))

    def test_exact_match_and_review(self):
        response = self.answer(SINGLE=['A'], MULTIPLE=['A', 'B'], TRUE_FALSE=['False'])
        result = Evaluation.objects.get()
        self.assertEqual((result.awarded, result.maximum, result.percentage), (2, Decimal('2.5'), 80))
        self.assertEqual((result.correct, result.incorrect, result.unanswered), (2, 1, 0))
        self.assertTrue(result.provisional_pass)
        self.save(submit=True, revision=3)
        self.assertEqual(evaluate(result.attempt_id).pk, result.pk)
        self.assertEqual(QuestionEvaluation.objects.count(), 3)
        self.assertEqual(response.data['status'], 'SUBMITTED')
        for data in [response.data, self.start().data, self.client.get(self.path).data]:
            for key in ('correct', 'awarded', 'percentage', 'outcome', 'evaluation', 'items', 'pass_marks'):
                self.assertNotIn(key, data)
        url = self.url + 'performance/'
        review = url + str(result.attempt_id) + '/'
        for user, status in [(self.people[0].user, 403), (self.peer, 404)]:
            self.client.force_authenticate(user)
            for path in [url, review]:
                self.assertEqual(self.client.get(path).status_code, status)
        self.client.force_authenticate(self.owner)
        self.owner.institution = self.other
        self.owner.save()
        self.assertEqual(self.client.get(review).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.owner.institution = self.school
        self.owner.save()
        self.assertEqual(self.client.patch(review, {'awarded': 0}).status_code, 405)
        AnswerKey.objects.update(correct_answers=[2])
        Examination.objects.update(pass_marks=1)
        self.people[0].roll_number = 'Updated'
        self.people[0].save()
        data = self.client.get(review).data
        self.assertEqual(data['candidate']['roll'], 'R0')
        self.assertEqual(data['pass_marks'], '1.50')
        self.assertEqual(data['questions'][0]['selected'], ['B', 'A'])
        self.assertEqual(data['questions'][0]['correct'], ['B', 'A'])
        self.assertEqual(data['questions'][2]['verdict'], 'incorrect')

    def test_partial_and_extra(self):
        self.answer(MULTIPLE=['A'], SINGLE=['C'], TRUE_FALSE=['True'])
        result = Evaluation.objects.get()
        self.assertEqual((result.awarded, result.percentage, result.incorrect), (Decimal('.5'), 20, 2))
        self.assertFalse(result.provisional_pass)
        self.client.force_authenticate(self.people[1].user)
        self.answer(MULTIPLE=['A', 'B', 'C'])
        second = Evaluation.objects.get(candidate=self.people[1].user)
        self.assertEqual((second.awarded, second.incorrect, second.unanswered), (0, 1, 2))
        self.client.force_authenticate(self.owner)
        summary = self.client.get(self.url + 'performance/').data['summary']
        self.assertEqual((summary['lowest'], summary['highest'], summary['average']), ('0.00', '0.50', '0.25'))
        self.assertEqual(summary['failed'], 2)

    def test_statistics_and_expiry(self):
        self.answer(SINGLE=['A'], TRUE_FALSE=['True'])
        self.assertTrue(Evaluation.objects.get().provisional_pass)
        self.client.force_authenticate(self.people[1].user)
        deadline = self.start().data['deadline']
        self.client.force_authenticate(self.owner)
        url = self.url + 'performance/'
        self.assertEqual(self.client.get(url).data['summary'], dict(
            assigned=2, started=2, active=1, submitted=1, expired=0, unattempted=0, evaluated=1,
            passed=1, failed=0, highest='1.50', lowest='1.50', average='1.50'))
        self.now = deadline
        call_command('expire_attempts')
        self.assertEqual(Evaluation.objects.get(attempt__status='EXPIRED').unanswered, 3)
        self.assertEqual(self.client.get(url).data['summary']['average'], '0.75')

    def test_deadline_and_absence(self):
        deadline = self.start().data['deadline']
        self.assertIsNone(evaluate(Attempt.objects.get().pk))
        self.client.force_authenticate(self.owner)
        url = self.url + 'performance/'
        data = self.client.get(url).data
        self.assertIsNone(data['summary']['average'])
        self.assertEqual(data['candidates'][1]['status'], 'NOT_STARTED')
        self.client.force_authenticate(self.people[0].user)
        self.now = deadline
        self.assertEqual(self.save(submit=True, revision=0).data['status'], 'EXPIRED')
        self.assertEqual(Evaluation.objects.get().awarded, 0)
        self.now = self.exam.end_time
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(url).data['candidates'][1]['status'], 'ABSENT')

    def test_atomic_recovery(self):
        self.start()
        with self.assertLogs('examinations.evaluation', level='ERROR'), patch.object(
                QuestionEvaluation.objects, 'bulk_create', side_effect=RuntimeError):
            self.assertEqual(self.save(submit=True, revision=0).data['status'], 'SUBMITTED')
        self.assertFalse(Evaluation.objects.exists())
        call_command('expire_attempts')
        call_command('expire_attempts')
        self.assertEqual(Evaluation.objects.count(), 1)
        self.assertEqual(QuestionEvaluation.objects.count(), 3)
