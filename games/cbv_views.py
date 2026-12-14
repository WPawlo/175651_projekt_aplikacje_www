from django.contrib.auth.models import User
from django.db.models import Avg
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import Genre, Platform, Game, Review
from drf_spectacular.utils import extend_schema
from .serializers import (
    UserRegistrationSerializer,
    CurrentUserSerializer,
    PortalSummarySerializer,
)


class PortalSummaryAPIView(APIView):
    """Endpoint zbiorczych statystyk portalu Recenzje Gier oparty na APIView."""
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Zbiorcze statystyki portalu",
        description="Zwraca liczbę opublikowanych gier, gatunków, platform, zatwierdzonych recenzji oraz średnią ocenę.",
        responses={200: PortalSummarySerializer},
    )
    def get(self, request):
        published_games = Game.objects.filter(is_published=True)
        approved_reviews = Review.objects.filter(is_approved=True)
        avg_rating = approved_reviews.aggregate(avg=Avg('rating'))['avg']

        return Response(
            {
                "total_published_games": published_games.count(),
                "total_genres": Genre.objects.count(),
                "total_platforms": Platform.objects.count(),
                "total_approved_reviews": approved_reviews.count(),
                "average_portal_rating": round(avg_rating, 2) if avg_rating is not None else 0.0,
            },
            status=status.HTTP_200_OK,
        )


class UserRegisterView(generics.CreateAPIView):
    """Publiczny endpoint rejestracji nowych użytkowników (/api/register/)."""
    queryset = User.objects.all()
    serializer_class = UserRegistrationSerializer
    permission_classes = [AllowAny]


class CurrentUserProfileView(generics.RetrieveUpdateAPIView):
    """Odczyt (GET) i edycja (PUT/PATCH) profilu zalogowanego użytkownika (/api/me/)."""
    serializer_class = CurrentUserSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user