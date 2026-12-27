
from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse


def home(request):
    return JsonResponse({
        "message": "Smart Exam Proctoring System API",
        "status": "running",
        "version": "1.0"
    })


urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', home),
    path('api/', include('accounts.platform_urls')),
    path('api/', include('examinations.urls')),
    path('api/auth/', include('accounts.urls')),
]
