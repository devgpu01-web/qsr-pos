"""WhatsApp helpers.

Today: free, 1-tap `https://wa.me/91XXXXXXXXXX?text=...` links (staff taps, WhatsApp opens
with the message pre-filled). Tomorrow: swap `WaMeLinkProvider` for a Cloud API provider
by pointing settings.WHATSAPP_PROVIDER at your class — views and templates only call the
module-level functions below, so nothing else changes.
"""
from urllib.parse import quote

from django.conf import settings
from django.utils.module_loading import import_string

from .models import ShopSettings


class WaMeLinkProvider:
    """Returns a click-to-chat URL. Nothing is sent automatically."""

    def build(self, phone, text):
        return f"https://wa.me/91{phone}?text={quote(text)}"


class CloudAPIProvider:
    """Placeholder for the WhatsApp Business Cloud API.

    Implement `build()` to POST a template message to Graph API and return '' (no link
    needed once messages are sent server-side), then set
    WHATSAPP_PROVIDER = "pos.whatsapp_service.CloudAPIProvider".
    """

    def build(self, phone, text):
        raise NotImplementedError("Wire up the WhatsApp Cloud API here.")


def _provider():
    return import_string(settings.WHATSAPP_PROVIDER)()


def order_confirmation_message(order):
    shop = ShopSettings.load()
    return (f"Hi! Your order #{order.token_number} at {shop.name} is confirmed. "
            f"Total ₹{order.total:.0f}. We'll message you the moment it's ready.")


def ready_message(order):
    shop = ShopSettings.load()
    return f"Your Order #{order.token_number} is Ready! 🎉 Please collect it from the counter at {shop.name}."


def order_confirmation_link(order):
    return _provider().build(order.customer_phone, order_confirmation_message(order)) if order.customer_phone else ""


def ready_link(order):
    return _provider().build(order.customer_phone, ready_message(order)) if order.customer_phone else ""


def broadcast_link(phone, text):
    return _provider().build(phone, text)


def shop_chat_link(order):
    """Customer-side link: opens a chat to the shop about this order."""
    shop = ShopSettings.load()
    if not shop.whatsapp_number:
        return ""
    return _provider().build(shop.whatsapp_number, f"Hi {shop.name}, I placed order #{order.token_number}.")
