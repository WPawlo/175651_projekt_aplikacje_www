from django.db import transaction
from django.db.models import Avg, Count, Q, Sum
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import filters, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from .filters import GameFilter, ReviewFilter
from .models import Game, Genre, Platform, Review
from .pagination import StandardResultsSetPagination
from .permissions import (
    CanReviewPublishedGame,
    IsAdminOrReadOnly,
    IsOwnerOrReadOnly,
)
from .serializers import (
    BulkModerateReviewsInputSerializer,
    GameListSerializer,
    GameModelSerializer,
    GameStatsSerializer,
    GenreSerializer,
    PlatformSerializer,
    ReviewSerializer,
    SubmitReviewInputSerializer,
)


class GenreViewSet(viewsets.ModelViewSet):
    queryset = Genre.objects.all()
    serializer_class = GenreSerializer
    permission_classes = [IsAdminOrReadOnly]
    pagination_class = StandardResultsSetPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'description']
    ordering_fields = ['name']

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
    pagination_class = StandardResultsSetPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'manufacturer']
    ordering_fields = ['name']


class GameViewSet(viewsets.ModelViewSet):
    """
    Pełny CRUD dla gier z filtrowaniem zakresowym (GameFilter), paginacją,
    uprawnieniami obiektowymi oraz transakcyjnymi akcjami biznesowymi.
    """
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = GameFilter
    search_fields = ['title', 'description', 'developer', 'platforms__name']
    ordering_fields = ['release_date', 'created_at', 'title']
    ordering = ['-release_date']

    def get_queryset(self):
        base_qs = Game.objects.select_related('genre', 'added_by').prefetch_related(
            'platforms', 'reviews', 'reviews__author'
        )
        user = self.request.user
        if user.is_authenticated and user.is_staff:
            return base_qs.all().distinct()
        if user.is_authenticated:
            return base_qs.filter(Q(is_published=True) | Q(added_by=user)).distinct()
        return base_qs.filter(is_published=True).distinct()

    def get_serializer_class(self):
        if self.action in ['list', 'top_rated']:
            return GameListSerializer
        if self.action == 'submit_review':
            return SubmitReviewInputSerializer
        if self.action == 'bulk_moderate_reviews':
            return BulkModerateReviewsInputSerializer
        if self.action == 'stats':
            return GameStatsSerializer
        return GameModelSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve', 'top_rated']:
            permission_classes = [permissions.AllowAny]
        elif self.action in ['create', 'submit_review']:
            permission_classes = [permissions.IsAuthenticated]
        else:
            # update, partial_update, destroy, publish_toggle, bulk_moderate_reviews, stats
            permission_classes = [permissions.IsAuthenticated, IsOwnerOrReadOnly]
        return [permission() for permission in permission_classes]

    def perform_create(self, serializer):
        serializer.save(added_by=self.request.user)

    @extend_schema(
        summary="Lista najwyżej ocenianych gier",
        description="Zwraca maksymalnie 10 opublikowanych gier posortowanych malejąco według średniej z zatwierdzonych recenzji.",
        responses={200: GameListSerializer(many=True)},
    )
    @action(detail=False, methods=['get'])
    def top_rated(self, request):
        games = (
            self.get_queryset()
            .filter(is_published=True)
            .annotate(avg_score=Avg('reviews__rating', filter=Q(reviews__is_approved=True)))
            .filter(avg_score__isnull=False)
            .order_by('-avg_score')[:10]
        )
        serializer = self.get_serializer(games, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Przełączenie statusu publikacji gry",
        description="Zmienia flagę is_published na przeciwną. Dostępne wyłącznie dla właściciela wpisu lub administratora.",
        request=None,
        responses={
            200: OpenApiResponse(description="Status publikacji został zmieniony."),
            401: OpenApiResponse(description="Brak uwierzytelnienia JWT."),
            403: OpenApiResponse(description="Brak uprawnień do modyfikacji cudzej gry."),
            404: OpenApiResponse(description="Gra nie istnieje lub jest ukrytym szkicem innego użytkownika."),
        },
    )
    @action(detail=True, methods=['post'])
    def publish_toggle(self, request, pk=None):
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

    @extend_schema(
        summary="Transakcyjne dodanie recenzji gry",
        description=(
            "Atomowo blokuje wiersz gry (select_for_update), weryfikuje status publikacji oraz brak "
            "wcześniejszej recenzji tego użytkownika (ochrona przed wyścigiem danych -> 409 Conflict), "
            "zapisuje recenzję i zwraca przeliczone agregacje ocen."
        ),
        request=SubmitReviewInputSerializer,
        responses={
            201: OpenApiResponse(description="Recenzja została utworzona wraz ze zaktualizowanymi metrykami gry."),
            400: OpenApiResponse(description="Błąd walidacji danych lub próba recenzji nieopublikowanej gry."),
            401: OpenApiResponse(description="Wymagane uwierzytelnienie JWT."),
            409: OpenApiResponse(description="Konflikt – użytkownik już zrecenzował tę grę."),
        },
    )
    @action(detail=True, methods=['post'])
    def submit_review(self, request, pk=None):
        game_obj = self.get_object()
        input_serializer = SubmitReviewInputSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            game = Game.objects.select_for_update().get(pk=game_obj.pk)

            if not game.is_published:
                return Response(
                    {"error": "Nie można dodać recenzji do nieopublikowanej gry."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if Review.objects.filter(game=game, author=request.user).exists():
                return Response(
                    {"error": "Dodałeś już recenzję dla tej gry."},
                    status=status.HTTP_409_CONFLICT
                )

            review = Review.objects.create(
                game=game,
                author=request.user,
                rating=input_serializer.validated_data['rating'],
                title=input_serializer.validated_data['title'],
                content=input_serializer.validated_data['content'],
                is_approved=True,
            )

            metrics = game.reviews.filter(is_approved=True).aggregate(
                reviews_count=Count('id'),
                rating_sum=Sum('rating'),
                average_rating=Avg('rating'),
            )

        return Response(
            {
                "message": "Recenzja została pomyślnie dodana.",
                "review": ReviewSerializer(review).data,
                "game_metrics": {
                    "reviews_count": metrics['reviews_count'],
                    "rating_sum": metrics['rating_sum'] or 0,
                    "average_rating": round(metrics['average_rating'], 2) if metrics['average_rating'] is not None else 0.0,
                },
            },
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        summary="Transakcyjna masowa moderacja recenzji gry",
        description=(
            "Blokuje wiersz gry i powiązane recenzje (select_for_update), masowo aktualizuje status "
            "is_approved (opcjonalnie od progu min_rating) i zwraca zaktualizowane agregacje ORM. "
            "Dostępne wyłącznie dla właściciela gry lub administratora."
        ),
        request=BulkModerateReviewsInputSerializer,
        responses={
            200: OpenApiResponse(description="Moderacja zakończona sukcesem; zwrócono liczbę zmian i metryki."),
            400: OpenApiResponse(description="Niepoprawne parametry żądania."),
            401: OpenApiResponse(description="Brak uwierzytelnienia JWT."),
            403: OpenApiResponse(description="Brak uprawnień właściciela gry lub administratora."),
        },
    )
    @action(detail=True, methods=['post'])
    def bulk_moderate_reviews(self, request, pk=None):
        game_obj = self.get_object()
        input_serializer = BulkModerateReviewsInputSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)

        approve = input_serializer.validated_data['approve']
        min_rating = input_serializer.validated_data.get('min_rating')

        with transaction.atomic():
            game = Game.objects.select_for_update().get(pk=game_obj.pk)
            locked_reviews = Review.objects.select_for_update().filter(game=game)
            if min_rating is not None:
                locked_reviews = locked_reviews.filter(rating__gte=min_rating)

            review_ids = list(locked_reviews.values_list('id', flat=True))
            updated_count = Review.objects.filter(id__in=review_ids).update(is_approved=approve)

            metrics = game.reviews.filter(is_approved=True).aggregate(
                approved_reviews_count=Count('id'),
                rating_sum=Sum('rating'),
                average_rating=Avg('rating'),
            )

        return Response(
            {
                "message": f"Zaktualizowano status {updated_count} recenzji.",
                "updated_count": updated_count,
                "approved_reviews_count": metrics['approved_reviews_count'],
                "rating_sum": metrics['rating_sum'] or 0,
                "average_rating": round(metrics['average_rating'], 2) if metrics['average_rating'] is not None else None,
            },
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        summary="Raport analityczny recenzji gry",
        description="Zwraca agregacje ORM (Count, Sum, Avg) dotyczące ocen i moderacji dla danej gry.",
        responses={
            200: GameStatsSerializer,
            401: OpenApiResponse(description="Brak uwierzytelnienia JWT."),
            403: OpenApiResponse(description="Dostęp wyłącznie dla właściciela gry lub administratora."),
        },
    )
    @action(detail=True, methods=['get'])
    def stats(self, request, pk=None):
        game = self.get_object()
        metrics = game.reviews.aggregate(
            total_reviews=Count('id'),
            approved_reviews=Count('id', filter=Q(is_approved=True)),
            pending_reviews=Count('id', filter=Q(is_approved=False)),
            positive_reviews_count=Count('id', filter=Q(is_approved=True, rating__gte=7)),
            rating_sum=Sum('rating', filter=Q(is_approved=True)),
            average_rating=Avg('rating', filter=Q(is_approved=True)),
        )

        total = metrics['total_reviews']
        approved = metrics['approved_reviews']
        approval_rate = round((approved / total) * 100, 2) if total > 0 else 0.0

        data = {
            "game_id": game.id,
            "title": game.title,
            "total_reviews": total,
            "approved_reviews": approved,
            "pending_reviews": metrics['pending_reviews'],
            "positive_reviews_count": metrics['positive_reviews_count'],
            "rating_sum": metrics['rating_sum'] or 0,
            "average_rating": round(metrics['average_rating'], 2) if metrics['average_rating'] is not None else None,
            "approval_rate_percent": approval_rate,
        }
        return Response(data, status=status.HTTP_200_OK)


class ReviewViewSet(viewsets.ModelViewSet):
    """
    Pełny CRUD dla recenzji z filtrowaniem zakresowym (ReviewFilter), paginacją
    oraz izolacją niezatwierdzonych wpisów.
    """
    serializer_class = ReviewSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = ReviewFilter
    search_fields = ['title', 'content', 'game__title']
    ordering_fields = ['rating', 'created_at']
    ordering = ['-created_at']

    def get_queryset(self):
        base_qs = Review.objects.select_related('game', 'author')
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

    @extend_schema(
        summary="Lista recenzji zalogowanego użytkownika",
        responses={200: ReviewSerializer(many=True), 401: OpenApiResponse(description="Brak uwierzytelnienia.")},
    )
    @action(detail=False, methods=['get'])
    def my_reviews(self, request):
        reviews = Review.objects.filter(author=request.user).select_related('game', 'author')
        serializer = self.get_serializer(reviews, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Przełączenie statusu zatwierdzenia recenzji",
        request=None,
        responses={
            200: OpenApiResponse(description="Zmieniono status is_approved."),
            403: OpenApiResponse(description="Brak uprawnień właściciela recenzji."),
        },
    )
    @action(detail=True, methods=['post'])
    def toggle_approval(self, request, pk=None):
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