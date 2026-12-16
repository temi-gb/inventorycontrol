"""Stock queries and the two operations that change stock. Every change writes an audit movement."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from control.exceptions import StoreError
from items.models import Item
from items.store import api as item_api
from reporting.models import StockCount, StockCountLine, StockLevel, StockMovement
from purchasing.models import PurchaseOrder, PurchaseOrderLine
from suppliers.store import api as supplier_api
from warehouses.models import Warehouse
from warehouses.store import api as warehouse_api


def stock_levels(warehouse=None):
    qs = StockLevel.objects.exclude(quantity=0).select_related("item", "warehouse")
    if warehouse:
        qs = qs.filter(warehouse__code=warehouse)
    return [{"sku": s.item.code, "warehouse": s.warehouse.code, "quantity": s.quantity} for s in qs]


def list_movements(sku=None, warehouse=None, limit=200):
    qs = StockMovement.objects.select_related("item", "warehouse")
    if sku:
        qs = qs.filter(item__code=sku)
    if warehouse:
        qs = qs.filter(warehouse__code=warehouse)
    return [
        {
            "timestamp": m.created.strftime("%Y-%m-%d %H:%M"),
            "sku": m.item.code,
            "warehouse": m.warehouse.code,
            "quantity": m.quantity,
            "reason": m.reason,
            "user": m.user,
        }
        for m in qs[:limit]
    ]


def _lookup(model, code):
    try:
        return model.objects.get(code=code)
    except model.DoesNotExist:
        raise StoreError(f"Unknown {model._meta.verbose_name} {code}.")


def _apply(item, warehouse, delta, reason, user):
    level, _ = StockLevel.objects.select_for_update().get_or_create(item=item, warehouse=warehouse)
    if level.quantity + delta < 0:
        raise StoreError(f"Insufficient stock of {item.code} in {warehouse.code} (have {level.quantity}).")
    level.quantity += delta
    level.save()
    StockMovement.objects.create(item=item, warehouse=warehouse, quantity=delta, reason=reason, user=user)


@transaction.atomic
def adjust_stock(sku, warehouse, quantity, reason="", user=""):
    if quantity == 0:
        raise StoreError("Quantity cannot be zero.")
    _apply(_lookup(Item, sku), _lookup(Warehouse, warehouse), quantity, reason, user)


@transaction.atomic
def transfer_stock(sku, from_warehouse, to_warehouse, quantity, user=""):
    if quantity <= 0:
        raise StoreError("Quantity must be positive.")
    if from_warehouse == to_warehouse:
        raise StoreError("Cannot transfer to the same warehouse.")
    item = _lookup(Item, sku)
    source, target = _lookup(Warehouse, from_warehouse), _lookup(Warehouse, to_warehouse)
    _apply(item, source, -quantity, f"transfer to {target.code}", user)
    _apply(item, target, quantity, f"transfer from {source.code}", user)


@transaction.atomic
def start_count(warehouse, user=""):
    return StockCount.objects.create(warehouse=_lookup(Warehouse, warehouse), user=user)


@transaction.atomic
def post_count(count_id, lines, user=""):
    """Post a stocktake: compare each counted line with stock as it was when that shelf was counted.

    Decision: the system quantity is rebuilt from the movement log up to the counter's own `counted_at`.
    Evidence: every stock change goes through _apply, and the log total equals the stored quantity for every
    level (checked). A snapshot at count start double-counts a delivery shelved before counting (120), live
    stock at posting erases one booked after counting (80), and the server's entry time is the same as live
    stock because lines arrive at posting. Differences are posted through _apply so the audit log stays complete.
    """
    count = StockCount.objects.select_for_update().filter(pk=count_id).first()
    if count is None:
        raise StoreError(f"Unknown stock count {count_id}.")
    if count.status != "open":
        raise StoreError(f"Count {count.pk} is already posted.")
    now = timezone.now()
    results = []
    for line in lines:
        item = _lookup(Item, line["sku"])
        if not count.started <= line["counted_at"] <= now:
            raise StoreError(f"{item.code}: counted_at must be between the start of the count and now.")
        logged = StockMovement.objects.filter(item=item, warehouse=count.warehouse, created__lte=line["counted_at"])
        system = logged.aggregate(s=Sum("quantity"))["s"] or 0
        difference = line["quantity"] - system
        StockCountLine.objects.create(count=count, item=item, counted=line["quantity"], counted_at=line["counted_at"],
                                      system_quantity=system, difference=difference)
        if difference:  # adjust_stock refuses zero, and a matching line needs no correction
            _apply(item, count.warehouse, difference, f"stocktake #{count.pk}", user)
        results.append({"sku": item.code, "counted": line["quantity"], "system_quantity": system, "difference": difference})
    count.status, count.posted = "posted", now
    count.save(update_fields=["status", "posted"])
    return {"id": count.pk, "status": count.status, "lines": results}


def valuation(warehouse=None):
    """Stock value at cost per item. Items with stock but no cost price are flagged, not valued."""
    qs = StockLevel.objects.exclude(quantity=0)
    if warehouse:
        qs = qs.filter(warehouse__code=warehouse)
    rows, total, retail, missing = [], Decimal("0"), Decimal("0"), 0
    for r in qs.values("item__code", "item__name", "item__cost_price", "item__sale_price").annotate(qty=Sum("quantity")).order_by("item__code"):
        cost, price, qty = r["item__cost_price"], r["item__sale_price"], r["qty"]
        value = cost * qty if cost is not None else None
        if value is None:
            missing += 1
        else:
            total += value
        if price is not None:
            retail += price * qty
        rows.append({"code": r["item__code"], "name": r["item__name"], "quantity": qty, "cost_price": cost,
                     "sale_price": price, "value": value})
    return {"rows": rows, "total": total, "retail": retail, "missing_cost": missing}


def low_stock_rows(levels=None, items=None):
    """Items whose total on-hand quantity is below their reorder level, biggest shortfall first."""
    levels = stock_levels() if levels is None else levels
    items = item_api.list() if items is None else items
    on_hand = {}
    for r in levels:
        on_hand[r["sku"]] = on_hand.get(r["sku"], 0) + r["quantity"]
    rows = []
    for item in items:
        level = item.get("reorder_level")
        if level is None:
            continue
        qty = on_hand.get(item["code"], 0)
        if qty < level:
            rows.append({**item, "on_hand": qty, "shortfall": level - qty})
    return sorted(rows, key=lambda r: -r["shortfall"])


def dashboard(include_value=False):
    items, levels = item_api.list(), stock_levels()
    low = low_stock_rows(levels, items)
    data = {
        "item_count": len(items),
        "supplier_count": len(supplier_api.list()),
        "warehouse_count": len(warehouse_api.list()),
        "total_units": sum(r["quantity"] for r in levels),
        "low_stock_count": len(low),
        "low_stock": low[:5],
        "recent_movements": list_movements(limit=5),
        "open_orders": PurchaseOrder.objects.filter(status__in=["ordered", "partial"]).count(),
    }
    if include_value:
        data["stock_value"] = valuation()["total"]
    return data


def item_summary(item, include_costs=False, history_limit=100):
    """One item: its data, stock by warehouse, open purchase order lines and recent movement history."""
    levels = [{"warehouse": l.warehouse.code, "quantity": l.quantity}
              for l in StockLevel.objects.filter(item=item).exclude(quantity=0).select_related("warehouse")]
    total = sum(l["quantity"] for l in levels)
    movements = list_movements(sku=item.code, limit=history_limit)
    open_lines = PurchaseOrderLine.objects.filter(item=item, order__status__in=["ordered", "partial"]).select_related("order", "order__supplier")
    data = {
        "item": item_api.get(item.code),
        "stock": levels,
        "total_quantity": total,
        "below_reorder": item.reorder_level is not None and total < item.reorder_level,
        "open_order_lines": [
            {"order": l.order.number, "supplier": l.order.supplier.code, "outstanding": l.outstanding} for l in open_lines
        ],
        "movements": movements,
    }
    if include_costs and item.cost_price is not None:
        data["stock_value"] = total * item.cost_price
    return data
