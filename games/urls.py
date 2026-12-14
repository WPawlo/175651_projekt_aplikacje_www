from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import cbv_views
from .viewsets import GenreViewSet, PlatformViewSet, GameViewSet, ReviewViewSet

app_name = 'games'

router = DefaultRouter()
router.register(r'genres', GenreViewSet, basename='genre')
router.register(r'platforms', PlatformViewSet, basename='platform')
router.register(r'games', GameViewSet, basename='game')
router.register(r'reviews', ReviewViewSet, basename='review')

urlpatterns = [
    path('api/v1/', include(router.urls)),
    path('api/v1/summary/', cbv_views.PortalSummaryAPIView.as_view(), name='api-summary'),

    path('api/register/', cbv_views.UserRegisterView.as_view(), name='api-register'),
    path('api/me/', cbv_views.CurrentUserProfileView.as_view(), name='api-me'),
]