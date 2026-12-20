"""Delivery adapters. The app hands off a shopping list; a human (or later, a provider API) places the order.

Configure with env vars:
  DELIVERY_WHATSAPP  number in international format without '+', e.g. 2547XXXXXXXX (a shopper or store's WhatsApp)
  DELIVERY_URL       store or delivery-app link opened from the order card (e.g. the store's page on Uber Eats)
Uber One benefits apply when the HOUSEHOLD OWNER places the order in their own Uber Eats account; the app cannot place it for them.
"""
import os
import urllib.parse


def shopping_text(payload: dict) -> str:
    rows = []
    if payload.get("shop"):
        rows.append("Shop: " + payload["shop"])
    for item in payload.get("lines", []):
        brand = " · " + item["brand"] if item.get("brand") else ""
        rows.append(f"- {item['name']}: {item['qty']:g} {item['unit']}{brand}")
    if payload.get("stops"):
        rows.append("Stops: " + payload["stops"])
    if payload.get("shop") or payload.get("stops"):
        rows.append("Confirm substitutions and prices before buying.")
    return "\n".join(rows)


class LinkDelivery:
    def dispatch(self, payload: dict, shared=True) -> dict:
        text = shopping_text(payload)
        num = os.getenv("DELIVERY_WHATSAPP", "").strip().lstrip("+") if shared else ""
        q = urllib.parse.quote("Shopping list:\n" + text)
        links = {"whatsapp": f"https://wa.me/{num}?text={q}" if num.isdigit() else f"https://wa.me/?text={q}"}
        if shared and os.getenv("DELIVERY_URL"):
            links["store"] = os.getenv("DELIVERY_URL")
        return {"channel": "link", "text": text, "links": links}


ADAPTER = LinkDelivery()
