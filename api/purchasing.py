from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from api import serializers as ser
from control.exceptions import StoreError
from purchasing import services
from purchasing.models import PurchaseOrder

NOT_FOUND = {"detail": "Not found."}


def _order(number):
    return PurchaseOrder.objects.select_related("supplier", "warehouse").prefetch_related("lines__item").filter(number=number).first()


def _respond(order, code=status.HTTP_200_OK):
    return Response(ser.order_data(_order(order.number)), status=code)


class OrderList(APIView):
    perm_model = PurchaseOrder

    def get(self, request):
        orders = PurchaseOrder.objects.select_related("supplier", "warehouse").prefetch_related("lines__item")
        if request.GET.get("status"):
            orders = orders.filter(status=request.GET["status"])
        return Response([ser.order_data(o) for o in orders])

    def post(self, request):
        s = ser.OrderSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return _respond(services.save_order(s.validated_data, user=request.user.get_username()), status.HTTP_201_CREATED)


class OrderDetail(APIView):
    perm_model = PurchaseOrder

    def get(self, request, number):
        order = _order(number)
        return Response(ser.order_data(order)) if order else Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)

    def put(self, request, number):
        """Replace a draft order's header and lines."""
        order = _order(number)
        if not order:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        s = ser.OrderSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return _respond(services.save_order(s.validated_data, order=order))

    def delete(self, request, number):
        order = _order(number)
        if not order:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        services.delete_order(order)
        return Response(status=status.HTTP_204_NO_CONTENT)


class _Action(APIView):
    """POST-only workflow step on an order."""

    def post(self, request, number):
        order = _order(number)
        if not order:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        self.run(order, request)
        return _respond(order)


class Place(_Action):
    perm = "purchasing.change_purchaseorder"

    def run(self, order, request):
        services.place_order(order)


class Cancel(_Action):
    perm = "purchasing.change_purchaseorder"

    def run(self, order, request):
        services.cancel_order(order)


class Receive(_Action):
    """Body: {"lines": [{"item": "WID-001", "quantity": 6}]}. Books stock in and updates item cost and order status."""

    perm = "purchasing.receive_purchaseorder"

    def run(self, order, request):
        s = ser.ReceiveSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        by_item = {l.item.code: l.pk for l in order.lines.all()}
        quantities = {}
        for line in s.validated_data["lines"]:
            if line["item"] not in by_item:
                raise StoreError(f"{line['item']} is not on {order.number}.")
            if by_item[line["item"]] in quantities:
                raise StoreError(f"{line['item']} appears more than once.")
            quantities[by_item[line["item"]]] = line["quantity"]
        services.receive(order, quantities, user=request.user.get_username())
