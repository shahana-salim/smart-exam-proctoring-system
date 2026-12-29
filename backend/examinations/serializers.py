from django.utils import timezone
from rest_framework import serializers

from .models import AnswerKey, BankQuestion, Examination, Question
from .assignment import Target, set_target


class ExaminationSerializer(serializers.ModelSerializer):
    target = Target(write_only=True, required=False)
    subject = serializers.SerializerMethodField()
    original_subject = serializers.CharField(source='subject', read_only=True)
    academic_subject = serializers.PrimaryKeyRelatedField(read_only=True)
    batches = serializers.SerializerMethodField()
    assigned_count = serializers.IntegerField(read_only=True, default=0)

    def get_subject(self, exam):
        return exam.academic_subject.name if exam.academic_subject_id else exam.subject

    def get_batches(self, exam):
        return [{'allocation': row.pk, 'id': row.batch_id, 'name': row.batch.name}
                for row in exam.allocations.all()]

    def create(self, validated_data):
        target = validated_data.pop('target', None)
        exam = super().create({**validated_data, 'academic_subject_id': target and target['subject']})
        if target:
            set_target(exam, target)
        return exam

    def update(self, instance, validated_data):
        target = validated_data.pop('target', None)
        if target:
            instance.academic_subject_id = target['subject']
            set_target(instance, target)
            instance.assigned_count = instance.assignments.filter(removed_at=None).count()
        return super().update(instance, validated_data)

    question_count = serializers.IntegerField(read_only=True, default=0)
    total_marks = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True, default=0)

    class Meta:
        model = Examination
        fields = [
            'target', 'academic_subject', 'original_subject', 'batches', 'assigned_count',
            'id', 'creator', 'institution', 'status', 'question_count', 'total_marks', 'title', 'subject', 'description',
            'instructions', 'start_time', 'end_time', 'duration_minutes', 'pass_marks',
            'randomize_questions', 'randomize_options', 'auto_submit', 'webcam_monitoring',
            'browser_monitoring', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'creator', 'institution', 'status', 'question_count', 'total_marks', 'created_at', 'updated_at']

    def validate(self, attrs):
        errors = {}
        for field in self.initial_data:
            if field not in self.fields or self.fields[field].read_only:
                errors[field] = 'This field cannot be set on an examination draft.'

        # PATCH must validate the entire window, even when only one value changes.
        start = attrs.get('start_time', getattr(self.instance, 'start_time', None))
        end = attrs.get('end_time', getattr(self.instance, 'end_time', None))
        minutes = attrs.get('duration_minutes', getattr(self.instance, 'duration_minutes', None))
        if start <= timezone.now() and (not self.instance or start != self.instance.start_time):
            errors['start_time'] = 'Choose a future start time.'
        if end <= start:
            errors['end_time'] = 'End time must be after start time.'
        elif minutes * 60 > (end - start).total_seconds():
            errors['duration_minutes'] = 'Duration cannot exceed the examination window.'
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class CandidateQuestionSerializer(serializers.ModelSerializer):
    """Explicit public projection. Never include the key or source metadata."""
    options = serializers.ListField(child=serializers.CharField(), read_only=True)

    class Meta:
        model = Question
        fields = ['id', 'position', 'text', 'kind', 'options', 'marks']
        read_only_fields = fields


class QuestionContentSerializer(serializers.ModelSerializer):
    options = serializers.ListField(child=serializers.CharField(max_length=1000), min_length=2)

    def validate(self, attrs):
        for field in self.initial_data:
            if field not in self.fields or self.fields[field].read_only:
                raise serializers.ValidationError({field: 'This field cannot be set.'})
        options = attrs['options']
        answers = attrs.get('answer_key', attrs)['correct_answers']
        if len({option.casefold() for option in options}) != len(options):
            raise serializers.ValidationError({'options': 'Each option must be distinct.'})
        if attrs['kind'] == Question.Kind.TRUE_FALSE and options != ['True', 'False']:
            raise serializers.ValidationError({'options': 'Use True and False in that order.'})
        if len(set(answers)) != len(answers) or max(answers) >= len(options):
            raise serializers.ValidationError({'correct_answers': 'Select distinct, existing options.'})
        if attrs['kind'] == Question.Kind.MULTIPLE:
            if len(answers) < 2:
                raise serializers.ValidationError({'correct_answers': 'Select at least two correct answers.'})
        elif len(answers) != 1:
            raise serializers.ValidationError({'correct_answers': 'Select exactly one correct answer.'})
        return attrs


class BankQuestionSerializer(QuestionContentSerializer):
    correct_answers = serializers.ListField(child=serializers.IntegerField(min_value=0), allow_empty=False)

    class Meta:
        model = BankQuestion
        fields = [
            'id', 'subject', 'topic', 'text', 'kind', 'options', 'correct_answers',
            'difficulty', 'marks', 'explanation', 'source', 'origin_draft_id',
        ]
        read_only_fields = ['id', 'source', 'origin_draft_id']


class BankClassificationSerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=160)
    topic = serializers.CharField(max_length=160)


class QuestionSerializer(QuestionContentSerializer):
    correct_answers = serializers.ListField(
        source='answer_key.correct_answers', child=serializers.IntegerField(min_value=0), allow_empty=False,
    )
    explanation = serializers.CharField(
        source='answer_key.explanation', required=False, allow_blank=True, default='', max_length=5000,
    )

    class Meta:
        model = Question
        fields = [
            'id', 'position', 'text', 'kind', 'options', 'marks', 'difficulty',
            'correct_answers', 'explanation', 'source', 'bank_question', 'origin_draft_id',
        ]
        read_only_fields = ['id', 'position', 'source', 'bank_question', 'origin_draft_id']

    def create(self, validated_data):
        key = validated_data.pop('answer_key')
        question = super().create(validated_data)
        AnswerKey.objects.create(question=question, **key)
        return question

    def update(self, instance, validated_data):
        key = validated_data.pop('answer_key')
        answer = instance.answer_key
        answer.correct_answers = key['correct_answers']
        answer.explanation = key['explanation']
        answer.save()
        return super().update(instance, validated_data)


class QuestionOrderSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False)
