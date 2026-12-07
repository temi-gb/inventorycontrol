"""Purchase order workflow: draft -> ordered -> (partially) received, or cancelled."""
from django.db import transaction

from control.exceptions import StoreError
from items.models import Item
from purchasing.models import PurchaseOrder as PO
from purchasing.models import PurchaseOrderLine
from reporting import services as stock
from suppliers.models import Supplier
from warehouses.models import Warehouse


def _lookup(model, code):
    try:
        return model.objects.get(code=code)
    except model.DoesNotExist:
        raise StoreError(f"Unknown {model._meta.verbose_name} {code}.")


@transaction.atomic
def save_order(data, user="", order=None):
    """Create a draft order, or replace the header and lines of an existing draft. `lines` reference items by code."""
    if order is not None:
        order = PO.objects.select_for_update().get(pk=order.pk)
        if not order.editable:
            raise StoreError(f"{order.number} is {order.get_status_display().lower()} and can no longer be edited.")
    codes = [l["item"] for l in data["lines"]]
    if not codes:
        raise StoreError("Add at least one line.")
    if len(codes) != len(set(codes)):
        raise StoreError("Each item can appear only once; combine the quantities.")
    items = {c: _lookup(Item, c) for c in codes}
    order = order or PO(created_by=user)
    order.supplier = _lookup(Supplier, data["supplier"])
    order.warehouse = _lookup(Warehouse, data["warehouse"])
    order.expected_date = data.get("expected_date")
    order.notes = data.get("notes", "")
    order.save()
    order.lines.all().delete()
    PurchaseOrderLine.objects.bulk_create(
        PurchaseOrderLine(order=order, item=items[l["item"]], quantity_ordered=l["quantity_ordered"], unit_cost=l.get("unit_cost"))
        for l in data["lines"]
    )
    return order


@transaction.atomic
def delete_order(order):
    order = PO.objects.select_for_update().get(pk=order.pk)
    if not order.editable:
        raise StoreError(f"{order.number} is {order.get_status_display().lower()}; cancel it instead of deleting.")
    order.delete()


@transaction.atomic
def place_order(order):
    order = PO.objects.select_for_update().get(pk=order.pk)
    if order.status != PO.Status.DRAFT:
        raise StoreError(f"{order.number} is already {order.get_status_display().lower()}.")
    if not order.lines.exists():
        raise StoreError("Add at least one line before placing the order.")
    order.status = PO.Status.ORDERED
    order.save(update_fields=["status"])
    return order


@transaction.atomic
def cancel_order(order):
    order = PO.objects.select_for_update().get(pk=order.pk)
    if order.status not in (PO.Status.DRAFT, PO.Status.ORDERED):
        raise StoreError(f"{order.number} can't be cancelled once goods have been received.")
    order.status = PO.Status.CANCELLED
    order.save(update_fields=["status"])
    return order


@transaction.atomic
def receive(order, quantities, user=""):
    """Book goods in. `quantities` maps line id -> units arriving now. Updates stock, item cost and status."""
    order = PO.objects.select_for_update().get(pk=order.pk)
    if order.status not in (PO.Status.ORDERED, PO.Status.PARTIAL):
        raise StoreError(f"{order.number} is {order.get_status_display().lower()} and can't be received.")
    lines = {l.pk: l for l in order.lines.select_related("item")}
    arriving = {pk: q for pk, q in quantities.items() if q}
    if not arriving:
        raise StoreError("Enter a quantity for at least one line.")
    for pk, qty in arriving.items():
        line = lines.get(pk)
        if line is None:
            raise StoreError("Unknown order line.")
        if qty < 0 or qty > line.outstanding:
            raise StoreError(f"{line.item.code}: can receive at most {line.outstanding} more.")
        stock.adjust_stock(line.item.code, order.warehouse.code, qty, f"received {order.number}", user)
        line.quantity_received += qty
        line.save(update_fields=["quantity_received"])
        if line.unit_cost is not None:  # latest purchase cost becomes the item's cost price
            line.item.cost_price = line.unit_cost
            line.item.save(update_fields=["cost_price"])
    done = all(l.outstanding == 0 for l in lines.values())
    order.status = PO.Status.RECEIVED if done else PO.Status.PARTIAL
    order.save(update_fields=["status"])
    return order
