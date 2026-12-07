from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

from control.roles import ROLES, sync_roles

from items.models import Item
from reporting import services
from suppliers.models import Supplier
from warehouses.models import Warehouse


class Command(BaseCommand):
    help = (
        "Load sample suppliers, warehouses, items and opening stock (skipped if items already exist), plus one "
        "demo user per role (username viewer/operator/manager, password 'demo'). For local testing only."
    )

    def handle(self, *args, **options):
        self._demo_users()
        if Item.objects.exists():
            self.stdout.write("Items already exist; nothing seeded.")
            return
        acme = Supplier.objects.create(code="ACME", name="Acme Ltd", contact_name="Jo Smith", email="jo@acme.test", phone="020 7946 0001")
        globex = Supplier.objects.create(code="GLOBEX", name="Globex", contact_name="Sam Lee", email="sam@globex.test")
        Warehouse.objects.create(code="LON", name="London", address="1 High St, London")
        Warehouse.objects.create(code="MAN", name="Manchester", address="2 Low Rd, Manchester")
        Item.objects.create(code="WID-001", name="Widget", description="Standard widget", unit="each", reorder_level=50, supplier=acme, barcode="5012345678900", cost_price="2.50", sale_price="4.99")
        Item.objects.create(code="GAD-002", name="Gadget", unit="box", reorder_level=20, supplier=globex, barcode="5012345678917", cost_price="12.00", sale_price="19.99")
        Item.objects.create(code="BOL-003", name="Bolt M8", unit="pack", reorder_level=100, supplier=acme, barcode="5012345678924", cost_price="0.80", sale_price="1.50")
        for sku, wh, qty in [("WID-001", "LON", 80), ("WID-001", "MAN", 10), ("GAD-002", "LON", 5), ("BOL-003", "MAN", 250)]:
            services.adjust_stock(sku, wh, qty, "received", user="seed")
        self.stdout.write(self.style.SUCCESS("Seeded 2 suppliers, 2 warehouses, 3 items and opening stock."))

    def _demo_users(self):
        sync_roles()
        User = get_user_model()
        for role in ROLES:
            user, created = User.objects.get_or_create(username=role.lower())
            if created:
                user.set_password("demo")
                user.save()
                user.groups.add(Group.objects.get(name=role))
                self.stdout.write(f"Created demo user {user.username} / demo ({role})")
