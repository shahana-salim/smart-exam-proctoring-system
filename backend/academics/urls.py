from django.urls import path

from .views import AcademicStructure, AcademicWrite, resources
from .assignments import Assignments
from .models import Enrollment, Allocation

urlpatterns = [
    path('', AcademicStructure.as_view()),
    path('enrollments/', Assignments.as_view(model=Enrollment)),
    path('allocations/', Assignments.as_view(model=Allocation)),
]
for resource in resources:
    urlpatterns += [
        path(f'{resource}/', AcademicWrite.as_view(http_method_names=['post', 'options']), {'resource': resource}),
        path(f'{resource}/<int:pk>/', AcademicWrite.as_view(http_method_names=['patch', 'options']), {'resource': resource}),
    ]
