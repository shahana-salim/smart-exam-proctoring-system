from rest_framework.routers import SimpleRouter

from .materials import MaterialViewSet
from .review import ReviewViewSet
from .views import AssignedExamViewSet, BankQuestionViewSet, ExaminationViewSet, QuestionViewSet

router = SimpleRouter()
router.register('assigned-examinations', AssignedExamViewSet, basename='assigned-examination')
router.register('generation-runs', ReviewViewSet, basename='generation-run')
router.register('study-materials', MaterialViewSet, basename='study-material')
router.register('question-bank', BankQuestionViewSet, basename='bank-question')
router.register('examinations', ExaminationViewSet, basename='examination')
router.register(r'examinations/(?P<exam_id>[0-9]+)/questions', QuestionViewSet, basename='question')
urlpatterns = router.urls
