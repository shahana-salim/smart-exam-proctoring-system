import logging
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import F

from .models import Attempt, Evaluation, Question, QuestionEvaluation

logger = logging.getLogger(__name__)
FINAL = ('SUBMITTED', 'EXPIRED')


def assignments(exam):
    return exam.assignments.filter(
        removed_at=None, candidate__institution_id=exam.institution_id,
        enrollment__user_id=F('candidate_id'),
        enrollment__batch__programme__department__institution_id=exam.institution_id,
    ).select_related('candidate', 'enrollment__batch')


def identity(exam, assignment):
    batches = {b['id']: b['name'] for b in exam.publication['batches']}
    user = assignment.candidate
    enrollment = assignment.enrollment
    return dict(name=user.get_full_name() or user.username, roll=enrollment.roll_number,
                batch=batches.get(enrollment.batch_id, enrollment.batch.name))


def score(item, exam):
    # Published option strings are unique. Convert key indexes to this presentation's IDs.
    q = item.question
    key = q.answer_key.correct_answers
    ids = {o['text']: o['id'] for o in item.options}
    available = set(ids.values())
    selected = set(item.selected)
    if (q.examination_id != exam.pk or q.kind != item.kind or q.kind not in Question.Kind.values
            or len(ids) != len(item.options) or len(available) != len(q.options)
            or set(ids) != set(q.options) or len(selected) != len(item.selected)
            or not selected <= available or not isinstance(key, list)
            or any(type(i) is not int or not 0 <= i < len(q.options) for i in key)
            or len(set(key)) != len(key)
            or (len(key) < 2 if item.kind == Question.Kind.MULTIPLE else len(key) != 1)):
        raise ValueError('Inconsistent presentation or answer key')
    correct = [ids[q.options[i]] for i in key]
    match = selected == set(correct)
    return QuestionEvaluation(
        item=item, correct_ids=correct, selected_ids=item.selected, maximum=item.marks,
        awarded=item.marks if match else Decimal(0),
        verdict='correct' if match else 'incorrect' if selected else 'unanswered')


@transaction.atomic
def evaluate(pk):
    attempt = Attempt.objects.select_for_update().get(pk=pk)
    if attempt.status not in FINAL or not attempt.submitted_at:
        return None
    existing = Evaluation.objects.filter(attempt=attempt).first()
    if existing:
        return existing
    exam = attempt.examination
    assignment = assignments(exam).get(candidate_id=attempt.candidate_id)
    items = list(attempt.items.select_related('question__answer_key'))
    if (not items or len({item.question_id for item in items}) != len(items)
            or len(items) != exam.questions.count()):
        raise ValueError('Incomplete presentation')
    results = [score(item, exam) for item in items]
    maximum = sum(row.maximum for row in results)
    awarded = sum(row.awarded for row in results)
    counts = Counter(row.verdict for row in results)
    evaluation = Evaluation.objects.create(
        attempt=attempt, examination=exam, candidate_id=attempt.candidate_id,
        identity=identity(exam, assignment), maximum=maximum, awarded=awarded,
        percentage=(100 * awarded / maximum).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP),
        pass_marks=exam.pass_marks, provisional_pass=awarded >= exam.pass_marks,
        correct=counts['correct'], incorrect=counts['incorrect'], unanswered=counts['unanswered'])
    for row in results:
        row.evaluation = evaluation
    QuestionEvaluation.objects.bulk_create(results)
    return evaluation


def try_evaluate(pk):
    # The inner atomic block rolls back only grading. A missing result is retryable.
    try:
        return evaluate(pk)
    except Exception:
        logger.exception('Academic evaluation pending for attempt %s', pk)
        return None


def recover(attempts):
    missing = attempts.filter(status__in=FINAL, submitted_at__isnull=False, evaluation=None)
    return sum(try_evaluate(pk) is None for pk in list(missing.values_list('pk', flat=True)))
