from django.db.models import Q, Avg
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import Genre, Platform, Game, Review
from .serializers import (
    GenreSerializer,
    PlatformSerializer,
    GameListSerializer,
    GameModelSerializer,
    ReviewSerializer,
)
from .permissions import (
    IsAdminOrReadOnly,
    IsOwnerOrReadOnly,
    CanReviewPublishedGame,
)


class GenreViewSet(viewsets.ModelViewSet):
    queryset = Genre.objects.all()
    serializer_class = GenreSerializer
    permission_classes = [IsAdminOrReadOnly]

    def destroy(self, request, *args, **kwargs):
        genre = self.get_object()
        if genre.games.exists():
            return Response(
                {"error": "Nie można usunąć gatunku, do którego przypisane są gry."},
                status=status.HTTP_400_BAD_REQUEST
            )
        return super().destroy(request, *args, **kwargs)


class PlatformViewSet(viewsets.ModelViewSet):
    queryset = Platform.objects.all()
    serializer_class = PlatformSerializer
    permission_classes = [IsAdminOrReadOnly]


class GameViewSet(viewsets.ModelViewSet):
    """
    Pełny CRUD dla gier z dynamicznym serializatorem, niestandardowymi akcjami,
    uprawnieniami obiektowymi i filtrowaniem widoczności (models.Q).
    """

    def get_queryset(self):
        base_qs = Game.objects.select_related('genre', 'added_by').prefetch_related(
            'platforms', 'reviews', 'reviews__author'
        )
        genre_id = self.request.query_params.get('genre')
        if genre_id:
            base_qs = base_qs.filter(genre_id=genre_id)

        user = self.request.user
        if user.is_authenticated and user.is_staff:
            return base_qs.all()
        if user.is_authenticated:
            return base_qs.filter(Q(is_published=True) | Q(added_by=user))
        return base_qs.filter(is_published=True)

    def get_serializer_class(self):
        if self.action in ['list', 'top_rated']:
            return GameListSerializer
        return GameModelSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve', 'top_rated']:
            permission_classes = [permissions.AllowAny]
        elif self.action == 'create':
            permission_classes = [permissions.IsAuthenticated]
        else:
            permission_classes = [permissions.IsAuthenticated, IsOwnerOrReadOnly]
        return [permission() for permission in permission_classes]

    def perform_create(self, serializer):
        serializer.save(added_by=self.request.user)

    @action(detail=False, methods=['get'])
    def top_rated(self, request):
        """Zwraca najlepiej oceniane opublikowane gry (posortowane malejąco po średniej)."""
        games = (
            self.get_queryset()
            .filter(is_published=True)
            .annotate(avg_score=Avg('reviews__rating', filter=Q(reviews__is_approved=True)))
            .filter(avg_score__isnull=False)
            .order_by('-avg_score')[:10]
        )
        serializer = self.get_serializer(games, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'])
    def publish_toggle(self, request, pk=None):
        """Przełącza status publikacji gry (is_published)."""
        game = self.get_object()
        game.is_published = not game.is_published
        game.save(update_fields=['is_published', 'updated_at'])
        status_text = "opublikowana" if game.is_published else "ukryta (szkic)"
        return Response(
            {
                "message": f"Gra '{game.title}' jest teraz {status_text}.",
                "is_published": game.is_published,
            },
            status=status.HTTP_200_OK,
        )


class ReviewViewSet(viewsets.ModelViewSet):
    """
    Pełny CRUD dla recenzji z izolacją niezatwierdzonych/prywatnych recenzji,
    automatycznym przypisaniem autora i weryfikacją stanu gry przy tworzeniu.
    """
    serializer_class = ReviewSerializer

    def get_queryset(self):
        base_qs = Review.objects.select_related('game', 'author')
        game_id = self.request.query_params.get('game')
        if game_id:
            base_qs = base_qs.filter(game_id=game_id)

        user = self.request.user
        if user.is_authenticated and user.is_staff:
            return base_qs.all()
        if user.is_authenticated:
            return base_qs.filter(Q(is_approved=True) | Q(author=user))
        return base_qs.filter(is_approved=True)

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            permission_classes = [permissions.AllowAny]
        elif self.action == 'create':
            permission_classes = [permissions.IsAuthenticated, CanReviewPublishedGame]
        elif self.action == 'my_reviews':
            permission_classes = [permissions.IsAuthenticated]
        else:
            permission_classes = [permissions.IsAuthenticated, IsOwnerOrReadOnly]
        return [permission() for permission in permission_classes]

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)

    @action(detail=False, methods=['get'])
    def my_reviews(self, request):
        """Zwraca wszystkie recenzje (zatwierdzone i robocze) zalogowanego użytkownika."""
        reviews = Review.objects.filter(author=request.user).select_related('game', 'author')
        serializer = self.get_serializer(reviews, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'])
    def toggle_approval(self, request, pk=None):
        """Przełącza widoczność/zatwierdzenie recenzji (is_approved)."""
        review = self.get_object()
        review.is_approved = not review.is_approved
        review.save(update_fields=['is_approved'])
        return Response(
            {
                "message": f"Recenzja '{review.title}' zmieniła status is_approved na {review.is_approved}.",
                "is_approved": review.is_approved,
            },
            status=status.HTTP_200_OK,
        )