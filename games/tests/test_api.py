from datetime import date, timedelta
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from games.models import Game, Genre, Platform, Review


class GameReviewsAPITestCase(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='owner_user', password='SafePassword123!')
        self.other_user = User.objects.create_user(username='reviewer_user', password='SafePassword123!')

        self.rpg = Genre.objects.create(name="RPG", slug="rpg", description="Gry fabularne")
        self.strategy = Genre.objects.create(name="Strategia", slug="strategia")
        self.pc = Platform.objects.create(name="PC", slug="pc", manufacturer="Various")
        self.ps5 = Platform.objects.create(name="PlayStation 5", slug="ps5", manufacturer="Sony")

        self.game = Game.objects.create(
            title="Wiedźmin 3: Dziki Gon",
            slug="wiedzmin-3",
            genre=self.rpg,
            added_by=self.owner,
            developer="CD Projekt Red",
            release_date=date(2015, 5, 19),
            description="Rozbudowana gra RPG akcji osadzona w otwartym świecie dark fantasy.",
            is_published=True,
        )
        self.game.platforms.add(self.pc, self.ps5)

    def test_get_games_list_anonymous_paginated(self):
        """Niezalogowany klient otrzymuje paginowaną listę opublikowanych gier (200 OK)."""
        response = self.client.get('/api/v1/games/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['title'], "Wiedźmin 3: Dziki Gon")

    def test_create_game_unauthorized_returns_401(self):
        """Próba dodania gry bez uwierzytelnienia kończy się statusem 401 Unauthorized."""
        payload = {
            "title": "Cyberpunk 2077",
            "slug": "cyberpunk-2077",
            "genre": self.rpg.id,
            "developer": "CD Projekt Red",
            "release_date": "2020-12-10",
            "description": "Futurystyczna gra RPG akcji w Night City.",
        }
        response = self.client.post('/api/v1/games/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_update_game_by_non_owner_returns_403(self):
        """Inny zalogowany użytkownik nie może edytować cudzej gry (403 Forbidden)."""
        self.client.force_authenticate(user=self.other_user)
        response = self.client.patch(
            f'/api/v1/games/{self.game.id}/',
            {"developer": "Obce Studio"},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.game.refresh_from_db()
        self.assertEqual(self.game.developer, "CD Projekt Red")

    def test_create_game_invalid_validation_returns_400(self):
        """Walidator serializatora odrzuca datę wydania z przyszłości oraz regułę retro (400 Bad Request)."""
        self.client.force_authenticate(user=self.owner)
        future_date = (timezone.now().date() + timedelta(days=30)).isoformat()

        res_future = self.client.post(
            '/api/v1/games/',
            {
                "title": "Gra z Przyszłości",
                "slug": "gra-z-przyszlosci",
                "genre": self.rpg.id,
                "developer": "Future Studio",
                "release_date": future_date,
                "description": "Opis gry, która jeszcze nie wyszła.",
            },
            format='json',
        )
        self.assertEqual(res_future.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('release_date', res_future.data)

        res_retro = self.client.post(
            '/api/v1/games/',
            {
                "title": "Stara Gra",
                "slug": "stara-gra-1995",
                "genre": self.rpg.id,
                "developer": "Old Studio",
                "release_date": "1995-06-01",
                "description": "Zwykły opis bez wymaganego słowa kluczowego.",
            },
            format='json',
        )
        self.assertEqual(res_retro.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('description', res_retro.data)

    def test_filter_games_range_rating_and_search(self):
        """Weryfikuje działanie GameFilter (release_from/release_to, min_rating, platform) i SearchFilter."""
        older_game = Game.objects.create(
            title="Heroes III",
            slug="heroes-iii",
            genre=self.strategy,
            added_by=self.owner,
            developer="New World Computing",
            release_date=date(1999, 3, 3),
            description="Strategia turowa.",
            is_published=True,
        )
        older_game.platforms.add(self.pc)

        Review.objects.create(
            game=self.game, author=self.other_user, rating=9,
            title="Świetna", content="Bardzo dobra gra RPG.", is_approved=True
        )
        Review.objects.create(
            game=older_game, author=self.other_user, rating=6,
            title="Dobra", content="Dobra stara strategia.", is_approved=True
        )

        # Zakres dat 2010–2020 + minimalna ocena 8 + platforma ps5
        response = self.client.get(
            '/api/v1/games/?release_from=2010-01-01&release_to=2020-12-31&min_rating=8&platform=ps5'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['slug'], 'wiedzmin-3')

        # Wyszukiwanie pełnotekstowe (?search=Heroes)
        search_res = self.client.get('/api/v1/games/?search=Heroes')
        self.assertEqual(search_res.status_code, status.HTTP_200_OK)
        self.assertEqual(search_res.data['count'], 1)
        self.assertEqual(search_res.data['results'][0]['slug'], 'heroes-iii')

    def test_submit_review_atomic_and_duplicate_conflict_409(self):
        """Testuje transakcyjną akcję submit_review oraz blokadę duplikatu recenzji (409 Conflict)."""
        url = f'/api/v1/games/{self.game.id}/submit_review/'
        payload = {
            "rating": 10,
            "title": "Arcydzieło gatunku",
            "content": "Fenomenalna historia i świetnie napisane postacie."
        }

        self.client.force_authenticate(user=self.other_user)
        res1 = self.client.post(url, payload, format='json')
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res1.data['game_metrics']['reviews_count'], 1)
        self.assertEqual(res1.data['game_metrics']['rating_sum'], 10)
        self.assertEqual(res1.data['game_metrics']['average_rating'], 10.0)

        # Ponowna próba dodania recenzji tej samej gry przez tego samego użytkownika -> 409 Conflict
        res2 = self.client.post(url, payload, format='json')
        self.assertEqual(res2.status_code, status.HTTP_409_CONFLICT)

    def test_bulk_moderate_reviews_and_stats_aggregations(self):
        """Testuje transakcyjną moderację recenzji, blokadę 403 dla nie-właściciela oraz raport stats."""
        user2 = User.objects.create_user(username='third_user', password='SafePassword123!')
        Review.objects.create(
            game=self.game, author=self.other_user, rating=8,
            title="Bardzo dobra", content="Świetny klimat.", is_approved=False
        )
        Review.objects.create(
            game=self.game, author=user2, rating=4,
            title="Średnia", content="Nie przypadła mi do gustu.", is_approved=False
        )

        moderate_url = f'/api/v1/games/{self.game.id}/bulk_moderate_reviews/'
        stats_url = f'/api/v1/games/{self.game.id}/stats/'

        # 1. Zwykły recenzent (nie-właściciel gry) otrzymuje 403 Forbidden
        self.client.force_authenticate(user=self.other_user)
        res_forbidden = self.client.post(moderate_url, {"approve": True}, format='json')
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Właściciel gry zatwierdza atomowo tylko recenzje z oceną >= 7
        self.client.force_authenticate(user=self.owner)
        res_ok = self.client.post(moderate_url, {"approve": True, "min_rating": 7}, format='json')
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(res_ok.data['updated_count'], 1)
        self.assertEqual(res_ok.data['approved_reviews_count'], 1)
        self.assertEqual(res_ok.data['rating_sum'], 8)
        self.assertEqual(res_ok.data['average_rating'], 8.0)

        # 3. Raport analityczny /stats/ zwraca spójne agregacje Count/Sum/Avg
        res_stats = self.client.get(stats_url)
        self.assertEqual(res_stats.status_code, status.HTTP_200_OK)
        self.assertEqual(res_stats.data['total_reviews'], 2)
        self.assertEqual(res_stats.data['approved_reviews'], 1)
        self.assertEqual(res_stats.data['pending_reviews'], 1)
        self.assertEqual(res_stats.data['rating_sum'], 8)
        self.assertEqual(res_stats.data['average_rating'], 8.0)
        self.assertEqual(res_stats.data['approval_rate_percent'], 50.0)