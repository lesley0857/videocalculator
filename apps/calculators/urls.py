from django.urls import path
from apps.pricing.views import VideoGenerationCalculatorView
from .views import (
    CalculatorPlaceholderView,
    ClipPlannerCalculateApiView,
    NarrationCalculateApiView,
    TalkingFlyerClipPlannerTestView,
    TalkingFlyerCalculatorView,
    TalkingFlyerSavePrepareView,
    TalkingFlyerSaveView,
    TalkingFlyerNarrationTestView,
    TalkingFlyerRequirementsApiView,
)

app_name = 'calculators'

urlpatterns = [
    path('', CalculatorPlaceholderView.as_view(), name='index'),
    path('talking-flyer/', TalkingFlyerCalculatorView.as_view(), name='talking-flyer'),
    path('talking-flyer/requirements/', TalkingFlyerRequirementsApiView.as_view(), name='talking-flyer-requirements-api'),
    path('video-generation/', VideoGenerationCalculatorView.as_view(), name='video-generation'),
    path('talking-flyer/save/prepare/', TalkingFlyerSavePrepareView.as_view(), name='talking-flyer-save-prepare'),
    path('talking-flyer/save/', TalkingFlyerSaveView.as_view(), name='talking-flyer-save'),
    path(
        'talking-flyer/narration-test/',
        TalkingFlyerNarrationTestView.as_view(),
        name='talking-flyer-narration-test',
    ),
    path(
        'talking-flyer/narration-test/calculate/',
        NarrationCalculateApiView.as_view(),
        name='narration-calculate-api',
    ),
    path(
        'talking-flyer/clip-planner-test/',
        TalkingFlyerClipPlannerTestView.as_view(),
        name='talking-flyer-clip-planner-test',
    ),
    path(
        'talking-flyer/clip-planner-test/calculate/',
        ClipPlannerCalculateApiView.as_view(),
        name='clip-planner-calculate-api',
    ),
]
