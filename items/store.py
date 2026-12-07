from control.store import ModelStore
from items.models import Item

api = ModelStore(Item, ["code", "name", "barcode", "description", "unit", "cost_price", "sale_price", "reorder_level", "supplier"])
