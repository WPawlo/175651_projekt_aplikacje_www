import django_filters
from django.db.models import Avg, Count, Q
from .models import Game, Review


class GameFilter(django_filters.FilterSet):
    release_from = django_filters.DateFilter(
        field_name='release_date',
        lookup_expr='gte',
        label="Data wydania od (YYYY-MM-DD)"
    )
    release_to = django_filters.DateFilter(
        field_name='release_date',
        lookup_expr='lte',
        label="Data wydania do (YYYY-MM-DD)"
    )

    min_rating = django_filters.NumberFilter(
        method='filter_min_rating',
        label="Minimalna średnia ocena (1-10)"
    )
    max_rating = django_filters.NumberFilter(
        method='filter_max_rating',
        label="Maksymalna średnia ocena (1-10)"
    )

    genre_slug = django_filters.CharFilter(field_name='genre__slug', lookup_expr='exact')
    platform = django_filters.CharFilter(field_name='platforms__slug', lookup_expr='exact')
    has_reviews = django_filters.BooleanFilter(
        method='filter_has_reviews',
        label="Czy gra posiada zatwierdzone recenzje"
    )

    class Meta:
        model = Game
        fields = ['genre', 'developer', 'is_published']

    def filter_min_rating(self, queryset, name, value):
        return queryset.annotate(
            avg_rating=Avg('reviews__rating', filter=Q(reviews__is_approved=True))
        ).filter(avg_rating__gte=value)

    def filter_max_rating(self, queryset, name, value):
        return queryset.annotate(
            avg_rating=Avg('reviews__rating', filter=Q(reviews__is_approved=True))
        ).filter(avg_rating__lte=value)

    def filter_has_reviews(self, queryset, name, value):
        qs = queryset.annotate(
            approved_reviews_count=Count('reviews', filter=Q(reviews__is_approved=True), distinct=True)
        )
        if value is True:
            return qs.filter(approved_reviews_count__gt=0)
        if value is False:
            return qs.filter(approved_reviews_count=0)
        return queryset


class ReviewFilter(django_filters.FilterSet):
    min_rating = django_filters.NumberFilter(field_name='rating', lookup_expr='gte')
    max_rating = django_filters.NumberFilter(field_name='rating', lookup_expr='lte')
    created_from = django_filters.IsoDateTimeFilter(field_name='created_at', lookup_expr='gte')
    created_to = django_filters.IsoDateTimeFilter(field_name='created_at', lookup_expr='lte')

    class Meta:
        model = Review
        fields = ['game', 'author', 'is_approved']