from django.core.validators import MinValueValidator
from django.db import models


class Item(models.Model):
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=20, default="each")
    barcode = models.CharField(max_length=64, unique=True, null=True, blank=True)
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    sale_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    reorder_level = models.PositiveIntegerField(null=True, blank=True)
    supplier = models.ForeignKey(
        "suppliers.Supplier", to_field="code", db_column="supplier_code",
        null=True, blank=True, on_delete=models.SET_NULL, related_name="items",
    )

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.name} ({self.code})"
