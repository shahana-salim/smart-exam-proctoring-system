from rest_framework.viewsets import ModelViewSet

from accounts.models import User
from accounts.permissions import HasRole

from .models import Examination
from .serializers import ExaminationSerializer


class ExaminationViewSet(ModelViewSet):
    serializer_class = ExaminationSerializer
    permission_classes = [HasRole]
    allowed_roles = (User.Role.EXAMINER,)

    def get_queryset(self):
        # Use the same scope for listing and every detail operation.
        user = self.request.user
        return Examination.objects.filter(
            creator=user, institution_id=user.institution_id,
            institution__is_active=True, status=Examination.Status.DRAFT,
        )

    def perform_create(self, serializer):
        user = self.request.user
        serializer.save(creator=user, institution=user.institution)
