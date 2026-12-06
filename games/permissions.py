from rest_framework import permissions
from .models import Game


class IsAdminOrReadOnly(permissions.BasePermission):
    """
    Odczyt (GET, HEAD, OPTIONS) dostępny dla każdego.
    Modyfikacja wyłącznie dla administratorów (is_staff).
    """
    message = "Tylko administratorzy mogą modyfikować słowniki gatunków i platform."

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_staff)


class IsOwnerOrReadOnly(permissions.BasePermission):
    """
    Uprawnienie obiektowe dla modeli Game (added_by) oraz Review (author):
    - Odczyt dozwolony dla każdego.
    - Edycja, usunięcie lub zmiana stanu wyłącznie dla właściciela obiektu lub administratora.
    """
    message = "Nie jesteś właścicielem tego zasobu. Brak uprawnień do modyfikacji."

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        if request.user and request.user.is_staff:
            return True
        owner = getattr(obj, 'author', None) or getattr(obj, 'added_by', None)
        return owner == request.user


class CanReviewPublishedGame(permissions.BasePermission):
    """
    Kontrola dostępu zależna od stanu powiązanego zasobu (Game):
    Zabrania dodawania recenzji (POST) do gier nieopublikowanych (is_published=False).
    """
    message = "Nie można dodać recenzji do nieopublikowanej gry."

    def has_permission(self, request, view):
        if request.method != 'POST':
            return True
        if request.user and request.user.is_staff:
            return True

        game_id = request.data.get('game')
        if not game_id:
            return True

        try:
            game = Game.objects.get(pk=game_id)
        except (Game.DoesNotExist, ValueError, TypeError):
            return True

        return game.is_published