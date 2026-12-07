# Inventory Control API

A backend-only Django REST service for warehouse/inventory operations: items, suppliers, warehouses, stock levels,
an audit trail of stock movements, and purchase orders. Everything is JSON over HTTP under `/api/`, so you can drive it
entirely from Postman.

## Quick start

```
make requirements                 # venv + dependencies
cp env/example.env .env           # optional: leave DB_USER empty to use a local SQLite file
venv/bin/python manage.py migrate
venv/bin/python manage.py seed_demo   # sample data + demo users viewer/operator/manager (password: demo)
make run                          # http://127.0.0.1:8000
```

With `DB_USER` set in `.env` it uses MySQL (`DB_HOST`, `DB_NAME`, `DB_PASS`, `DB_PORT`); otherwise SQLite (`db.sqlite3`).
Tests: `make test`.

## Postman

1. Import [postman/inventorycontrol.postman_collection.json](postman/inventorycontrol.postman_collection.json).
2. Run **Auth → Login**. It stores the token in the `token` collection variable, and every other request sends it as
   `Authorization: Token <token>`. Change the `username` variable to `viewer`, `operator` or `manager` to try each role.
3. Run anything else. Request bodies are pre-filled for the seed data. **Create draft order** saves `po_number`, so the
   later order requests (place, receive, cancel) work in order.

Plain HTTP Basic auth also works, in case you prefer Postman's Authorization tab.

## Endpoints

All paths are under `/api/`. Errors are `{"detail": "..."}` (400 for business rules such as duplicate codes or insufficient
stock, 401 not logged in, 403 role lacks permission, 404 unknown code) or `{"field": ["..."]}` for malformed input.
Money values are strings (`"2.50"`).

| Method & path | Purpose | Needs |
|---|---|---|
| `POST auth/token/` | `{username, password}` → `{token}` (throttled, `LOGIN_THROTTLE`, default 10/min) | - |
| `GET me/` | Your username, roles and permissions | login |
| `GET dashboard/` | Counts, units, low-stock summary, open orders, recent movements (`stock_value` for Managers) | view item |
| `GET POST items/` · `GET PUT PATCH DELETE items/<code>/` | Item catalogue; `?q=` searches all fields | view/add/change/delete item |
| `GET items/lookup/?code=` | Barcode scan: match by barcode or code | view item |
| `GET items/<code>/summary/` | Stock by warehouse, movement history, open PO lines | view item |
| `suppliers/`, `warehouses/` (+ `<code>/`) | Same CRUD shape as items | model permissions |
| `GET stock/?warehouse=` | Non-zero stock levels | view stock level |
| `GET stock/export/?warehouse=` | The same as an XLSX file | view stock level |
| `POST stock/adjust/` | `{sku, warehouse, quantity (signed), reason}` | adjust stock |
| `POST stock/transfer/` | `{sku, from_warehouse, to_warehouse, quantity}` | transfer stock |
| `GET stock/low/` | Items below reorder level, biggest shortfall first | view stock level |
| `GET movements/?sku=&warehouse=&limit=` | Audit trail, newest first | view stock movement |
| `GET valuation/?warehouse=` | Stock value at cost, retail value, items missing a cost | view valuation |
| `GET POST purchase-orders/` | List (`?status=`) / create a draft | view / add PO |
| `GET PUT DELETE purchase-orders/<PO-00001>/` | Read / replace / delete a draft | view / change / delete PO |
| `POST purchase-orders/<number>/place/` · `cancel/` | Draft → ordered; cancel draft or ordered | change PO |
| `POST purchase-orders/<number>/receive/` | `{"lines": [{"item": "WID-001", "quantity": 6}]}`; books stock in | receive PO |
| `GET /healthz/` | Liveness check (outside `/api/`) | - |

Purchase order body: `{"supplier": "ACME", "warehouse": "LON", "expected_date": "2026-12-31", "notes": "", "lines":
[{"item": "WID-001", "quantity_ordered": 100, "unit_cost": "2.60"}]}`. Items, suppliers and warehouses are always
referenced by code.

## Roles

A user with no role gets 403 everywhere. Roles are Django groups, created automatically by `migrate` (or
`manage.py setup_roles`).

| Role | Can do |
|---|---|
| Viewer | Read everything except valuation |
| Operator | Viewer + adjust/transfer stock, raise and receive purchase orders |
| Manager | Operator + create/edit/delete items, suppliers, warehouses, purchase orders; valuation and stock value |

Create users with `manage.py createsuperuser`, then `manage.py assign_role <username> <Viewer|Operator|Manager>`.
Superusers can do everything.

## Costs

Items carry a cost price and a sale price. Receiving a purchase order adopts the line's unit cost as the item's new
cost price (latest-cost valuation). The valuation report multiplies on-hand quantity by cost price and counts items that
have stock but no cost in `missing_cost`.
