"""Dict-in / dict-out CRUD over a Django model, keyed by its unique `code`.

Views, forms and the REST API talk to this instead of the ORM, and business-rule failures surface as StoreError.
"""
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from control.exceptions import StoreError


class ModelStore:
    def __init__(self, model, fields):
        self.model, self.fields = model, fields
        self.label = model._meta.verbose_name

    def _attr(self, name):
        return self.model._meta.get_field(name).attname  # FKs read as their code via to_field

    def _dict(self, obj):
        return {name: getattr(obj, self._attr(name)) for name in self.fields}

    def _prepare(self, data):
        values = {}
        for name, value in data.items():
            if name not in self.fields:
                continue
            field = self.model._meta.get_field(name)
            if value == "" and field.null:
                value = None
            if field.is_relation and value is not None:
                if not field.related_model.objects.filter(code=value).exists():
                    raise StoreError(f"Unknown {field.related_model._meta.verbose_name} {value}.")
            values[field.attname] = value
        return values

    def _find(self, code):
        try:
            return self.model.objects.get(code=code)
        except self.model.DoesNotExist:
            raise StoreError(f"No {self.label} with code {code}.")

    def _save(self, write):
        try:
            with transaction.atomic():
                return write()
        except IntegrityError:
            raise StoreError(f"That code or barcode is already used by another {self.label}.")

    def list(self, **filters):
        return [self._dict(o) for o in self.model.objects.filter(**filters)]

    def get(self, code):
        obj = self.model.objects.filter(code=code).first()
        return self._dict(obj) if obj else None

    def create(self, **data):
        code = data.get("code")
        if self.model.objects.filter(code=code).exists():
            raise StoreError(f"A {self.label} with code {code} already exists.")
        values = self._prepare(data)
        return self._dict(self._save(lambda: self.model.objects.create(**values)))

    def update(self, code, **data):
        data.pop("code", None)
        obj = self._find(code)
        for attname, value in self._prepare(data).items():
            setattr(obj, attname, value)
        self._save(obj.save)
        return self._dict(obj)

    def delete(self, code):
        obj = self._find(code)
        try:
            with transaction.atomic():
                obj.delete()
        except ProtectedError:
            raise StoreError(f"Cannot delete {self.label} {code}: it has stock or movement history.")
