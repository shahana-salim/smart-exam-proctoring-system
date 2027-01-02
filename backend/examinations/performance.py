from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.response import Response

from .attempts import expire
from .evaluation import FINAL, assignments, identity, recover
from .models import Attempt, Examination


def candidate_row(exam, assignment, attempt, closed):
    result = getattr(attempt, 'evaluation', None)
    row = dict(result.identity if result else identity(exam, assignment))
    if not attempt:
        return dict(row, status='ABSENT' if closed else 'NOT_STARTED')
    row.update(attempt=attempt.pk, status=attempt.status, started_at=attempt.started_at,
               submitted_at=attempt.submitted_at, reason=attempt.reason)
    if result:
        row.update(awarded=str(result.awarded), maximum=str(result.maximum),
                   percentage=str(result.percentage), outcome='Pass' if result.provisional_pass else 'Fail')
    return row


def summary(rows):
    counts = Counter(row['status'] for row in rows)
    scores = [Decimal(row['awarded']) for row in rows if 'awarded' in row]
    passed = sum(row.get('outcome') == 'Pass' for row in rows)
    unstarted = counts['NOT_STARTED'] + counts['ABSENT']
    return dict(assigned=len(rows), started=len(rows) - unstarted, active=counts['ACTIVE'],
                submitted=counts['SUBMITTED'], expired=counts['EXPIRED'], unattempted=unstarted,
                evaluated=len(scores), passed=passed, failed=len(scores) - passed,
                average=str((sum(scores) / len(scores)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
                if scores else None, highest=str(max(scores)) if scores else None,
                lowest=str(min(scores)) if scores else None)


class PerformanceActions:
    def published_exam(self, pk):
        return get_object_or_404(self.owned(), pk=pk, status=Examination.Status.SCHEDULED,
                                 published_at__isnull=False)

    @action(detail=True)
    def performance(self, request, pk=None):
        exam = self.published_exam(pk)
        roster = assignments(exam).order_by('enrollment__roll_number', 'pk')
        attempts = Attempt.objects.filter(examination=exam, candidate_id__in=roster.values('candidate_id'))
        expire(attempts)
        recover(attempts)
        by_user = {a.candidate_id: a for a in attempts.select_related('evaluation')}
        closed = timezone.now() >= exam.end_time
        rows = [candidate_row(exam, r, by_user.get(r.candidate_id), closed) for r in roster]
        return Response(dict(summary=summary(rows), candidates=rows), headers={'Cache-Control': 'no-store'})

    @action(detail=True, url_path=r'performance/(?P<attempt_id>[0-9]+)')
    def attempt_review(self, request, pk=None, attempt_id=None):
        exam = self.published_exam(pk)
        attempt = get_object_or_404(Attempt.objects.select_related('evaluation'), pk=attempt_id,
                                    examination=exam, status__in=FINAL, evaluation__examination=exam,
                                    evaluation__status='EVALUATED')
        assignment = get_object_or_404(assignments(exam), candidate_id=attempt.candidate_id)
        result = attempt.evaluation
        questions = []
        for row in result.results.select_related('item').order_by('item__position'):
            options = row.item.options
            questions.append(dict(
                text=row.item.text, kind=row.item.kind, maximum=str(row.maximum), awarded=str(row.awarded),
                verdict=row.verdict, selected=[o['text'] for o in options if o['id'] in row.selected_ids],
                correct=[o['text'] for o in options if o['id'] in row.correct_ids]))
        return Response(dict(
            monitoring=list(attempt.events.order_by('started_at', 'pk').values(
                'id', 'kind', 'started_at', 'ended_at', 'duration_ms', 'technical',
                'confidence', 'metadata', 'received_at')) if exam.webcam_monitoring else None,
            title=exam.title, subject=exam.publication['subject'],
            candidate=candidate_row(exam, assignment, attempt, True), questions=questions,
            evaluated_at=result.evaluated_at, policy=result.policy, pass_marks=str(result.pass_marks),
            correct=result.correct, incorrect=result.incorrect, unanswered=result.unanswered,
        ), headers={'Cache-Control': 'no-store'})
