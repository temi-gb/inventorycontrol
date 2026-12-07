"""Role definitions. Each role is a Django auth Group; users get a role via `assign_role` or the admin site."""
from django.apps import apps
from django.contrib.auth.management import create_permissions
from django.contrib.auth.models import Group, Permission

CATALOGUE = ["item", "supplier", "warehouse"]
VIEW_ALL = (
    [f"{app}.view_{m}" for app, m in
     [("items", "item"), ("suppliers", "supplier"), ("warehouses", "warehouse"),
      ("reporting", "stocklevel"), ("reporting", "stockmovement"), ("purchasing", "purchaseorder")]]
)
STOCK_OPS = ["reporting.adjust_stock", "reporting.transfer_stock"]
PO_WORK = ["purchasing.add_purchaseorder", "purchasing.change_purchaseorder", "purchasing.receive_purchaseorder"]

ROLES = {
    # read-only access to everything except costs/valuation
    "Viewer": VIEW_ALL,
    # day-to-day warehouse work: stock operations, raising and receiving purchase orders
    "Operator": VIEW_ALL + STOCK_OPS + PO_WORK,
    # everything, including deleting records, editing the catalogue and seeing valuation
    "Manager": VIEW_ALL + STOCK_OPS + PO_WORK + ["reporting.view_valuation", "purchasing.delete_purchaseorder"]
    + [f"{app}.{action}_{model}" for app, model in
       [("items", "item"), ("suppliers", "supplier"), ("warehouses", "warehouse")] for action in ("add", "change", "delete")],
}


def sync_roles(**kwargs):
    """Create/refresh the role groups. Safe to run repeatedly."""
    for config in apps.get_app_configs():
        if config.models_module:
            create_permissions(config, verbosity=0, interactive=False)
    for name, codes in ROLES.items():
        group, _ = Group.objects.get_or_create(name=name)
        perms = []
        for code in codes:
            app_label, codename = code.split(".")
            perm = Permission.objects.filter(content_type__app_label=app_label, codename=codename).first()
            if perm:
                perms.append(perm)
        group.permissions.set(perms)
