from decimal import Decimal

from rest_framework import serializers

Money = dict(max_digits=12, decimal_places=2, min_value=Decimal("0"), required=False, allow_null=True)


class CodeNameSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=50)
    name = serializers.CharField(max_length=200)


class ItemSerializer(CodeNameSerializer):
    description = serializers.CharField(required=False, allow_blank=True)
    unit = serializers.CharField(max_length=20, default="each")
    barcode = serializers.CharField(max_length=64, required=False, allow_blank=True, allow_null=True)
    cost_price = serializers.DecimalField(**Money)
    sale_price = serializers.DecimalField(**Money)
    reorder_level = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    supplier = serializers.CharField(max_length=50, required=False, allow_blank=True, allow_null=True)


class SupplierSerializer(CodeNameSerializer):
    contact_name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone = serializers.CharField(max_length=50, required=False, allow_blank=True)


class WarehouseSerializer(CodeNameSerializer):
    address = serializers.CharField(max_length=300, required=False, allow_blank=True)
    active = serializers.BooleanField(default=True)


class AdjustSerializer(serializers.Serializer):
    sku = serializers.CharField()
    warehouse = serializers.CharField()
    quantity = serializers.IntegerField(help_text="Signed change: positive adds stock, negative removes it")
    reason = serializers.CharField(required=False, allow_blank=True, max_length=100, default="")


class TransferSerializer(serializers.Serializer):
    sku = serializers.CharField()
    from_warehouse = serializers.CharField()
    to_warehouse = serializers.CharField()
    quantity = serializers.IntegerField()


class OrderLineSerializer(serializers.Serializer):
    item = serializers.CharField(help_text="Item code")
    quantity_ordered = serializers.IntegerField(min_value=1)
    unit_cost = serializers.DecimalField(**Money)


class OrderSerializer(serializers.Serializer):
    supplier = serializers.CharField(help_text="Supplier code")
    warehouse = serializers.CharField(help_text="Delivery warehouse code")
    expected_date = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    lines = OrderLineSerializer(many=True, allow_empty=False)


class ReceiveLineSerializer(serializers.Serializer):
    item = serializers.CharField(help_text="Item code of the order line")
    quantity = serializers.IntegerField(min_value=0)


class ReceiveSerializer(serializers.Serializer):
    lines = ReceiveLineSerializer(many=True, allow_empty=False)


def order_data(order):
    """JSON shape of a purchase order (lines reference items by code)."""
    return {
        "number": order.number,
        "status": order.status,
        "supplier": order.supplier.code,
        "warehouse": order.warehouse.code,
        "expected_date": order.expected_date,
        "notes": order.notes,
        "created_by": order.created_by,
        "created": order.created,
        "total": order.total,
        "lines": [
            {
                "item": l.item.code,
                "quantity_ordered": l.quantity_ordered,
                "quantity_received": l.quantity_received,
                "outstanding": l.outstanding,
                "unit_cost": l.unit_cost,
            }
            for l in order.lines.all()
        ],
    }
