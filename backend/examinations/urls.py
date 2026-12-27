from rest_framework.routers import SimpleRouter

from .views import ExaminationViewSet

router = SimpleRouter()
router.register('examinations', ExaminationViewSet, basename='examination')
urlpatterns = router.urls
