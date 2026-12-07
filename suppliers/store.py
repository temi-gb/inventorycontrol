from control.store import ModelStore
from suppliers.models import Supplier

api = ModelStore(Supplier, ["code", "name", "contact_name", "email", "phone"])
