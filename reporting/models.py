from django.db import models


class StockLevel(models.Model):
    item = models.ForeignKey("items.Item", on_delete=models.PROTECT, related_name="stock_levels")
    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="stock_levels")
    quantity = models.IntegerField(default=0)

    class Meta:
        ordering = ["item__code", "warehouse__code"]
        permissions = [
            ("adjust_stock", "Can adjust stock"),
            ("transfer_stock", "Can transfer stock between warehouses"),
            ("view_valuation", "Can view stock valuation and costs"),
        ]
        constraints = [models.UniqueConstraint(fields=["item", "warehouse"], name="uniq_stock_item_warehouse")]


class StockMovement(models.Model):
    """Append-only audit trail of every change to a stock level."""

    item = models.ForeignKey("items.Item", on_delete=models.PROTECT, related_name="movements")
    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="movements")
    quantity = models.IntegerField(help_text="Signed change")
    reason = models.CharField(max_length=100, blank=True)
    user = models.CharField(max_length=150, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]
