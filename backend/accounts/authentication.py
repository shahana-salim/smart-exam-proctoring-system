from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication


def can_use_token(user):
    return bool(user and user.has_platform_access and not user.must_change_password)


class PlatformAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not can_use_token(user):
            raise AuthenticationFailed('Account access unavailable.')
        return user
