# Macierz uprawnień i testów bezpieczeństwa API – Recenzje Gier

Testy przeprowadzono przy użyciu uwierzytelniania JWT (`Authorization: Bearer <access_token>`) dla czterech ról:
- **Anonim** – brak nagłówka `Authorization`
- **gracz_a** – zwykły zalogowany użytkownik (właściciel gry szkicu oraz własnej recenzji)
- **gracz_b** – inny zwykły zalogowany użytkownik (niebędący właścicielem zasobów `gracz_a`)
- **admin** – superużytkownik (`is_staff=True`)

## Tabela wyników testów bezpieczeństwa

| Lp. | Scenariusz testowy | Metoda i endpoint | Rola / Użytkownik | Oczekiwany kod | Wynik |
| :-: | :--- | :--- | :--- | :-: | :-: |
| 1 | Pobranie listy opublikowanych gier (lekki `GameListSerializer`) | `GET /api/v1/games/` | Anonim | **200 OK** | Zaliczony |
| 2 | Pobranie statystyk portalu (`PortalSummaryAPIView`) | `GET /api/v1/summary/` | Anonim | **200 OK** | Zaliczony |
| 3 | Odczyt profilu bieżącego użytkownika | `GET /api/me/` | `gracz_a` | **200 OK** | Zaliczony |
| 4 | Przełączenie statusu publikacji własnej gry (`publish_toggle`) | `POST /api/v1/games/{id_gry_a}/publish_toggle/` | `gracz_a` | **200 OK** | Zaliczony |
| 5 | Próba dostępu do `/api/me/` bez tokena JWT | `GET /api/me/` | Anonim | **401 Unauthorized** | Zaliczony |
| 6 | Próba utworzenia nowej gry bez logowania | `POST /api/v1/games/` | Anonim | **401 Unauthorized** | Zaliczony |
| 7 | Próba dodania recenzji bez tokena JWT | `POST /api/v1/reviews/` | Anonim | **401 Unauthorized** | Zaliczony |
| 8 | Próba dodania nowego gatunku przez zwykłego użytkownika (`IsAdminOrReadOnly`) | `POST /api/v1/genres/` | `gracz_a` | **403 Forbidden** | Zaliczony |
| 9 | Próba edycji cudzej recenzji (`IsOwnerOrReadOnly`) | `PATCH /api/v1/reviews/{id_recenzji_a}/` | `gracz_b` | **403 Forbidden** | Zaliczony |
| 10 | Próba usunięcia cudzej gry (`IsOwnerOrReadOnly`) | `DELETE /api/v1/games/{id_gry_a}/` | `gracz_b` | **403 Forbidden** | Zaliczony |
| 11 | Próba dodania recenzji do nieopublikowanej gry (`CanReviewPublishedGame`) | `POST /api/v1/reviews/` (z `game`: ID szkicu) | `gracz_b` | **403 Forbidden** | Zaliczony |
| 12 | Próba podejrzenia nieopublikowanego szkicu gry należącego do `gracz_a` (izolacja `models.Q`) | `GET /api/v1/games/{id_szkicu_a}/` | `gracz_b` | **404 Not Found** | Zaliczony |
| 13 | Próba podejrzenia niezatwierdzonej/roboczej recenzji `gracz_a` (izolacja `models.Q`) | `GET /api/v1/reviews/{id_roboczej_a}/` | `gracz_b` | **404 Not Found** | Zaliczony |
| 14 | Podgląd nieopublikowanego szkicu gry przez jego właściciela | `GET /api/v1/games/{id_szkicu_a}/` | `gracz_a` | **200 OK** | Zaliczony |
| 15 | Podgląd i edycja dowolnego szkicu gry przez administratora | `GET /api/v1/games/{id_szkicu_a}/` | `admin` | **200 OK** | Zaliczony |