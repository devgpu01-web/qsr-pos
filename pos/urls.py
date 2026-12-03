from django.contrib.auth.views import LogoutView
from django.urls import path

from . import license_views, views

urlpatterns = [
    path("", views.home, name="home"),
    path("setup/", views.setup, name="setup"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),  # POST-only in Django 5
    path("sw.js", views.service_worker, name="sw"),
    path("manifest.webmanifest", views.manifest, name="manifest"),
    path("offline/", views.offline, name="offline"),
    path("activate/", license_views.activate, name="activate"),
    path("system/", license_views.system, name="system"),
    path("system/backup/", license_views.backup_download, name="backup_download"),
    # counter
    path("pos/", views.pos, name="pos"),
    path("pos/api/catalog/", views.api_catalog, name="api_catalog"),
    path("pos/api/order/", views.api_order, name="api_order"),
    path("pos/api/stock/<int:pk>/", views.api_stock, name="api_stock"),
    # kitchen + customer TV
    path("kds/", views.kds, name="kds"),
    path("kds/board/", views.kds_board, name="kds_board"),
    path("kds/<int:pk>/advance/", views.kds_advance, name="kds_advance"),
    path("tv-tokens/", views.tv, name="tv"),
    path("tv-tokens/board/", views.tv_board, name="tv_board"),
    # staff
    path("orders/", views.orders, name="orders"),
    path("orders/list/", views.orders_list, name="orders_list"),
    path("orders/<int:pk>/action/", views.order_action, name="order_action"),
    path("orders/<int:pk>/receipt/", views.order_receipt, name="order_receipt"),
    path("menu/", views.menu, name="menu"),
    path("menu/manage/", views.menu_manage, name="menu_manage"),
    path("menu/api/item/", views.api_menu_item, name="api_menu_item"),
    path("menu/api/modifier/", views.api_menu_modifier, name="api_menu_modifier"),
    path("menu/api/category/", views.api_menu_category, name="api_menu_category"),
    path("owner/", views.owner, name="owner"),
    # raw-material inventory
    path("inventory/", views.inventory, name="inventory"),
    path("inventory/history/", views.inventory_history, name="inventory_history"),
    path("inventory/recipes/", views.recipes, name="recipes"),
    path("inventory/api/move/<int:pk>/", views.api_stock_move, name="api_stock_move"),
    path("inventory/api/material/", views.api_material, name="api_material"),
    path("inventory/api/recipe/", views.api_recipe, name="api_recipe"),
    # public QR ordering
    path("order/", views.qr_menu, name="qr_menu"),
    path("order/stock/", views.qr_stock, name="qr_stock"),
    path("order/place/", views.qr_place, name="qr_place"),
    path("order/track/<uuid:public_id>/", views.qr_track, name="qr_track"),
    path("order/track/<uuid:public_id>/status/", views.qr_track_status, name="qr_track_status"),
]
