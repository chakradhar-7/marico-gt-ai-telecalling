"""Order state machine with hard guardrails.

The LLM proposes changes; this module decides whether they are allowed. Every
rule that protects the business (stock, units, pricing, explicit confirmation)
is enforced here in code rather than trusted to the prompt:

* SKU must exist; quantity is a positive whole number of *selling units*.
* "Boxes / cartons / peti" are rejected: the master data has no case size, so
  the agent must get the count in pieces from the retailer (CS07).
* Quantity can never exceed live distributor stock (snapshot minus units
  already reserved by confirmed orders) (CS03, CS13).
* Quantities far above the retailer's own history must be re-confirmed
  before they are accepted (guards against speech-recognition errors, CS18).
* Setting an item replaces its quantity; the cart keeps only the latest
  value (CS04).
* An order can only be placed after the full summary has been read back
  *after the last change*, and the retailer has said yes (CS17).
* Price is always the distributor billing price from Product_Master; the
  agent cannot change it, so no discount can be applied (CS08).
* Orders far above the retailer's typical value are captured but held for
  sales-rep review instead of being auto-submitted.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Settings
from .data_store import DataStore, Retailer
from .inventory import InventoryService
from .oms import DistributorOMS
from .ops_store import OpsStore, now_iso
from .recommender import Recommender

UNIT_BASES = ("selling_units", "converted_from_dozen", "converted_from_litres", "boxes_or_cases")
LINE_SOURCES = ("retailer_request", "agent_replenishment_suggestion", "agent_cross_sell", "alternative_for_unavailable")


@dataclass
class OrderDraft:
    retailer: Retailer
    call_id: str
    store: DataStore
    inventory: InventoryService
    recommender: Recommender
    ops: OpsStore
    oms: DistributorOMS
    settings: Settings
    lines: dict[str, dict[str, Any]] = field(default_factory=dict)
    version: int = 0
    summary_version: int = -1
    placed_order: dict[str, Any] | None = None
    audit: list[dict[str, Any]] = field(default_factory=list)

    # --------------------------------------------------------------- views
    def cart(self) -> dict[str, Any]:
        lines = list(self.lines.values())
        return {
            "lines": [
                {"sku_id": l["sku_id"], "product": l["product"], "quantity_units": l["quantity_units"],
                 "selling_unit": l["selling_unit"], "unit_price_inr": l["unit_price_inr"],
                 "line_value_inr": l["line_value_inr"]}
                for l in lines
            ],
            "total_units": sum(l["quantity_units"] for l in lines),
            "order_value_inr": sum(l["line_value_inr"] for l in lines),
            "read_back_done_for_current_cart": self.summary_version == self.version and bool(lines),
            "order_placed": self.placed_order is not None,
        }

    def _log(self, action: str, **details: Any) -> None:
        self.audit.append({"at": now_iso(), "action": action, "cart_version": self.version, **details})

    # ----------------------------------------------------------- mutations
    def set_item(self, sku_id: str, quantity_units: int, unit_basis: str, quantity_as_spoken: str,
                 source: str, large_quantity_reconfirmed: bool) -> dict[str, Any]:
        if self.placed_order is not None:
            return {"ok": False, "error": "ORDER_ALREADY_PLACED",
                    "message": "This call's order is already placed and sent to the distributor. Do not change it "
                               "here; offer to pass the change to the sales representative (escalate_to_human)."}
        product = self.store.products.get(sku_id)
        if product is None:
            return {"ok": False, "error": "UNKNOWN_SKU", "message": f"{sku_id} is not in the catalogue. "
                    "Use search_products and confirm the product with the retailer."}
        if unit_basis not in UNIT_BASES:
            return {"ok": False, "error": "BAD_UNIT_BASIS", "message": f"unit_basis must be one of {UNIT_BASES}"}
        if unit_basis == "boxes_or_cases":
            return {"ok": False, "error": "UNIT_CONVERSION_UNKNOWN",
                    "message": f"The catalogue has no box/case size for {product.display} (sold per "
                               f"{product.selling_unit}). Do not guess. Ask the retailer how many "
                               f"{product.selling_unit}s they want in total, then set the item with "
                               "unit_basis='selling_units'."}
        if source not in LINE_SOURCES:
            source = "retailer_request"
        bad_qty = {"ok": False, "error": "BAD_QUANTITY",
                   "message": "quantity_units must be a whole number of selling units. If the retailer gave a "
                              "fraction or a vague amount, ask for an exact count."}
        if isinstance(quantity_units, bool) or not isinstance(quantity_units, (int, float)):
            return bad_qty
        if isinstance(quantity_units, float) and not quantity_units.is_integer():
            return bad_qty
        qty = int(quantity_units)
        if qty <= 0:
            return self.remove_item(sku_id, reason="quantity set to zero")
        if unit_basis == "converted_from_litres" and product.category != "Edible oil":
            return {"ok": False, "error": "BAD_UNIT_BASIS",
                    "message": f"{product.display} is not sold by the litre; confirm the number of "
                               f"{product.selling_unit}s."}

        sv = self.inventory.stock(self.retailer.distributor_id, sku_id)
        if sv.available_units <= 0:
            alts = self.recommender.alternatives(sku_id, self.retailer.distributor_id, self.inventory.stock)
            return {"ok": False, "error": "OUT_OF_STOCK",
                    "message": f"{product.display} is out of stock at the distributor ({self.retailer.distributor_id}). "
                               "Tell the retailer plainly. You may offer ONE relevant alternative below, without "
                               "pressure, or note it for later.",
                    "alternatives": alts}
        if qty > sv.available_units:
            return {"ok": False, "error": "EXCEEDS_STOCK", "available_units": sv.available_units,
                    "message": f"Only {sv.available_units} {product.selling_unit}s of {product.display} are "
                               f"available. Tell the retailer and ask whether to take {sv.available_units} now "
                               "(the balance can be followed up later) or change the quantity."}

        hist = self.store.history_record(self.retailer.retailer_id, sku_id)
        baseline = max(hist.last_qty, hist.prev_qty, hist.avg_monthly_qty) if hist else 6
        threshold = max(12, int(self.settings.large_qty_multiple * baseline))
        if qty > threshold and not large_quantity_reconfirmed:
            return {"ok": False, "error": "NEEDS_RECONFIRMATION",
                    "message": f"{qty} is unusually high for this retailer (usual order about {baseline}). Repeat the "
                               "number back clearly and ask the retailer to confirm it. If they confirm, call again "
                               "with large_quantity_reconfirmed=true."}

        previous = self.lines.get(sku_id, {}).get("quantity_units")
        self.version += 1
        self.lines[sku_id] = {
            "sku_id": sku_id,
            "product": product.display,
            "brand": product.brand,
            "pack_size": product.pack_size,
            "quantity_units": qty,
            "selling_unit": product.selling_unit,
            "unit_price_inr": product.price_inr,
            "mrp_inr": product.mrp_inr,
            "line_value_inr": qty * product.price_inr,
            "line_source": source,
            "quantity_as_spoken": quantity_as_spoken,
            "unit_basis": unit_basis,
            "stock_available_at_capture": sv.available_units,
        }
        self._log("set_item", sku_id=sku_id, quantity_units=qty, previous_quantity=previous, spoken=quantity_as_spoken)
        result: dict[str, Any] = {
            "ok": True,
            "change": (f"{product.display}: {previous} -> {qty}" if previous is not None
                       else f"added {product.display} x {qty}"),
            "stock_note": (f"Low stock: {sv.available_units} left at distributor" if sv.status == "Low stock" else None),
            "cart": self.cart(),
        }
        if product.selling_unit != "piece":
            result["unit_note"] = f"Sold per {product.selling_unit}."
        return result

    def remove_item(self, sku_id: str, reason: str) -> dict[str, Any]:
        if self.placed_order is not None:
            return {"ok": False, "error": "ORDER_ALREADY_PLACED",
                    "message": "Order already placed; offer to pass the change to the sales representative."}
        if sku_id not in self.lines:
            return {"ok": False, "error": "NOT_IN_CART", "message": f"{sku_id} is not in the cart.",
                    "cart": self.cart()}
        line = self.lines.pop(sku_id)
        self.version += 1
        self._log("remove_item", sku_id=sku_id, reason=reason)
        return {"ok": True, "change": f"removed {line['product']}", "cart": self.cart()}

    def summary(self) -> dict[str, Any]:
        if not self.lines:
            return {"ok": False, "error": "EMPTY_CART", "message": "Nothing in the cart yet.", "cart": self.cart()}
        self.summary_version = self.version
        cart = self.cart()
        pref = self.store.preferences[self.retailer.retailer_id]
        review = cart["order_value_inr"] > self.settings.review_order_value_multiple * pref.typical_order_value_inr
        self._log("summary_read_back", order_value_inr=cart["order_value_inr"])
        return {
            "ok": True,
            "cart": cart,
            "instruction": "Read back EVERY line (product, pack, quantity) and the total value in the retailer's "
                           "language, then ask for an explicit yes before calling place_order. If they change "
                           "anything, update the cart and read back again.",
            "review_note": ("Order value is well above this retailer's typical order; it will be captured and held "
                            "for a quick sales-rep check before dispatch. Mention this briefly.") if review else None,
        }

    # ---------------------------------------------------------------- place
    def place(self, confirmation_utterance: str, identity_verified: bool, language: str) -> dict[str, Any]:
        if self.placed_order is not None:
            return {"ok": True, "already_placed": True, "order_id": self.placed_order["order_id"],
                    "status": self.placed_order["status"]}
        if not identity_verified:
            return {"ok": False, "error": "IDENTITY_NOT_VERIFIED",
                    "message": "Confirm you are speaking to the retailer before taking an order."}
        if not self.lines:
            return {"ok": False, "error": "EMPTY_CART", "message": "Nothing to place."}
        if self.summary_version != self.version:
            return {"ok": False, "error": "READ_BACK_REQUIRED",
                    "message": "The cart changed after the last read-back. Call get_order_summary, read the full "
                               "order back and get a fresh explicit confirmation before placing."}
        if not confirmation_utterance.strip():
            return {"ok": False, "error": "CONFIRMATION_MISSING",
                    "message": "Pass the retailer's exact confirming words."}

        # Re-validate stock at commit time: another call may have taken units.
        problems = []
        for l in self.lines.values():
            sv = self.inventory.stock(self.retailer.distributor_id, l["sku_id"])
            if l["quantity_units"] > sv.available_units:
                problems.append({"sku_id": l["sku_id"], "product": l["product"],
                                 "requested": l["quantity_units"], "available_now": sv.available_units})
        if problems:
            return {"ok": False, "error": "STOCK_CHANGED", "problems": problems,
                    "message": "Stock changed during the call. Tell the retailer, adjust the cart, read back again."}

        pref = self.store.preferences[self.retailer.retailer_id]
        cart = self.cart()
        day = self.store.as_of.strftime("%Y%m%d")
        seq = self.ops.count_orders_for_day(day) + 1
        order_id = f"ORD-{day}-{self.retailer.retailer_id}-{seq:03d}"
        review = cart["order_value_inr"] > self.settings.review_order_value_multiple * pref.typical_order_value_inr
        order = {
            "schema_version": "1.0",
            "order_id": order_id,
            "channel": "AI_TELECALL",
            "call_id": self.call_id,
            "business_date": self.store.as_of.isoformat(),
            "created_at": now_iso(),
            "retailer": {
                "retailer_id": self.retailer.retailer_id, "name": self.retailer.name, "city": self.retailer.city,
                "state": self.retailer.state, "outlet_type": self.retailer.outlet_type,
                "contact_id": self.retailer.contact_id,
            },
            "distributor_id": self.retailer.distributor_id,
            "language": language,
            "lines": [
                {"line_no": i, **{k: l[k] for k in (
                    "sku_id", "product", "brand", "pack_size", "quantity_units", "selling_unit", "unit_price_inr",
                    "mrp_inr", "line_value_inr", "line_source", "quantity_as_spoken", "stock_available_at_capture")}}
                for i, l in enumerate(self.lines.values(), start=1)
            ],
            "total_units": cart["total_units"],
            "order_value_inr": cart["order_value_inr"],
            "pricing_basis": "Distributor_Billing_Price_INR (illustrative); no discount applied",
            "confirmation": {
                "status": "CONFIRMED_BY_RETAILER",
                "confirmed_at": now_iso(),
                "retailer_utterance": confirmation_utterance.strip(),
                "read_back_cart_version": self.summary_version,
            },
            "status": "PENDING_REVIEW" if review else "CONFIRMED",
            "review_reason": (f"Order value Rs {cart['order_value_inr']:,} > "
                              f"{self.settings.review_order_value_multiple:g} x typical "
                              f"Rs {pref.typical_order_value_inr:,}") if review else None,
            "change_log": self.audit,
        }
        if review:
            order["oms_sync"] = {"submitted": False, "reason": "held for sales-rep review"}
        else:
            ack = self.oms.submit(order)
            order["oms_sync"] = {"submitted": True, **ack}
            if ack.get("accepted"):
                order["status"] = "SUBMITTED_TO_DISTRIBUTOR"
        self.ops.save_order(order)
        self._write_order_file(order)
        self.placed_order = order
        self._log("place_order", order_id=order_id, status=order["status"])
        return {
            "ok": True,
            "order_id": order_id,
            "status": order["status"],
            "order_value_inr": order["order_value_inr"],
            "distributor_reference": order["oms_sync"].get("dms_order_ref"),
            "message": "Order placed. Thank the retailer, give the order value, and close warmly."
                       + (" Mention a sales rep will quickly verify this larger order before dispatch." if review else ""),
        }

    def _write_order_file(self, order: dict[str, Any]) -> None:
        out = self.settings.outputs_dir / "orders"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{order['order_id']}.json").write_text(json.dumps(order, indent=2, ensure_ascii=False))
