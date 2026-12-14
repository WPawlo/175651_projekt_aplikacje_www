from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone
from rest_framework import serializers
from .models import Genre, Platform, Game, Review
from drf_spectacular.utils import extend_schema_field


class GenreSerializer(serializers.ModelSerializer):
    games_count = serializers.IntegerField(source='games.count', read_only=True)

    class Meta:
        model = Genre
        fields = ['id', 'name', 'slug', 'description', 'games_count']
        read_only_fields = ['id', 'games_count']


class PlatformSerializer(serializers.ModelSerializer):
    class Meta:
        model = Platform
        fields = ['id', 'name', 'slug', 'manufacturer']
        read_only_fields = ['id']


class ReviewSerializer(serializers.ModelSerializer):
    author_username = serializers.ReadOnlyField(source='author.username')
    game_title = serializers.ReadOnlyField(source='game.title')

    class Meta:
        model = Review
        fields = [
            'id', 'game', 'game_title', 'author', 'author_username',
            'rating', 'title', 'content', 'is_approved', 'created_at'
        ]
        read_only_fields = ['id', 'author', 'author_username', 'game_title', 'created_at']

    def validate_rating(self, value):
        if value < 1 or value > 10:
            raise serializers.ValidationError("Ocena musi mieścić się w przedziale od 1 do 10.")
        return value

    def validate(self, attrs):
        request = self.context.get('request')
        game = attrs.get('game', getattr(self.instance, 'game', None))
        if self.instance is None and request and request.user.is_authenticated and game:
            if Review.objects.filter(game=game, author=request.user).exists():
                raise serializers.ValidationError({
                    "game": "Dodałeś już recenzję dla tej gry."
                })
        return attrs


class GameListSerializer(serializers.ModelSerializer):
    """Lekki serializator przeznaczony dla akcji list oraz kolekcji."""
    genre_name = serializers.ReadOnlyField(source='genre.name')
    added_by_username = serializers.ReadOnlyField(source='added_by.username')
    short_description = serializers.SerializerMethodField()
    average_rating = serializers.SerializerMethodField()
    reviews_count = serializers.SerializerMethodField()

    class Meta:
        model = Game
        fields = [
            'id', 'title', 'slug', 'genre_name', 'added_by_username',
            'developer', 'release_date', 'is_published',
            'average_rating', 'reviews_count', 'short_description'
        ]

    def get_short_description(self, obj) -> str:
        if len(obj.description) > 80:
            return obj.description[:80].rstrip() + "..."
        return obj.description

    def get_average_rating(self, obj) -> float:
        approved = [r.rating for r in obj.reviews.all() if r.is_approved]
        if not approved:
            return 0.0
        return round(sum(approved) / len(approved), 2)

    def get_reviews_count(self, obj) -> int:
        return sum(1 for r in obj.reviews.all() if r.is_approved)


class GameModelSerializer(serializers.ModelSerializer):
    """Pełny serializator dla szczegółów (retrieve) oraz operacji zapisu."""
    genre_name = serializers.ReadOnlyField(source='genre.name')
    added_by_username = serializers.ReadOnlyField(source='added_by.username')
    platforms_details = PlatformSerializer(source='platforms', many=True, read_only=True)
    reviews_details = serializers.SerializerMethodField()

    platform_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Platform.objects.all(),
        source='platforms',
        write_only=True,
        required=False
    )

    average_rating = serializers.SerializerMethodField()
    reviews_count = serializers.SerializerMethodField()

    class Meta:
        model = Game
        fields = [
            'id', 'title', 'slug', 'genre', 'genre_name',
            'added_by', 'added_by_username',
            'platforms_details', 'platform_ids', 'developer',
            'release_date', 'description', 'is_published',
            'average_rating', 'reviews_count', 'reviews_details',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'added_by', 'added_by_username', 'created_at', 'updated_at']

    def get_reviews_details(self, obj):
        approved_reviews = [r for r in obj.reviews.all() if r.is_approved]
        return ReviewSerializer(approved_reviews, many=True).data

    def get_average_rating(self, obj) -> float:
        approved = [r.rating for r in obj.reviews.all() if r.is_approved]
        if not approved:
            return 0.0
        return round(sum(approved) / len(approved), 2)

    def get_reviews_count(self, obj) -> int:
        return sum(1 for r in obj.reviews.all() if r.is_approved)

    def validate_release_date(self, value):
        if value > timezone.now().date():
            raise serializers.ValidationError("Data wydania gry nie może być w przyszłości!")
        return value

    def validate_developer(self, value):
        if len(value.strip()) < 2:
            raise serializers.ValidationError("Nazwa studia produkcyjnego musi zawierać co najmniej 2 znaki.")
        return value.strip()

    def validate(self, attrs):
        title = attrs.get('title', getattr(self.instance, 'title', ''))
        description = attrs.get('description', getattr(self.instance, 'description', ''))
        release_date = attrs.get('release_date', getattr(self.instance, 'release_date', None))

        if release_date and release_date.year < 2000:
            if not any(keyword in description.lower() for keyword in ['klasyk', 'retro', 'pioniersk', 'nostalgi']):
                raise serializers.ValidationError({
                    "description": "Gry wydane przed 2000 rokiem muszą zawierać w opisie informację o swoim klasycznym/retro charakterze."
                })

        return attrs

    @extend_schema_field(ReviewSerializer(many=True))
    def get_reviews_details(self, obj):
        approved_reviews = [r for r in obj.reviews.all() if r.is_approved]
        return ReviewSerializer(approved_reviews, many=True).data


class UserRegistrationSerializer(serializers.ModelSerializer):
    """Serializator rejestracji nowego użytkownika."""
    password = serializers.CharField(
        write_only=True,
        required=True,
        validators=[validate_password],
        style={'input_type': 'password'}
    )
    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'}
    )

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'password', 'password_confirm']
        read_only_fields = ['id']

    def validate_email(self, value):
        if value and User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Użytkownik z tym adresem e-mail już istnieje.")
        return value

    def validate(self, attrs):
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError({"password_confirm": "Podane hasła nie są identyczne."})
        return attrs

    def create(self, validated_data):
        validated_data.pop('password_confirm')
        return User.objects.create_user(
            username=validated_data['username'],
            email=validated_data.get('email', ''),
            password=validated_data['password'],
            first_name=validated_data.get('first_name', ''),
            last_name=validated_data.get('last_name', '')
        )


class CurrentUserSerializer(serializers.ModelSerializer):
    """Serializator profilu bieżącego użytkownika /api/me/."""
    reviews_count = serializers.IntegerField(source='reviews.count', read_only=True)

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'date_joined', 'reviews_count']
        read_only_fields = ['id', 'username', 'date_joined', 'reviews_count']

class SubmitReviewInputSerializer(serializers.Serializer):
    """Dane wejściowe dla transakcyjnej akcji dodania recenzji do gry."""
    rating = serializers.IntegerField(min_value=1, max_value=10)
    title = serializers.CharField(max_length=200)
    content = serializers.CharField()

    def validate_title(self, value):
        if len(value.strip()) < 3:
            raise serializers.ValidationError("Tytuł recenzji musi mieć co najmniej 3 znaki.")
        return value.strip()


class BulkModerateReviewsInputSerializer(serializers.Serializer):
    """Dane wejściowe dla transakcyjnej masowej moderacji recenzji gry."""
    approve = serializers.BooleanField(
        help_text="Docelowy status zatwierdzenia (true = zatwierdź, false = ukryj)."
    )
    min_rating = serializers.IntegerField(
        min_value=1,
        max_value=10,
        required=False,
        help_text="Opcjonalny próg minimalnej oceny (moderowane są recenzje z oceną >= min_rating)."
    )


class GameStatsSerializer(serializers.Serializer):
    """Struktura odpowiedzi raportu analitycznego gry."""
    game_id = serializers.IntegerField()
    title = serializers.CharField()
    total_reviews = serializers.IntegerField()
    approved_reviews = serializers.IntegerField()
    pending_reviews = serializers.IntegerField()
    positive_reviews_count = serializers.IntegerField()
    rating_sum = serializers.IntegerField()
    average_rating = serializers.FloatField(allow_null=True)
    approval_rate_percent = serializers.FloatField()


class PortalSummarySerializer(serializers.Serializer):
    """Struktura odpowiedzi zbiorczych statystyk portalu."""
    total_published_games = serializers.IntegerField()
    total_genres = serializers.IntegerField()
    total_platforms = serializers.IntegerField()
    total_approved_reviews = serializers.IntegerField()
    average_portal_rating = serializers.FloatField()