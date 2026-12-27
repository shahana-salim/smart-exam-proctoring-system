from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import views
from .models import User

urlpatterns = [
    path('examiners/', views.Members.as_view(fixed_role=User.Role.EXAMINER,
                                           http_method_names=['post', 'options']), name='create-examiner'),
    path('login/', views.LoginView.as_view(), name='login'),
    path('token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('profile/', views.ProfileView.as_view(), name='profile'),
]
