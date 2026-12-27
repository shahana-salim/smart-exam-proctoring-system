from django.urls import path

from . import views

urlpatterns = [
    path('institutions/', views.InstitutionList.as_view()),
    path('institutions/<int:pk>/', views.InstitutionDetail.as_view()),
    path('members/', views.Members.as_view()),
    path('members/<int:pk>/assign/', views.AssignMember.as_view()),
    path('enquiries/', views.SubmitEnquiry.as_view()),
    path('admin/enquiries/', views.EnquiryList.as_view()),
]
