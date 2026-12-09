"""Tool definitions exposed to the model.

The tool list is identical for every call and declared in full from the first
request, so the cached prefix and earlier thinking blocks stay valid. All
tools use strict schemas; numeric bounds that strict mode cannot express are
validated in the order engine.
"""
from __future__ import annotations

from typing import Any


def _obj(properties: dict[str, Any], description: str = "") -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
    if description:
        schema["description"] = description
    return schema


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


STR = {"type": "string"}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "confirm_identity",
        "description": (
            "Record whether the person on the line is the retailer on record. Call it as soon as they confirm "
            "(status 'confirmed'): it returns the retailer briefing with replenishment suggestions, live distributor "
            "stock, one cross-sell idea and open issues. Use 'wrong_person' for a wrong number or a different shop "
            "(then reveal nothing and end), and 'not_available' if the person who orders is not available."
        ),
        "input_schema": _obj({
            "status": {"type": "string", "enum": ["confirmed", "wrong_person", "not_available"]},
            "speaker_note": {"type": "string", "description": "Who answered, e.g. 'owner', 'staff member Ravi'."},
        }),
    },
    {
        "name": "search_products",
        "description": (
            "Find catalogue SKUs matching how the retailer described a product (brand, variant, pack size, "
            "colloquial words such as 'chhoti bottle'). Returns candidates with live stock, and whether the "
            "description is ambiguous and needs a clarifying question."
        ),
        "input_schema": _obj({"query": {"type": "string"}}),
    },
    {
        "name": "check_stock",
        "description": "Live distributor stock for one or more SKUs, with in-stock alternatives for any that are out.",
        "input_schema": _obj({"sku_ids": {"type": "array", "items": STR}}),
    },
    {
        "name": "set_order_item",
        "description": (
            "Add an item to the order or change its quantity. The quantity REPLACES any earlier quantity for this "
            "SKU. Validates the SKU, units and live stock; may refuse with a message to relay or a question to ask."
        ),
        "input_schema": _obj({
            "sku_id": {"type": "string"},
            "quantity_units": {"type": "integer", "description": "Total selling units (pieces / packs)."},
            "unit_basis": {
                "type": "string",
                "enum": ["selling_units", "converted_from_dozen", "converted_from_litres", "boxes_or_cases"],
                "description": "How the retailer expressed the quantity. Use boxes_or_cases if they said boxes, "
                               "cartons, cases or peti without giving the number of pieces.",
            },
            "quantity_as_spoken": {"type": "string", "description": "The retailer's own words, e.g. 'dedh darjan'."},
            "source": {
                "type": "string",
                "enum": ["retailer_request", "agent_replenishment_suggestion", "agent_cross_sell",
                         "alternative_for_unavailable"],
            },
            "large_quantity_reconfirmed": {
                "type": "boolean",
                "description": "true only after the retailer re-confirmed an unusually large quantity.",
            },
        }),
    },
    {
        "name": "remove_order_item",
        "description": "Remove an item from the order.",
        "input_schema": _obj({"sku_id": STR, "reason": STR}),
    },
    {
        "name": "get_order_summary",
        "description": (
            "Get the full current order (lines, quantities, prices, total) to read back. Required after the last "
            "change and before place_order."
        ),
        "input_schema": _obj({}),
    },
    {
        "name": "place_order",
        "description": (
            "Place the order after the retailer explicitly confirmed the full read-back. Creates the structured "
            "order record and sends it to the distributor's order system."
        ),
        "input_schema": _obj({
            "retailer_confirmation_words": {"type": "string", "description": "The retailer's exact confirming words."},
        }),
    },
    {
        "name": "schedule_callback",
        "description": "Create a callback task when the retailer asks to be called later or prefers a later time.",
        "input_schema": _obj({
            "when_text": {"type": "string", "description": "As the retailer said it, e.g. 'shaam 5 baje ke baad'."},
            "callback_date": _nullable({"type": "string", "description": "YYYY-MM-DD if known."}),
            "callback_time": _nullable({"type": "string", "description": "HH:MM 24h if known."}),
            "reason": {"type": "string"},
            "with_human_representative": {"type": "boolean", "description": (
                "True if the retailer wants their sales representative (a person) to call, not the AI.")},
        }),
    },
    {
        "name": "log_complaint",
        "description": "Raise a complaint ticket about an earlier order or product. Also escalates it to the sales team.",
        "input_schema": _obj({
            "category": {
                "type": "string",
                "enum": ["wrong_quantity", "wrong_product", "damaged_or_leaking", "expired_or_near_expiry",
                         "missing_or_late_delivery", "billing_or_pricing", "product_quality", "other"],
            },
            "description": {"type": "string"},
            "related_product": _nullable({"type": "string"}),
            "retailer_expectation": {"type": "string", "description": "What the retailer wants done, if stated."},
        }),
    },
    {
        "name": "escalate_to_human",
        "description": "Hand the matter to a human sales representative (callback or follow-up).",
        "input_schema": _obj({
            "reason": {
                "type": "string",
                "enum": ["retailer_requested", "commercial_terms_or_discount", "complaint", "repeated_misunderstanding",
                         "angry_or_abusive", "out_of_scope_query", "large_or_unusual_order", "other"],
            },
            "details": {"type": "string"},
            "urgency": {"type": "string", "enum": ["normal", "high"]},
        }),
    },
    {
        "name": "record_do_not_call",
        "description": "Record that the retailer does not want further calls. They will be suppressed from call plans.",
        "input_schema": _obj({"retailer_words": STR}),
    },
    {
        "name": "record_market_insight",
        "description": "Note market information the retailer shares (competitor activity, demand, requests).",
        "input_schema": _obj({
            "insight_type": {
                "type": "string",
                "enum": ["competitor_promotion", "competitor_pricing", "demand_trend", "retailer_stock_level",
                         "new_product_request", "other"],
            },
            "details": {"type": "string"},
            "brand_or_competitor": _nullable({"type": "string"}),
        }),
    },
    {
        "name": "end_call",
        "description": "Close the call with its outcome. Call it once, then say your goodbye line.",
        "input_schema": _obj({
            "outcome": {
                "type": "string",
                "enum": ["order_placed", "no_order_callback_scheduled", "no_order_not_interested",
                         "no_order_stocked_up", "escalated_to_human", "wrong_person", "do_not_call",
                         "unclear_line", "other"],
            },
            "summary": {"type": "string", "description": "One or two sentences for the sales team, in English."},
            "market_info": {"type": "string", "description": (
                "Market information the retailer mentioned at any point in this call, in English: competitor "
                "offers or prices, products customers ask for, demand changes, why they are not ordering. "
                "Empty string if none.")},
        }),
    },
]

for _tool in TOOLS:
    _tool["strict"] = True

TOOL_NAMES = {t["name"] for t in TOOLS}
