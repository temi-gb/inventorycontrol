import io

import xlsxwriter
from django.db.models import Q
from django.http import HttpResponse
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.authtoken.serializers import AuthTokenSerializer
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from api import serializers as ser
from control.exceptions import StoreError
from control.store import ModelStore
from items.models import Item
from items.store import api as items_api
from reporting import services
from reporting.models import StockLevel, StockMovement

NOT_FOUND = {"detail": "Not found."}


class LoginView(APIView):
    """POST {"username", "password"} -> {"token"}. Send it as `Authorization: Token <token>`."""

    authentication_classes = []
    permission_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        s = AuthTokenSerializer(data=request.data, context={"request": request})
        s.is_valid(raise_exception=True)
        token, _ = Token.objects.get_or_create(user=s.validated_data["user"])
        return Response({"token": token.key})


class MeView(APIView):
    """Who am I and what may I do (handy for checking a role from Postman)."""

    def get(self, request):
        u = request.user
        return Response({"username": u.get_username(), "is_superuser": u.is_superuser,
                         "roles": sorted(u.groups.values_list("name", flat=True)),
                         "permissions": sorted(u.get_all_permissions())})


def entity_views(store: ModelStore, serializer_class):
    class ListCreate(APIView):
        perm_model = store.model

        def get(self, request):
            rows = store.list()
            q = request.GET.get("q", "").strip().lower()
            if q:
                rows = [r for r in rows if any(q in str(v).lower() for v in r.values())]
            return Response(rows)

        def post(self, request):
            s = serializer_class(data=request.data)
            s.is_valid(raise_exception=True)
            return Response(store.create(**s.validated_data), status=status.HTTP_201_CREATED)

    class Detail(APIView):
        perm_model = store.model

        def get(self, request, code):
            obj = store.get(code)
            return Response(obj) if obj else Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)

        def _update(self, request, code, partial):
            if not store.get(code):
                return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
            data = request.data.copy()
            data["code"] = code
            s = serializer_class(data=data, partial=partial)
            s.is_valid(raise_exception=True)
            return Response(store.update(code, **{k: v for k, v in s.validated_data.items() if k != "code"}))

        def put(self, request, code):
            return self._update(request, code, partial=False)

        def patch(self, request, code):
            return self._update(request, code, partial=True)

        def delete(self, request, code):
            if not store.get(code):
                return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
            store.delete(code)
            return Response(status=status.HTTP_204_NO_CONTENT)

    return ListCreate, Detail


class ItemLookupView(APIView):
    """GET ?code=<barcode or item code> (what a scanner types) -> the item."""

    perm_model = Item

    def get(self, request):
        value = request.GET.get("code", "").strip()
        item = Item.objects.filter(Q(barcode=value) | Q(code__iexact=value)).first() if value else None
        if not item:
            return Response({"detail": f"No item matches {value!r}."}, status=status.HTTP_404_NOT_FOUND)
        return Response(items_api.get(item.code))


class ItemSummaryView(APIView):
    """One item with stock by warehouse, open purchase order lines and movement history."""

    perm_model = Item

    def get(self, request, code):
        try:
            item = Item.objects.get(code=code)
        except Item.DoesNotExist:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        costs = request.user.has_perm("reporting.view_valuation")
        return Response(services.item_summary(item, include_costs=costs))


class StockLevelsView(APIView):
    perm_model = StockLevel

    def get(self, request):
        return Response(services.stock_levels(request.GET.get("warehouse") or None))


class StockExportView(APIView):
    perm_model = StockLevel

    def get(self, request):
        buf = io.BytesIO()
        wb = xlsxwriter.Workbook(buf, {"in_memory": True})
        ws = wb.add_worksheet("Stock")
        ws.write_row(0, 0, ["SKU", "Warehouse", "Quantity"])
        for i, r in enumerate(services.stock_levels(request.GET.get("warehouse") or None), start=1):
            ws.write_row(i, 0, [r["sku"], r["warehouse"], r["quantity"]])
        wb.close()
        resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = 'attachment; filename="stock.xlsx"'
        return resp


def _level(sku, warehouse):
    level = StockLevel.objects.filter(item__code=sku, warehouse__code=warehouse).first()
    return {"sku": sku, "warehouse": warehouse, "quantity": level.quantity if level else 0}


class AdjustStockView(APIView):
    perm = "reporting.adjust_stock"

    def post(self, request):
        s = ser.AdjustSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        services.adjust_stock(d["sku"], d["warehouse"], d["quantity"], d["reason"], user=request.user.get_username())
        return Response(_level(d["sku"], d["warehouse"]), status=status.HTTP_201_CREATED)


class TransferStockView(APIView):
    perm = "reporting.transfer_stock"

    def post(self, request):
        s = ser.TransferSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        services.transfer_stock(d["sku"], d["from_warehouse"], d["to_warehouse"], d["quantity"], user=request.user.get_username())
        return Response({"from": _level(d["sku"], d["from_warehouse"]), "to": _level(d["sku"], d["to_warehouse"])},
                        status=status.HTTP_201_CREATED)


class LowStockView(APIView):
    perm_model = StockLevel

    def get(self, request):
        return Response(services.low_stock_rows())


class MovementsView(APIView):
    perm_model = StockMovement

    def get(self, request):
        limit = request.GET.get("limit", "200")
        if not limit.isdigit() or not 0 < int(limit) <= 1000:
            raise StoreError("limit must be a number between 1 and 1000.")
        return Response(services.list_movements(request.GET.get("sku") or None, request.GET.get("warehouse") or None, int(limit)))


class ValuationView(APIView):
    perm = "reporting.view_valuation"

    def get(self, request):
        return Response(services.valuation(request.GET.get("warehouse") or None))


class DashboardView(APIView):
    perm = "items.view_item"

    def get(self, request):
        return Response(services.dashboard(include_value=request.user.has_perm("reporting.view_valuation")))

