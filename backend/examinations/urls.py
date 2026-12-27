from rest_framework.routers import SimpleRouter

from .views import ExaminationViewSet, QuestionViewSet

router = SimpleRouter()
router.register('examinations', ExaminationViewSet, basename='examination')
router.register(r'examinations/(?P<exam_id>[0-9]+)/questions', QuestionViewSet, basename='question')
urlpatterns = router.urls
