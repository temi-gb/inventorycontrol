from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from rest_framework.test import APIClient

from control.exceptions import StoreError
from items.models import Item
from purchasing import services as po_services
from purchasing.models import PurchaseOrder
from reporting import services
from reporting.models import StockLevel, StockMovement
from suppliers.models import Supplier
from warehouses.models import Warehouse

from datetime import timedelta
from django.utils import timezone


def client_as(role=None, username="x"):
    user = User.objects.create_user(username, password="p")
    if role:
        user.groups.add(Group.objects.get(name=role))
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def anon(db):
    return APIClient()


@pytest.fixture
def manager(db):
    return client_as("Manager", "mgr")


@pytest.fixture
def world(db):
    sup = Supplier.objects.create(code="S1", name="Acme")
    Warehouse.objects.create(code="W1", name="Main")
    Warehouse.objects.create(code="W2", name="Second")
    Item.objects.create(code="A", name="Alpha", barcode="111", cost_price="2.00", sale_price="5.00", reorder_level=10, supplier=sup)
    Item.objects.create(code="B", name="Beta")  # no cost


# --- authentication ---------------------------------------------------------

def test_token_login_and_use(anon, db):
    User.objects.create_user("bob", password="pw")
    assert anon.post("/api/auth/token/", {"username": "bob", "password": "bad"}, format="json").status_code == 400
    r = anon.post("/api/auth/token/", {"username": "bob", "password": "pw"}, format="json")
    assert r.status_code == 200
    anon.credentials(HTTP_AUTHORIZATION=f"Token {r.json()['token']}")
    assert anon.get("/api/me/").json()["username"] == "bob"


def test_basic_auth_works(anon, db):
    import base64

    User.objects.create_user("bob", password="pw")
    anon.credentials(HTTP_AUTHORIZATION="Basic " + base64.b64encode(b"bob:pw").decode())
    assert anon.get("/api/me/").status_code == 200


def test_unauthenticated_is_401_and_healthz_is_open(anon):
    assert anon.get("/api/items/").status_code == 401
    assert anon.get("/api/stock/").status_code == 401
    assert anon.get("/healthz/").json() == {"status": "ok"}


# --- roles & permissions ----------------------------------------------------

def test_roles_exist_with_expected_permissions(db):
    perms = lambda g: set(Group.objects.get(name=g).permissions.values_list("codename", flat=True))
    assert "view_item" in perms("Viewer") and "adjust_stock" not in perms("Viewer") and "delete_item" not in perms("Viewer")
    assert {"adjust_stock", "transfer_stock", "receive_purchaseorder"} <= perms("Operator")
    assert "add_item" not in perms("Operator")
    assert {"delete_item", "view_valuation", "delete_warehouse"} <= perms("Manager")


def test_user_without_role_has_no_access(world):
    c = client_as()
    for path in ("/api/items/", "/api/suppliers/", "/api/warehouses/", "/api/stock/", "/api/movements/", "/api/purchase-orders/",
                 "/api/dashboard/", "/api/items/lookup/?code=A", "/api/items/A/summary/"):
        assert c.get(path).status_code == 403, path
    assert c.get("/api/me/").json()["roles"] == []


def test_viewer_can_read_but_not_write(world):
    c = client_as("Viewer")
    for path in ("/api/items/", "/api/items/A/", "/api/suppliers/", "/api/warehouses/", "/api/stock/", "/api/stock/low/",
                 "/api/movements/", "/api/purchase-orders/", "/api/dashboard/"):
        assert c.get(path).status_code == 200, path
    assert c.get("/api/valuation/").status_code == 403
    assert c.post("/api/items/", {"code": "Z", "name": "z"}, format="json").status_code == 403
    assert c.patch("/api/items/A/", {"name": "x"}, format="json").status_code == 403
    assert c.delete("/api/items/A/").status_code == 403
    body = {"sku": "A", "warehouse": "W1", "quantity": 5}
    assert c.post("/api/stock/adjust/", body, format="json").status_code == 403
    assert not StockLevel.objects.exists()
    assert "stock_value" not in c.get("/api/dashboard/").json()


def test_operator_does_stock_work_but_not_catalogue(world):
    c = client_as("Operator")
    assert c.post("/api/stock/adjust/", {"sku": "A", "warehouse": "W1", "quantity": 5}, format="json").status_code == 201
    assert c.post("/api/items/", {"code": "Z", "name": "z"}, format="json").status_code == 403
    assert c.delete("/api/items/A/").status_code == 403
    assert c.get("/api/valuation/").status_code == 403


def test_manager_can_everything(world, manager):
    assert manager.get("/api/valuation/").status_code == 200
    assert manager.delete("/api/items/B/").status_code == 204
    assert manager.post("/api/items/", {"code": "Z", "name": "z"}, format="json").status_code == 201


def test_assign_role_command_replaces_role(db):
    user = User.objects.create_user("bob")
    call_command("assign_role", "bob", "Operator")
    call_command("assign_role", "bob", "Viewer")
    assert list(user.groups.values_list("name", flat=True)) == ["Viewer"]
    call_command("setup_roles")
    assert Group.objects.filter(name="Viewer").count() == 1


# --- catalogue CRUD ---------------------------------------------------------

def test_entity_crud(manager):
    c = manager
    assert c.post("/api/items/", {"code": "A1", "name": "Alpha"}, format="json").status_code == 201
    assert c.get("/api/items/").json()[0]["code"] == "A1"
    assert c.get("/api/items/A1/").json()["name"] == "Alpha"
    assert c.put("/api/items/A1/", {"name": "Beta"}, format="json").json()["name"] == "Beta"
    assert c.get("/api/items/ZZ/").status_code == 404
    assert c.put("/api/items/ZZ/", {"name": "x"}, format="json").status_code == 404
    assert c.delete("/api/items/A1/").status_code == 204
    assert c.delete("/api/items/A1/").status_code == 404
    assert c.post("/api/items/", {"code": "x"}, format="json").status_code == 400


def test_patch_changes_only_given_fields(manager, world):
    r = manager.patch("/api/items/A/", {"reorder_level": 3}, format="json")
    assert r.status_code == 200 and r.json()["reorder_level"] == 3 and r.json()["name"] == "Alpha"
    assert Item.objects.get(code="A").barcode == "111"


def test_search_list(manager, world):
    assert [i["code"] for i in manager.get("/api/items/?q=alp").json()] == ["A"]
    assert [i["code"] for i in manager.get("/api/items/?q=111").json()] == ["A"]  # barcode
    assert manager.get("/api/items/?q=zzz").json() == []


def test_business_errors_are_400(manager):
    manager.post("/api/items/", {"code": "A1", "name": "Alpha"}, format="json")
    r = manager.post("/api/items/", {"code": "A1", "name": "Again"}, format="json")
    assert r.status_code == 400 and "already exists" in r.json()["detail"]
    r = manager.post("/api/items/", {"code": "A2", "name": "x", "supplier": "NOPE"}, format="json")
    assert r.status_code == 400 and "Unknown supplier" in r.json()["detail"]


def test_field_validation_and_blank_optionals(manager):
    r = manager.post("/api/suppliers/", {"code": "S1", "name": "A", "email": "bad"}, format="json")
    assert r.status_code == 400 and "email" in r.json()
    assert manager.post("/api/items/", {"code": "I", "name": "W", "reorder_level": -1}, format="json").status_code == 400
    assert manager.post("/api/items/", {"code": "I", "name": "W", "cost_price": "-5"}, format="json").status_code == 400
    r = manager.post("/api/items/", {"code": "I1", "name": "W", "reorder_level": None, "supplier": "", "barcode": ""}, format="json")
    assert r.status_code == 201
    item = Item.objects.get(code="I1")
    assert item.reorder_level is None and item.supplier is None and item.barcode is None and item.unit == "each"


def test_prices_round_trip(manager):
    r = manager.post("/api/items/", {"code": "C", "name": "G", "cost_price": "1.10", "sale_price": None, "barcode": "999"}, format="json")
    assert r.status_code == 201 and r.json()["cost_price"] == "1.10" and r.json()["sale_price"] is None


def test_barcode_unique_blank_allowed(manager, world):
    r = manager.post("/api/items/", {"code": "E", "name": "x", "barcode": "111"}, format="json")
    assert r.status_code == 400
    for code in ("C", "D"):  # many blank barcodes are fine
        assert manager.post("/api/items/", {"code": code, "name": "x", "barcode": ""}, format="json").status_code == 201
    assert manager.patch("/api/items/A/", {"barcode": "111"}, format="json").status_code == 200  # keeps own barcode


def test_deleting_supplier_keeps_items(manager, world):
    assert manager.delete("/api/suppliers/S1/").status_code == 204
    assert Item.objects.get(code="A").supplier is None


def test_cannot_delete_item_or_warehouse_with_history(manager, world):
    services.adjust_stock("A", "W1", 5, "received")
    for path in ("/api/items/A/", "/api/warehouses/W1/"):
        r = manager.delete(path)
        assert r.status_code == 400 and "Cannot delete" in r.json()["detail"]
    assert manager.delete("/api/warehouses/W2/").status_code == 204


def test_item_lookup_by_barcode_or_code(manager, world):
    assert manager.get("/api/items/lookup/?code=111").json()["code"] == "A"
    assert manager.get("/api/items/lookup/?code=b").json()["code"] == "B"
    assert manager.get("/api/items/lookup/?code=nope").status_code == 404
    assert manager.get("/api/items/lookup/").status_code == 404


# --- stock ------------------------------------------------------------------

def test_adjust_stock(manager, world):
    ok = {"sku": "A", "warehouse": "W1", "quantity": 5, "reason": "received"}
    r = manager.post("/api/stock/adjust/", ok, format="json")
    assert r.status_code == 201 and r.json() == {"sku": "A", "warehouse": "W1", "quantity": 5}
    m = StockMovement.objects.get()
    assert (m.quantity, m.reason, m.user) == (5, "received", "mgr")
    assert manager.post("/api/stock/adjust/", {**ok, "quantity": 0}, format="json").status_code == 400
    assert manager.post("/api/stock/adjust/", {**ok, "sku": "Z"}, format="json").status_code == 400
    assert manager.post("/api/stock/adjust/", {"sku": "A"}, format="json").status_code == 400
    r = manager.post("/api/stock/adjust/", {**ok, "quantity": -9}, format="json")
    assert r.status_code == 400 and "Insufficient stock" in r.json()["detail"]
    assert StockLevel.objects.get().quantity == 5 and StockMovement.objects.count() == 1


def test_transfer_stock(manager, world):
    services.adjust_stock("A", "W1", 10, "received")
    ok = {"sku": "A", "from_warehouse": "W1", "to_warehouse": "W2", "quantity": 4}
    r = manager.post("/api/stock/transfer/", ok, format="json")
    assert r.status_code == 201 and r.json()["from"]["quantity"] == 6 and r.json()["to"]["quantity"] == 4
    assert manager.post("/api/stock/transfer/", {**ok, "to_warehouse": "W1"}, format="json").status_code == 400
    assert manager.post("/api/stock/transfer/", {**ok, "quantity": 0}, format="json").status_code == 400
    r = manager.post("/api/stock/transfer/", {**ok, "quantity": 99}, format="json")
    assert r.status_code == 400 and "Insufficient stock" in r.json()["detail"]
    assert StockLevel.objects.get(warehouse__code="W1").quantity == 6


def test_failed_transfer_is_atomic(world):
    services.adjust_stock("A", "W1", 10, "received")
    with pytest.raises(StoreError):
        services.transfer_stock("A", "W1", "NOPE", 3)
    assert StockLevel.objects.get().quantity == 10 and StockMovement.objects.count() == 1


def test_stock_report_filter_and_xlsx(manager, world):
    services.adjust_stock("A", "W1", 3, "received")
    services.adjust_stock("B", "W2", 4, "received")
    assert manager.get("/api/stock/?warehouse=W1").json() == [{"sku": "A", "warehouse": "W1", "quantity": 3}]
    assert len(manager.get("/api/stock/").json()) == 2
    assert manager.get("/api/stock/?warehouse=W3").json() == []
    x = manager.get("/api/stock/export/?warehouse=W1")
    assert x.status_code == 200 and x["Content-Type"].endswith("spreadsheetml.sheet") and x.content[:2] == b"PK"


def test_low_stock_report(manager, world):
    Item.objects.create(code="C", name="Gamma", reorder_level=2)
    Item.objects.create(code="D", name="Delta", reorder_level=5)
    services.adjust_stock("A", "W1", 3, "received")
    services.adjust_stock("A", "W2", 2, "received")
    services.adjust_stock("C", "W1", 9, "received")
    rows = manager.get("/api/stock/low/").json()
    assert [(r["code"], r["on_hand"], r["shortfall"]) for r in rows] == [("A", 5, 5), ("D", 0, 5)]


def test_movements_and_filters(manager, world):
    services.adjust_stock("A", "W1", 5, "received", user="u")
    services.adjust_stock("B", "W1", 1, "received", user="u")
    assert len(manager.get("/api/movements/").json()) == 2
    assert [m["sku"] for m in manager.get("/api/movements/?sku=A").json()] == ["A"]
    assert manager.get("/api/movements/?warehouse=W2").json() == []
    assert len(manager.get("/api/movements/?limit=1").json()) == 1
    assert manager.get("/api/movements/?limit=abc").status_code == 400


def test_dashboard(manager, world):
    services.adjust_stock("A", "W1", 3, "received")
    d = manager.get("/api/dashboard/").json()
    assert (d["item_count"], d["warehouse_count"], d["total_units"], d["low_stock_count"]) == (2, 2, 3, 1)
    assert len(d["recent_movements"]) == 1 and d["stock_value"] == "6.00"


def test_valuation(manager, world):
    services.adjust_stock("A", "W1", 10, "received")
    services.adjust_stock("A", "W2", 5, "received")
    services.adjust_stock("B", "W1", 3, "received")  # uncosted
    v = manager.get("/api/valuation/").json()
    assert (v["total"], v["retail"], v["missing_cost"]) == ("30.00", "75.00", 1)
    assert manager.get("/api/valuation/?warehouse=W2").json()["total"] == "10.00"


def test_item_summary(manager, world):
    services.adjust_stock("A", "W1", 8, "received", user="bob")
    services.transfer_stock("A", "W1", "W2", 3, user="bob")
    services.adjust_stock("B", "W1", 1, "received")
    s = manager.get("/api/items/A/summary/").json()
    assert s["total_quantity"] == 8 and s["stock_value"] == "16.00" and s["below_reorder"] is True
    assert {l["warehouse"]: l["quantity"] for l in s["stock"]} == {"W1": 5, "W2": 3}
    assert [m["quantity"] for m in s["movements"]] == [3, -3, 8]
    assert manager.get("/api/items/NOPE/summary/").status_code == 404
    assert "stock_value" not in client_as("Viewer", "v").get("/api/items/A/summary/").json()


def test_seed_demo_is_idempotent(db):
    call_command("seed_demo")
    call_command("seed_demo")
    assert (Item.objects.count(), Supplier.objects.count(), Warehouse.objects.count()) == (3, 2, 2)
    assert sum(s.quantity for s in StockLevel.objects.all()) == 345
    assert User.objects.get(username="viewer").check_password("demo")
    assert list(User.objects.get(username="manager").groups.values_list("name", flat=True)) == ["Manager"]


# --- purchase orders --------------------------------------------------------

def po_body(**extra):
    body = {"supplier": "S1", "warehouse": "W1", "notes": "",
            "lines": [{"item": "A", "quantity_ordered": 10, "unit_cost": "3.00"}, {"item": "B", "quantity_ordered": 4}]}
    return {**body, **extra}


def test_purchase_order_full_lifecycle(manager, world):
    r = manager.post("/api/purchase-orders/", po_body(), format="json")
    assert r.status_code == 201
    po = r.json()
    assert po["status"] == "draft" and po["created_by"] == "mgr" and po["total"] == "30.00" and len(po["lines"]) == 2
    n = po["number"]
    assert n == f"PO-{PurchaseOrder.objects.get().pk:05d}"

    r = manager.put(f"/api/purchase-orders/{n}/", po_body(notes="edited", lines=[{"item": "A", "quantity_ordered": 10, "unit_cost": "3.00"}]), format="json")
    assert r.status_code == 200 and r.json()["notes"] == "edited" and len(r.json()["lines"]) == 1
    r = manager.put(f"/api/purchase-orders/{n}/", po_body(), format="json")
    assert len(r.json()["lines"]) == 2

    assert manager.post(f"/api/purchase-orders/{n}/place/").json()["status"] == "ordered"
    assert manager.put(f"/api/purchase-orders/{n}/", po_body(), format="json").status_code == 400  # locked once placed
    assert manager.post(f"/api/purchase-orders/{n}/place/").status_code == 400

    r = manager.post(f"/api/purchase-orders/{n}/receive/", {"lines": [{"item": "A", "quantity": 6}, {"item": "B", "quantity": 0}]}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "partial"
    assert StockLevel.objects.get(item__code="A", warehouse__code="W1").quantity == 6
    assert Item.objects.get(code="A").cost_price == Decimal("3.00")  # latest cost adopted
    assert services.list_movements(sku="A")[0]["reason"] == f"received {n}"

    r = manager.post(f"/api/purchase-orders/{n}/receive/", {"lines": [{"item": "A", "quantity": 4}, {"item": "B", "quantity": 4}]}, format="json")
    assert r.json()["status"] == "received" and StockLevel.objects.get(item__code="A").quantity == 10
    assert manager.post(f"/api/purchase-orders/{n}/cancel/").status_code == 400  # can't cancel after receiving
    assert manager.get(f"/api/purchase-orders/{n}/").json()["status"] == "received"


def test_receive_validation(manager, world):
    n = manager.post("/api/purchase-orders/", po_body(), format="json").json()["number"]
    url = f"/api/purchase-orders/{n}/receive/"
    assert manager.post(url, {"lines": [{"item": "A", "quantity": 1}]}, format="json").status_code == 400  # still a draft
    manager.post(f"/api/purchase-orders/{n}/place/")
    assert manager.post(url, {"lines": [{"item": "A", "quantity": 11}]}, format="json").status_code == 400  # over-receipt
    assert manager.post(url, {"lines": [{"item": "A", "quantity": 0}]}, format="json").status_code == 400  # nothing arriving
    assert manager.post(url, {"lines": [{"item": "Z", "quantity": 1}]}, format="json").status_code == 400  # not on order
    assert manager.post(url, {"lines": [{"item": "A", "quantity": 1}, {"item": "A", "quantity": 1}]}, format="json").status_code == 400
    assert manager.post(url, {}, format="json").status_code == 400
    assert not StockLevel.objects.exists()


def test_order_validation(manager, world):
    url = "/api/purchase-orders/"
    assert manager.post(url, po_body(lines=[]), format="json").status_code == 400
    dup = [{"item": "A", "quantity_ordered": 1}, {"item": "A", "quantity_ordered": 2}]
    assert manager.post(url, po_body(lines=dup), format="json").status_code == 400
    assert manager.post(url, po_body(lines=[{"item": "A", "quantity_ordered": 0}]), format="json").status_code == 400
    assert manager.post(url, po_body(lines=[{"item": "NOPE", "quantity_ordered": 1}]), format="json").status_code == 400
    assert manager.post(url, po_body(supplier="NOPE"), format="json").status_code == 400
    assert manager.post(url, po_body(warehouse="NOPE"), format="json").status_code == 400
    assert not PurchaseOrder.objects.exists()


def test_cancel_delete_list_and_filter(manager, world):
    n = manager.post("/api/purchase-orders/", po_body(), format="json").json()["number"]
    assert len(manager.get("/api/purchase-orders/").json()) == 1
    assert manager.get("/api/purchase-orders/?status=ordered").json() == []
    assert manager.get(f"/api/purchase-orders/{n}/").status_code == 200
    assert manager.get("/api/purchase-orders/PO-99999/").status_code == 404
    assert manager.post("/api/purchase-orders/PO-99999/place/").status_code == 404
    assert manager.post(f"/api/purchase-orders/{n}/cancel/").json()["status"] == "cancelled"
    assert manager.delete(f"/api/purchase-orders/{n}/").status_code == 400  # not a draft any more
    n2 = manager.post("/api/purchase-orders/", po_body(), format="json").json()["number"]
    assert manager.delete(f"/api/purchase-orders/{n2}/").status_code == 204


def test_purchase_order_permissions(manager, world):
    n = manager.post("/api/purchase-orders/", po_body(), format="json").json()["number"]
    manager.post(f"/api/purchase-orders/{n}/place/")
    viewer, operator = client_as("Viewer", "v"), client_as("Operator", "o")
    assert viewer.get("/api/purchase-orders/").status_code == 200
    assert viewer.post("/api/purchase-orders/", po_body(), format="json").status_code == 403
    assert viewer.post(f"/api/purchase-orders/{n}/receive/", {"lines": [{"item": "A", "quantity": 1}]}, format="json").status_code == 403
    assert operator.post("/api/purchase-orders/", po_body(), format="json").status_code == 201
    assert operator.post(f"/api/purchase-orders/{n}/receive/", {"lines": [{"item": "A", "quantity": 1}]}, format="json").status_code == 200
    assert operator.delete(f"/api/purchase-orders/{n}/").status_code == 403


def test_cannot_place_empty_order(world):
    po = PurchaseOrder.objects.create(supplier=Supplier.objects.get(), warehouse=Warehouse.objects.get(code="W1"))
    with pytest.raises(StoreError):
        po_services.place_order(po)

# A count is started, the shelf is counted at base+60 min, and posted now. One stock movement happens mid-count.
#  A: +20 delivery at base+30  (before the shelf is counted) -> shelf holds 100, counted 100, final 100
#  B: +20 delivery at base+120 (after the shelf is counted)  -> shelf held 80,  counted 80,  final 100
#  C: -10 shipment at base+120 (after the shelf is counted)  -> shelf held 80,  counted 80,  final 70
@pytest.mark.parametrize("event, event_minute, counted, expected", [
    (+20, 30, 100, 100),   # A
    (+20, 120, 80, 100),   # B
    (-10, 120, 80, 70),    # C
])
def test_count_with_stock_moving(manager, world, event, event_minute, counted, expected):
    base = timezone.now() - timedelta(hours=3)

    def pin(minute):  # stamp the newest movement at base + minute
        newest = StockMovement.objects.order_by("-id").first()
        StockMovement.objects.filter(pk=newest.pk).update(created=base + timedelta(minutes=minute))

    services.adjust_stock("A", "W1", 80, "opening", user="t")
    pin(-60)

    r = manager.post("/api/stock/counts/", {"warehouse": "W1"}, format="json")
    assert r.status_code == 201, r.content          # fails today: the endpoint doesn't exist (404)
    count_id = r.json()["id"]
    from reporting.models import StockCount          # model doesn't exist until Phase 3
    StockCount.objects.filter(pk=count_id).update(started=base)

    services.adjust_stock("A", "W1", event, "mid-count", user="t")   # same function purchase receiving uses
    pin(event_minute)

    line = {"sku": "A", "quantity": counted, "counted_at": (base + timedelta(minutes=60)).isoformat()}
    r = manager.post(f"/api/stock/counts/{count_id}/post/", {"lines": [line]}, format="json")
    assert r.status_code == 200, r.content

    assert StockLevel.objects.get(item__code="A", warehouse__code="W1").quantity == expected
    assert StockMovement.objects.filter(reason="mid-count").count() == 1       # the movement appears exactly once
    assert not StockMovement.objects.filter(reason__startswith="stocktake").exists()  # nothing to correct


def test_count_that_would_go_negative_is_rejected(manager, world):
    base = timezone.now() - timedelta(hours=3)

    def pin(minute):
        newest = StockMovement.objects.order_by("-id").first()
        StockMovement.objects.filter(pk=newest.pk).update(created=base + timedelta(minutes=minute))

    from reporting.models import StockCount, StockCountLine

    services.adjust_stock("A", "W1", 80, "opening", user="t")
    pin(-60)
    count_id = manager.post("/api/stock/counts/", {"warehouse": "W1"}, format="json").json()["id"]
    StockCount.objects.filter(pk=count_id).update(started=base)
    services.adjust_stock("A", "W1", -70, "shipped", user="t")   # 70 leave after the shelf was counted
    pin(120)

    line = {"sku": "A", "quantity": 0, "counted_at": (base + timedelta(minutes=60)).isoformat()}
    r = manager.post(f"/api/stock/counts/{count_id}/post/", {"lines": [line]}, format="json")
    assert r.status_code == 400 and "Insufficient stock" in r.json()["detail"]
    assert StockLevel.objects.get(item__code="A", warehouse__code="W1").quantity == 10   # nothing changed
    assert not StockCountLine.objects.exists()                                         # rolled back
