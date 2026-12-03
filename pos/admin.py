from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (AuditLog, Category, Customer, Material, MenuItem, Modifier, ModifierRecipeLine, Order, OrderItem,
                     Payment, RecipeLine, ShopSettings, StockMovement, User)


class UserAdminForm(forms.ModelForm):
    new_owner_pin = forms.RegexField(r"^\d{4}$", required=False, label="Set owner PIN",
                                     help_text="4 digits. Only meaningful for Owner accounts; stored hashed.",
                                     widget=forms.PasswordInput(render_value=False))

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data.get("new_owner_pin"):
            user.set_owner_pin(self.cleaned_data["new_owner_pin"])
        if commit:
            user.save()
            self.save_m2m()
        return user


@admin.register(User)
class POSUserAdmin(UserAdmin):
    form = UserAdminForm
    list_display = ("username", "role", "is_active", "last_login")
    fieldsets = UserAdmin.fieldsets + (("POS", {"fields": ("role", "new_owner_pin")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("POS", {"fields": ("role",)}),)


@admin.register(ShopSettings)
class ShopSettingsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not ShopSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "sort_order", "is_active")
    list_editable = ("sort_order", "is_active")


@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "is_veg", "in_stock", "is_active")
    list_editable = ("price", "in_stock", "is_active")
    list_filter = ("category", "is_veg", "in_stock")
    search_fields = ("name",)


@admin.register(Modifier)
class ModifierAdmin(admin.ModelAdmin):
    list_display = ("name", "price", "is_active")
    filter_horizontal = ("items",)


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("phone", "name", "opted_in", "orders_count", "last_order_at")
    list_filter = ("opted_in",)
    search_fields = ("phone", "name")


class ReadOnlyAdmin(admin.ModelAdmin):
    """Orders and the audit trail can't be edited or deleted from the admin."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0


@admin.register(Order)
class OrderAdmin(ReadOnlyAdmin):
    list_display = ("token_number", "business_date", "status", "payment_status", "total", "source", "created_at")
    list_filter = ("business_date", "status", "payment_status", "source")
    inlines = [OrderItemInline, PaymentInline]


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin):
    list_display = ("timestamp", "username", "action", "token_number", "old_value", "new_value", "reason")
    list_filter = ("action", "username")


class RecipeInline(admin.TabularInline):
    model = RecipeLine
    extra = 1


MenuItemAdmin.inlines = [RecipeInline]


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = ("name", "unit", "stock", "low_level", "is_active")
    readonly_fields = ("stock",)   # change stock via the Stock screen so it's always logged


@admin.register(StockMovement)
class StockMovementAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "material", "kind", "qty", "balance_after", "username", "note")
    list_filter = ("kind", "material")
