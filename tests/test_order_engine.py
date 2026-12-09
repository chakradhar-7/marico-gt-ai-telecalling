"""Order guardrails: units, stock, re-confirmation, read-back, OMS integration."""
import json

from app.order_engine import OrderDraft


def draft(services, rid="R039"):
    r = services.store.retailers[rid]
    return OrderDraft(r, "CALL-TEST", services.store, services.inventory, services.recommender, services.ops,
                      services.oms, services.settings)


def add(d, sku, qty, basis="selling_units", reconfirmed=False):
    return d.set_item(sku, qty, basis, f"{qty}", "retailer_request", reconfirmed)


def test_boxes_are_never_converted(services):
    d = draft(services)
    res = add(d, "P002", 2, basis="boxes_or_cases")
    assert not res["ok"] and res["error"] == "UNIT_CONVERSION_UNKNOWN"
    assert d.cart()["lines"] == []


def test_quantity_above_stock_is_refused(services):
    d = draft(services)  # D004 has 19 x P002
    res = add(d, "P002", 25, reconfirmed=True)
    assert res["error"] == "EXCEEDS_STOCK" and res["available_units"] == 19


def test_out_of_stock_is_refused_with_alternatives(services):
    d = draft(services, "R047")  # D005: Saffola Gold out of stock
    res = add(d, "P007", 4)
    assert res["error"] == "OUT_OF_STOCK"
    assert res["alternatives"]


def test_set_replaces_quantity(services):
    d = draft(services)
    add(d, "P001", 10)
    add(d, "P001", 15)
    lines = d.cart()["lines"]
    assert len(lines) == 1 and lines[0]["quantity_units"] == 15


def test_fractional_or_bool_quantity_rejected(services):
    d = draft(services)
    assert add(d, "P001", 2.5)["error"] == "BAD_QUANTITY"
    assert add(d, "P001", True)["error"] == "BAD_QUANTITY"


def test_unusually_large_quantity_needs_reconfirmation(services):
    d = draft(services, "R022")  # P002: usually 2 pieces; 134 in stock at D003
    res = add(d, "P002", 20)
    assert res["error"] == "NEEDS_RECONFIRMATION"
    assert d.cart()["lines"] == []
    assert add(d, "P002", 20, reconfirmed=True)["ok"]


def test_place_requires_read_back_after_last_change(services):
    d = draft(services)
    add(d, "P001", 10)
    assert d.place("haan", True, "Hindi")["error"] == "READ_BACK_REQUIRED"
    d.summary()
    add(d, "P001", 12)  # change after read-back
    assert d.place("haan", True, "Hindi")["error"] == "READ_BACK_REQUIRED"
    d.summary()
    res = d.place("haan confirm kar do", True, "Hindi")
    assert res["ok"] and res["status"] == "SUBMITTED_TO_DISTRIBUTOR"


def test_place_requires_identity(services):
    d = draft(services)
    add(d, "P001", 10)
    d.summary()
    assert d.place("yes", False, "Hindi")["error"] == "IDENTITY_NOT_VERIFIED"


def test_placed_order_reserves_stock_and_is_structured(services):
    before = services.inventory.stock("D004", "P001").available_units
    d = draft(services)
    add(d, "P001", 15)
    add(d, "P002", 10)
    d.summary()
    res = d.place("haan", True, "Hindi")
    order = d.placed_order
    assert services.inventory.stock("D004", "P001").available_units == before - 15
    assert order["order_value_inr"] == 15 * 176 + 10 * 84 == res["order_value_inr"]
    assert order["distributor_id"] == "D004" and order["retailer"]["retailer_id"] == "R039"
    assert order["confirmation"]["status"] == "CONFIRMED_BY_RETAILER"
    assert order["oms_sync"]["accepted"] and order["oms_sync"]["dms_order_ref"].startswith("DMS-D004-")
    saved = json.loads((services.settings.outputs_dir / "orders" / f"{order['order_id']}.json").read_text())
    assert saved["order_id"] == order["order_id"]
    # locked after placement
    assert add(d, "P001", 1)["error"] == "ORDER_ALREADY_PLACED"


def test_large_order_is_held_for_review(services):
    d = draft(services, "R022")  # typical order Rs 1,219
    add(d, "P002", 50, reconfirmed=True)  # 50 x 84 = 4,200 > 3 x 1,219 = 3,657
    d.summary()
    res = d.place("haan", True, "Hindi")
    assert res["status"] == "PENDING_REVIEW"
    assert d.placed_order["oms_sync"]["submitted"] is False


def test_oms_validates_and_is_idempotent(services):
    d = draft(services)
    add(d, "P001", 5)
    d.summary()
    d.place("yes", True, "English")
    order = d.placed_order
    again = services.oms.submit(order)
    assert again["duplicate"] and again["dms_order_ref"] == order["oms_sync"]["dms_order_ref"]
    bad = {**order, "order_id": "ORD-BAD", "order_value_inr": 1}
    assert not services.oms.submit(bad)["accepted"]
