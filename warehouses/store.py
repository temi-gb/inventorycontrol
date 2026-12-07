from control.store import ModelStore
from warehouses.models import Warehouse

api = ModelStore(Warehouse, ["code", "name", "address", "active"])
