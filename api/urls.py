from django.urls import path

from api import purchasing, serializers, views
from items.store import api as items_api
from suppliers.store import api as suppliers_api
from warehouses.store import api as warehouses_api

urlpatterns = [
    path("auth/token/", views.LoginView.as_view(), name="api_login"),
    path("me/", views.MeView.as_view(), name="api_me"),
    path("dashboard/", views.DashboardView.as_view(), name="api_dashboard"),
    # items: the fixed sub-paths must come before the generic <code> routes
    path("items/lookup/", views.ItemLookupView.as_view(), name="api_item_lookup"),
    path("items/<str:code>/summary/", views.ItemSummaryView.as_view(), name="api_item_summary"),
    path("stock/", views.StockLevelsView.as_view(), name="api_stock"),
    path("stock/export/", views.StockExportView.as_view(), name="api_stock_export"),
    path("stock/adjust/", views.AdjustStockView.as_view(), name="api_stock_adjust"),
    path("stock/transfer/", views.TransferStockView.as_view(), name="api_stock_transfer"),
    path("stock/low/", views.LowStockView.as_view(), name="api_stock_low"),
    path("movements/", views.MovementsView.as_view(), name="api_movements"),
    path("valuation/", views.ValuationView.as_view(), name="api_valuation"),
    path("purchase-orders/", purchasing.OrderList.as_view(), name="api_orders"),
    path("purchase-orders/<str:number>/", purchasing.OrderDetail.as_view(), name="api_order"),
    path("purchase-orders/<str:number>/place/", purchasing.Place.as_view(), name="api_order_place"),
    path("purchase-orders/<str:number>/cancel/", purchasing.Cancel.as_view(), name="api_order_cancel"),
    path("purchase-orders/<str:number>/receive/", purchasing.Receive.as_view(), name="api_order_receive"),
]

ENTITIES = (
    ("items", items_api, serializers.ItemSerializer),
    ("suppliers", suppliers_api, serializers.SupplierSerializer),
    ("warehouses", warehouses_api, serializers.WarehouseSerializer),
)

for prefix, entity, serializer in ENTITIES:
    list_view, detail_view = views.entity_views(entity, serializer)
    urlpatterns += [
        path(f"{prefix}/", list_view.as_view(), name=f"api_{prefix}"),
        path(f"{prefix}/<str:code>/", detail_view.as_view(), name=f"api_{prefix}_detail"),
    ]
