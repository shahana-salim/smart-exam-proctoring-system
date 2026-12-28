
from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse
from academics.assignments import MyAcademics


def home(request):
    return JsonResponse({
        "message": "Smart Exam Proctoring System API",
        "status": "running",
        "version": "1.0"
    })


urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', home),
    path('api/academics/me/', MyAcademics.as_view()),
    path('api/', include('accounts.platform_urls')),
    path('api/institutions/<int:institution_id>/academics/', include('academics.urls')),
    path('api/', include('examinations.urls')),
    path('api/auth/', include('accounts.urls')),
]
