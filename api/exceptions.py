from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from control.exceptions import StoreError


def handler(exc, context):
    """Business-rule failures (duplicates, unknown codes, insufficient stock, ...) become 400 {"detail": ...}."""
    if isinstance(exc, StoreError):
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return exception_handler(exc, context)
