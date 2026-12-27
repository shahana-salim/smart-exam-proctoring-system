import secrets

from django.db import IntegrityError, transaction
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework import generics, permissions
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from .models import Enquiry, Institution, User
from .permissions import HasRole
from .serializers import (
    AssignmentSerializer, EnquirySerializer, InstitutionSerializer,
    LoginSerializer, MemberSerializer,
)


@method_decorator(never_cache, name='dispatch')
@method_decorator(sensitive_post_parameters(), name='dispatch')
class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer


class AdminOnly:
    permission_classes = [HasRole]
    allowed_roles = (User.Role.ADMIN,)


class InstitutionList(AdminOnly, generics.ListCreateAPIView):
    queryset = Institution.objects.all()
    serializer_class = InstitutionSerializer


class InstitutionDetail(AdminOnly, generics.RetrieveUpdateAPIView):
    queryset = Institution.objects.all()
    serializer_class = InstitutionSerializer


class EnquiryThrottle(AnonRateThrottle):
    rate = '10/hour'
    scope = 'enquiries'


class SubmitEnquiry(generics.CreateAPIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [EnquiryThrottle]
    serializer_class = EnquirySerializer


class EnquiryList(AdminOnly, generics.ListAPIView):
    queryset = Enquiry.objects.all()
    serializer_class = EnquirySerializer


@method_decorator(never_cache, name='dispatch')
class Members(AdminOnly, generics.ListCreateAPIView):
    queryset = User.objects.filter(
        is_superuser=False, role__in=[User.Role.CANDIDATE, User.Role.EXAMINER],
    ).order_by('username')
    serializer_class = MemberSerializer
    fixed_role = None

    def create(self, request, *args, **kwargs):
        data = request.data.copy()
        if self.fixed_role:
            data['role'] = self.fixed_role
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        temporary = secrets.token_urlsafe(18)
        try:
            with transaction.atomic():
                serializer.save(password=temporary)
        except IntegrityError:
            raise ValidationError('Username already exists.')
        return Response({**serializer.data, 'temporary_password': temporary}, status=201)


class AssignMember(AdminOnly, generics.UpdateAPIView):
    http_method_names = ['put', 'options']
    queryset = Members.queryset.filter(institution__isnull=True)
    serializer_class = AssignmentSerializer

    def perform_update(self, serializer):
        updated = self.get_queryset().filter(pk=serializer.instance.pk).update(
            institution=serializer.validated_data['institution'],
        )
        if not updated:
            raise ValidationError('Account already assigned.')
        serializer.instance.refresh_from_db()


class ProfileView(APIView):
    def get(self, request):
        user = request.user
        return Response({
            'id': user.id, 'username': user.username, 'email': user.email,
            'role': user.effective_role,
            'institution': user.institution.name if user.institution_id else None,
        })
