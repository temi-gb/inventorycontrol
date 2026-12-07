from rest_framework.permissions import BasePermission

ACTIONS = {"GET": "view", "HEAD": "view", "OPTIONS": "view", "POST": "add", "PUT": "change", "PATCH": "change", "DELETE": "delete"}


class RolePermission(BasePermission):
    """Default for every endpoint: the caller must be logged in and hold the permission the view asks for.

    A view sets either `perm` (a full "app.codename") or `perm_model` (the Django model permission matching the HTTP
    method). A view with neither only needs a logged-in user.
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        perm = getattr(view, "perm", None)
        if perm is None:
            model = getattr(view, "perm_model", None)
            if model is None:
                return True
            perm = f"{model._meta.app_label}.{ACTIONS[request.method]}_{model._meta.model_name}"
        return user.has_perm(perm)
