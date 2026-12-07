import decimal

from rest_framework.renderers import JSONRenderer
from rest_framework.utils.encoders import JSONEncoder


class DecimalAsStringEncoder(JSONEncoder):
    """Money is always a string ("30.00"), never a float, whether it came from a serializer or a raw Decimal."""

    def default(self, obj):
        if isinstance(obj, decimal.Decimal):
            return f"{obj:.2f}"
        return super().default(obj)


class JSONRenderer(JSONRenderer):
    encoder_class = DecimalAsStringEncoder
