"""Provider-neutral batching, source checks and validation of untrusted output."""
from dataclasses import dataclass
from decimal import Decimal
from difflib import SequenceMatcher
from math import ceil
import re
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from .models import Question
from .serializers import QuestionSerializer


class GenerationError(Exception):
    """Only use fixed, safe messages here. Never include provider payloads."""


INSUFFICIENT = 'Insufficient supporting text for the requested questions. Try fewer questions or a broader topic.'
INVALID = 'The provider returned an invalid question set. Nothing was saved. Try a smaller request.'
BATCH = 5
WINDOW = 24000


class StrictObject(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Citation(StrictObject):
    page: int = Field(ge=1)
    quote: str = Field(min_length=12, max_length=1000)


class Suggestion(StrictObject):
    text: str = Field(min_length=1, max_length=1200)
    options: list[str] = Field(min_length=2, max_length=10)
    correct_answers: list[int]
    kind: Literal['SINGLE', 'MULTIPLE', 'TRUE_FALSE']
    difficulty: Literal['EASY', 'MEDIUM', 'HARD']
    marks: float = Field(gt=0, le=999999.5)
    topic: str = Field(min_length=1, max_length=160)
    explanation: str = Field(min_length=1, max_length=3000)
    references: list[Citation] = Field(min_length=1, max_length=5)


class BatchResult(StrictObject):
    insufficient: bool
    questions: list[Suggestion] = Field(max_length=BATCH)


@dataclass(frozen=True)
class GenerationRequest:
    subject: str
    topic: str
    question_count: int
    kind: str
    difficulty: str
    marks_per_question: Decimal
    pages: tuple[tuple[int, str], ...]

    @classmethod
    def from_material(cls, material):
        return cls(
            material.subject, material.topic, material.question_count, material.kind,
            material.difficulty, material.marks_per_question,
            tuple(material.pages.exclude(text='').values_list('number', 'text')),
        )

    def preferences(self):
        return dict(subject=self.subject, topic=self.topic, question_count=self.question_count,
                    kind=self.kind, difficulty=self.difficulty, marks_per_question=str(self.marks_per_question))


class QuestionProvider(Protocol):
    name: str
    model: str

    def generate(self, batch: dict) -> BatchResult: ...


def tokens(text):
    return set(re.findall(r'\w+', text.casefold()))


def windows(request, batches):
    # Group neighbouring pages into bounded excerpts. Interleave groups across
    # batches so small question counts aren't restricted to the beginning.
    chunks, current, length = [], [], 0
    segment = WINDOW // 6
    for number, text in request.pages:
        for offset in range(0, len(text), segment):
            part = text[offset:offset + segment]
            if length + len(part) > segment:
                chunks.append(current)
                current, length = [], 0
            current.append({'page': number, 'text': part})
            length += len(part)
    if current:
        chunks.append(current)
    if not chunks:
        return []
    if request.topic:
        terms = tokens(request.topic)
        def rank(chunk):
            text = ' '.join(p['text'] for p in chunk)
            return (request.topic.casefold() in text.casefold(), len(terms & tokens(text)))
        chunks.sort(key=rank, reverse=True)
    groups = min(batches, ceil(len(chunks) / 6))
    if len(chunks) > groups * 6:
        if request.topic:
            chunks = chunks[:groups * 6]
        else:
            chunks = [chunks[round(i * (len(chunks) - 1) / (groups * 6 - 1))]
                      for i in range(groups * 6)]
    return [[p for chunk in chunks[i::groups] for p in chunk] for i in range(groups)]


def similar(left, right):
    a, b = tokens(left), tokens(right)
    if not a or not b:
        return True
    if len(a & b) / len(a | b) >= .85:
        return True
    return SequenceMatcher(None, left.casefold(), right.casefold()).ratio() >= .91


def validate_item(item, slot, context, request, previous):
    if (item.kind != slot['kind'] or item.difficulty != slot['difficulty']
            or Decimal(str(item.marks)) != request.marks_per_question
            or not item.topic.strip() or not item.explanation.strip()):
        raise GenerationError(INVALID)
    if request.topic and item.topic.strip().casefold() != request.topic.casefold():
        raise GenerationError(INVALID)
    for ref in item.references:
        quote = ' '.join(ref.quote.split())
        if len(quote) < 12 or not any(quote in part for part in context.get(ref.page, [])):
            raise GenerationError('A supporting quote could not be verified on its cited PDF page. No drafts saved.')
    fields = item.model_dump(exclude={'topic', 'references'})
    serializer = QuestionSerializer(data=fields)
    if not serializer.is_valid():
        raise GenerationError(INVALID)
    answers = ' '.join(item.options[i] for i in item.correct_answers)
    support = tokens(' '.join(ref.quote for ref in item.references))
    # Require content overlap in addition to literal quotation. Examiners still verify meaning.
    common = {'the', 'and', 'that', 'for', 'are', 'this', 'with', 'from', 'which', 'what'}
    for content in [item.explanation, item.text + ' ' + answers]:
        if not any(len(t) > 2 or t.isnumeric() for t in (support & tokens(content)) - common):
            raise GenerationError('The question could not be linked to its supporting text. No drafts saved.')
    if any(similar(item.text, row['text']) for row in previous):
        raise GenerationError('Duplicate or near-duplicate questions detected. Try fewer questions or a different topic.')
    fields['marks'] = request.marks_per_question
    return dict(**fields, topic=item.topic.strip(), references=[ref.model_dump() for ref in item.references])


def generate(request: GenerationRequest, provider: QuestionProvider, progress, *, avoid=(), feedback=None):
    total = ceil(request.question_count / BATCH)
    chunks = windows(request, total)
    if not chunks or sum(len(text.strip()) for _, text in request.pages) < 24 * request.question_count:
        raise GenerationError(INSUFFICIENT)
    accepted = []
    for batch_index in range(total):
        start = batch_index * BATCH
        slots = [{
            'kind': Question.Kind.values[i % 3] if request.kind == 'MIXED' else request.kind,
            'difficulty': Question.Difficulty.values[(i + i // 3) % 3] if request.difficulty == 'MIXED' else request.difficulty,
        } for i in range(start, min(start + BATCH, request.question_count))]
        pages = chunks[batch_index % len(chunks)]
        context = {}
        for page in pages:
            context.setdefault(page['page'], []).append(' '.join(page['text'].split()))
        payload = dict(subject=request.subject, topic=request.topic, slots=slots,
                       marks=float(request.marks_per_question), sources=pages,
                       avoid=[row['text'][:180] for row in [*avoid, *accepted]])
        if feedback:
            payload['feedback'] = feedback
        result = provider.generate(payload)
        if result.insufficient:
            raise GenerationError(INSUFFICIENT)
        if len(result.questions) != len(slots):
            raise GenerationError(INVALID)
        for item, slot in zip(result.questions, slots):
            accepted.append(validate_item(item, slot, context, request, [*avoid, *accepted]))
        progress(len(accepted))
    return accepted
