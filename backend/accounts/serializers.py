from django.contrib.auth import authenticate
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Enquiry, Institution, User


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, required=False)
    role = serializers.ChoiceField(choices=User.Role.choices, required=False)

    def validate(self, attrs):
        user = authenticate(request=self.context['request'], username=attrs['username'],
                            password=attrs['password'])
        if not user:
            raise AuthenticationFailed('Invalid username or password.')
        if not user.has_platform_access:
            raise AuthenticationFailed('Contact your platform administrator about institution access.')
        if attrs.get('role', user.effective_role) != user.effective_role:
            raise AuthenticationFailed('Return home and choose the login for your role.')
        if user.must_change_password:
            password = attrs.get('new_password')
            if not password:
                return {'must_change_password': True}
            if password == attrs['password']:
                raise serializers.ValidationError('Choose a different password.')
            validate_password(password, user)
            # Only the first request authenticated with this temporary hash can replace it.
            changed = User.objects.filter(
                pk=user.pk, password=user.password, must_change_password=True,
            ).update(password=make_password(password), must_change_password=False)
            if not changed:
                raise AuthenticationFailed('Please sign in again.')
            user.refresh_from_db()
        refresh = RefreshToken.for_user(user)
        return {'access': str(refresh.access_token), 'refresh': str(refresh)}


class InstitutionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Institution
        fields = ['id', 'name', 'code', 'contact_email', 'is_active']

    def validate_code(self, value):
        code = value.upper()
        matches = Institution.objects.filter(code__iexact=code)
        if self.instance:
            matches = matches.exclude(pk=self.instance.pk)
        if matches.exists():
            raise serializers.ValidationError('This institution code is taken.')
        return code


class EnquirySerializer(serializers.ModelSerializer):
    class Meta:
        model = Enquiry
        fields = ['id', 'institution_name', 'email', 'message', 'created_at']


class MemberSerializer(serializers.ModelSerializer):
    institution = serializers.PrimaryKeyRelatedField(queryset=Institution.objects.filter(is_active=True))
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=[User.Role.CANDIDATE, User.Role.EXAMINER])

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'role', 'institution']

    def create(self, validated_data):
        return User.objects.create_user(**validated_data, must_change_password=True)


class AssignmentSerializer(serializers.ModelSerializer):
    institution = serializers.PrimaryKeyRelatedField(queryset=Institution.objects.filter(is_active=True))

    class Meta:
        model = User
        fields = ['institution']
