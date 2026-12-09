"""Mock distributor Order Management System (OMS / DMS) integration.

In production each distributor's DMS exposes an order-intake API (or an SFTP /
EDI drop). The agent's order service talks to it through an adapter with the
same contract as this mock: validate, de-duplicate on order_id (idempotency
key), acknowledge with the distributor's own reference. The FastAPI app also
exposes this as POST /api/oms/v1/orders so the contract can be exercised
over HTTP.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .ops_store import now_iso

REQUIRED_ORDER_FIELDS = ("order_id", "distributor_id", "retailer", "lines", "order_value_inr", "confirmation")
REQUIRED_LINE_FIELDS = ("sku_id", "quantity_units", "unit_price_inr", "line_value_inr")


class DistributorOMS:
    def __init__(self, inbox_dir: Path):
        self.inbox_dir = inbox_dir
        self.inbox_dir.mkdir(parents=True, exist_ok=True)

    def validate(self, order: dict[str, Any]) -> list[str]:
        errors = [f"missing field '{f}'" for f in REQUIRED_ORDER_FIELDS if f not in order]
        if errors:
            return errors
        if order["confirmation"].get("status") != "CONFIRMED_BY_RETAILER":
            errors.append("order is not confirmed by the retailer")
        total = 0
        for i, line in enumerate(order["lines"], start=1):
            missing = [f for f in REQUIRED_LINE_FIELDS if f not in line]
            if missing:
                errors.append(f"line {i}: missing {missing}")
                continue
            if int(line["quantity_units"]) <= 0:
                errors.append(f"line {i}: quantity must be positive")
            if int(line["quantity_units"]) * int(line["unit_price_inr"]) != int(line["line_value_inr"]):
                errors.append(f"line {i}: line value does not equal quantity x price")
            total += int(line["line_value_inr"])
        if total != int(order["order_value_inr"]):
            errors.append("order value does not equal the sum of line values")
        return errors

    def submit(self, order: dict[str, Any]) -> dict[str, Any]:
        dist_dir = self.inbox_dir / order.get("distributor_id", "UNKNOWN")
        dist_dir.mkdir(parents=True, exist_ok=True)
        path = dist_dir / f"{order.get('order_id', 'unknown')}.json"
        if path.exists():  # idempotent replay: same order id -> same acknowledgement
            existing = json.loads(path.read_text())
            return {**existing["ack"], "duplicate": True}

        errors = self.validate(order)
        if errors:
            return {"accepted": False, "errors": errors, "received_at": now_iso()}
        ref = "DMS-" + order["distributor_id"] + "-" + hashlib.sha1(order["order_id"].encode()).hexdigest()[:8].upper()
        ack = {"accepted": True, "dms_order_ref": ref, "received_at": now_iso(), "duplicate": False,
               "expected_dispatch": "next beat day (illustrative)"}
        path.write_text(json.dumps({"order": order, "ack": ack}, indent=2, ensure_ascii=False))
        return ack
