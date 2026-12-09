"""Recommendation engine: what to recommend, how much, and what to cross-sell.

All logic is deterministic and explainable, so a sales manager can audit why
the agent suggested something. The LLM decides *how to say it*; this module
decides *what is worth saying*. See docs/SOLUTION.md section C for the
rationale behind each rule.

Replenishment (per SKU the retailer already buys)
-------------------------------------------------
velocity v          = Average_Monthly_Quantity / 30            (units / day)
projected on-hand   = max(0, last_qty - v * days_since_last_order)
days to stock-out   = projected on-hand / v
target stock        = v * (purchase_frequency_days + delivery_lead_days)
need                = target stock - projected on-hand          (cover until next order)
urgency             = due_now  if days to stock-out <= lead + 3
                      due_soon if days to stock-out <  purchase cycle
                      not_due  otherwise
suggested qty       = ceil(need), bounded to [1, 2 x max(last, previous)],
                      then capped by live distributor stock and, when the
                      SKU is Low stock and the distributor's retailers together
                      need more than it holds, by a pro-rata share of it
                      (stock x this retailer's need / total need).

Cross-sell (SKUs the retailer has never bought, in stock at its distributor)
---------------------------------------------------------------------------
score = 0.35 * label hint (validated against history)
      + 0.25 * co-listing affinity with the retailer's current range
      + 0.20 * adoption among peer retailers (same outlet type)
      + 0.20 * brand is in the retailer's Preferred_Brands
trial qty = half the median monthly quantity of retailers who stock it, 2..6.
"""
from __future__ import annotations

import math
import statistics
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Callable

from .data_store import DataStore, Product
from .inventory import StockView

StockLookup = Callable[[str, str], StockView]

HINT_TARGETS = {
    "Saffola Gold replenishment": ("P006", "P007"),
    "Parachute 200 ml to 500 ml trade-up": ("P001",),
    "Saffola Oats cross-sell": ("P009", "P010", "P011"),
    "Livon / Set Wet personal care cross-sell": ("P012", "P013", "P014", "P015"),
}


@dataclass
class ReplenishmentLine:
    sku_id: str
    product: str
    last_qty: int
    prev_qty: int
    avg_monthly_qty: int
    days_since_last_order: int
    last_order_date: str
    projected_on_hand: float
    days_to_stockout: float
    urgency: str
    need_units: int
    suggested_units: int
    cap_reason: str
    stock_available: int
    stock_status: str
    unit_price_inr: int
    suggested_value_inr: int
    trend: str
    alternatives: list[dict] = field(default_factory=list)
    talking_point: str = ""


@dataclass
class CrossSellCandidate:
    sku_id: str
    product: str
    kind: str  # first_listing | trade_up | range_extension
    score: float
    reasons: list[str]
    trial_units: int
    stock_available: int
    unit_price_inr: int
    mrp_inr: int
    retailer_margin_per_unit_inr: int
    pitch_hint: str


def _round1(x: float) -> float:
    return round(x, 1)


class Recommender:
    def __init__(self, store: DataStore, delivery_lead_days: int = 2, low_stock_threshold: int = 15):
        self.store = store
        self.lead = delivery_lead_days
        self.low_threshold = low_stock_threshold
        self._buyers: dict[str, set[str]] = defaultdict(set)
        for rid, recs in store.history.items():
            for h in recs:
                self._buyers[h.sku_id].add(rid)
        # Combined replenishment need of every retailer of a distributor, per
        # SKU. When that exceeds live stock, suggestions are allocated pro-rata.
        self._dist_need: dict[tuple[str, str], int] = defaultdict(int)
        for rid, recs in store.history.items():
            d = store.retailers[rid].distributor_id
            cycle = store.preferences[rid].purchase_frequency_days
            for h in recs:
                self._dist_need[(d, h.sku_id)] += self._projection(h, cycle)[4]

    # ---------------------------------------------------------- projection
    def _projection(self, h, cycle: int) -> tuple[float, float, float, str, int]:
        """(velocity/day, projected on-hand, days to stock-out, urgency, need units)."""
        v = h.avg_monthly_qty / 30.0
        on_hand = max(0.0, h.last_qty - v * h.days_since_last_order)
        days_to_out = on_hand / v if v > 0 else 999.0
        need = max(0.0, v * (cycle + self.lead) - on_hand)
        if days_to_out <= self.lead + 3:
            urgency = "due_now"
        elif days_to_out < cycle:
            urgency = "due_soon"
        else:
            urgency = "not_due"
        need_units = math.ceil(need - 0.25) if need > 0.25 else 0
        if urgency == "not_due":
            need_units = 0
        else:
            need_units = max(1, min(need_units, 2 * max(h.last_qty, h.prev_qty, 1)))
        return v, on_hand, days_to_out, urgency, need_units

    # ------------------------------------------------------------ helpers
    def _cosine(self, a: str, b: str) -> float:
        ra, rb = self._buyers.get(a, set()), self._buyers.get(b, set())
        if not ra or not rb:
            return 0.0
        return len(ra & rb) / math.sqrt(len(ra) * len(rb))

    def alternatives(self, sku_id: str, distributor_id: str, stock: StockLookup, limit: int = 2) -> list[dict]:
        """In-stock substitutes: same brand and category first, then same category."""
        base = self.store.products[sku_id]

        def ml(p: Product) -> float:
            s = p.pack_size.lower().replace(" ", "")
            num = float("".join(ch for ch in s if ch.isdigit() or ch == ".") or 0)
            if s.endswith("ml") or (s.endswith("g") and not s.endswith("kg")):
                return num
            if "litre" in s or s.endswith("l") or s.endswith("kg"):
                return num * 1000
            return num

        ranked = []
        for p in self.store.products.values():
            if p.sku_id == sku_id or p.category != base.category:
                continue
            sv = stock(distributor_id, p.sku_id)
            if sv.available_units <= 0:
                continue
            same_brand = p.brand == base.brand
            same_line = same_brand and p.name == base.name
            size_gap = abs(ml(p) - ml(base)) / max(ml(base), 1)
            ranked.append(((0 if same_line else 1 if same_brand else 2), size_gap, p, sv))
        ranked.sort(key=lambda x: (x[0], x[1]))
        out = []
        for tier, _, p, sv in ranked[:limit]:
            out.append({
                "sku_id": p.sku_id,
                "product": p.display,
                "why": ["same product, different pack", "same brand", "same category"][tier],
                "available_units": sv.available_units,
                "unit_price_inr": p.price_inr,
            })
        return out

    # ------------------------------------------------------ replenishment
    def replenishment(self, retailer_id: str, stock: StockLookup) -> list[ReplenishmentLine]:
        retailer = self.store.retailers[retailer_id]
        pref = self.store.preferences[retailer_id]
        cycle = pref.purchase_frequency_days
        lines: list[ReplenishmentLine] = []
        for h in self.store.history_for(retailer_id):
            p = self.store.products[h.sku_id]
            v, on_hand, days_to_out, urgency, need_units = self._projection(h, cycle)
            sv = stock(retailer.distributor_id, h.sku_id)
            suggested, cap_reason = need_units, ""
            if need_units > 0:
                if sv.available_units <= 0:
                    suggested, cap_reason = 0, "out of stock at distributor"
                else:
                    total_need = self._dist_need.get((retailer.distributor_id, h.sku_id), need_units)
                    if sv.status == "Low stock" and total_need > sv.available_units:
                        fair = max(1, math.floor(sv.available_units * need_units / total_need))
                        if fair < suggested:
                            suggested = fair
                            cap_reason = (f"low stock: pro-rata share of {sv.available_units} units across "
                                          f"outlets needing {total_need}")
                    if suggested > sv.available_units:
                        suggested, cap_reason = sv.available_units, f"only {sv.available_units} units in stock"

            if h.last_qty >= 1.3 * max(h.prev_qty, 1):
                trend = "growing"
            elif h.last_qty <= 0.7 * h.prev_qty:
                trend = "slowing"
            else:
                trend = "steady"

            if urgency == "due_now":
                status_txt = ("probably already out" if on_hand < 0.5
                              else f"about {on_hand:.0f} left, ~{days_to_out:.0f} days of sales")
            elif urgency == "due_soon":
                status_txt = f"~{days_to_out:.0f} days of stock left, less than the {cycle}-day order cycle"
            else:
                status_txt = f"~{days_to_out:.0f} days of stock left"
            tp = (f"Last order {h.last_qty} ({h.days_since_last_order} days ago), sells ~{h.avg_monthly_qty}/month, "
                  f"{status_txt}.")
            if suggested:
                tp += f" Suggest {suggested} to cover the next {cycle + self.lead} days"
                tp += f" ({cap_reason})." if cap_reason else "."

            lines.append(ReplenishmentLine(
                sku_id=h.sku_id,
                product=p.display,
                last_qty=h.last_qty,
                prev_qty=h.prev_qty,
                avg_monthly_qty=h.avg_monthly_qty,
                days_since_last_order=h.days_since_last_order,
                last_order_date=h.order_date.isoformat(),
                projected_on_hand=_round1(on_hand),
                days_to_stockout=_round1(min(days_to_out, 999.0)),
                urgency=urgency,
                need_units=need_units,
                suggested_units=suggested,
                cap_reason=cap_reason,
                stock_available=sv.available_units,
                stock_status=sv.status,
                unit_price_inr=p.price_inr,
                suggested_value_inr=suggested * p.price_inr,
                trend=trend,
                alternatives=self.alternatives(h.sku_id, retailer.distributor_id, stock)
                if sv.available_units <= 0 else [],
                talking_point=tp,
            ))
        order = {"due_now": 0, "due_soon": 1, "not_due": 2}
        # Lead with what is most urgent and can actually be supplied, by value.
        lines.sort(key=lambda l: (order[l.urgency], -l.suggested_value_inr, l.days_to_stockout))
        return lines

    # ---------------------------------------------------------- cross-sell
    def cross_sell(self, retailer_id: str, stock: StockLookup, limit: int = 3) -> list[CrossSellCandidate]:
        retailer = self.store.retailers[retailer_id]
        pref = self.store.preferences[retailer_id]
        owned = {h.sku_id for h in self.store.history_for(retailer_id)}
        peers = [r.retailer_id for r in self.store.retailers.values()
                 if r.outlet_type == retailer.outlet_type and r.retailer_id != retailer_id]

        hint_targets = set(HINT_TARGETS.get(pref.cross_sell_hint, ()))
        # Validate the label against history (see data quality finding DQ07).
        hint_note = ""
        if pref.cross_sell_hint == "Saffola Gold replenishment" and owned & {"P006", "P007"}:
            hint_targets = set()  # genuine replenishment: handled by the replenishment engine
            hint_note = "label is replenishment of a SKU already bought"
        if pref.cross_sell_hint == "Parachute 200 ml to 500 ml trade-up" and "P001" in owned:
            hint_targets = set()
            hint_note = "already buys 500 ml"

        raw: list[tuple[str, float, float, float, float]] = []
        for sku_id, p in self.store.products.items():
            if sku_id in owned:
                continue
            sv = stock(retailer.distributor_id, sku_id)
            if sv.available_units < 2:
                continue
            hint = 1.0 if sku_id in hint_targets else 0.0
            cf = statistics.mean(self._cosine(sku_id, t) for t in owned) if owned else 0.0
            peer = (sum(1 for r in peers if sku_id in {h.sku_id for h in self.store.history_for(r)}) / len(peers)
                    if peers else 0.0)
            brand = 1.0 if p.brand in pref.preferred_brands else 0.0
            raw.append((sku_id, hint, cf, peer, brand))
        if not raw:
            return []
        max_cf = max(r[2] for r in raw) or 1.0

        out: list[CrossSellCandidate] = []
        for sku_id, hint, cf, peer, brand in raw:
            p = self.store.products[sku_id]
            sv = stock(retailer.distributor_id, sku_id)
            score = 0.35 * hint + 0.25 * (cf / max_cf) + 0.20 * peer + 0.20 * brand
            reasons = []
            if hint:
                reasons.append(f"matches cross-sell opportunity '{pref.cross_sell_hint}'")
            if brand:
                reasons.append(f"{p.brand} is a preferred brand of this retailer but this SKU is not stocked")
            if peer >= 0.4:
                reasons.append(f"{peer:.0%} of similar {retailer.outlet_type} outlets stock it")
            if cf / max_cf >= 0.8:
                reasons.append("often stocked alongside this retailer's current range")
            if not reasons:
                reasons.append("best remaining fit with current range")

            kind = "first_listing"
            if sku_id == "P001" and "P002" in owned:
                kind = "trade_up"
            elif any(self.store.products[o].brand == p.brand for o in owned):
                kind = "range_extension"

            buyer_qty = [h.avg_monthly_qty for r in self._buyers.get(sku_id, ())
                         for h in self.store.history_for(r) if h.sku_id == sku_id]
            trial = int(min(6, max(2, round(statistics.median(buyer_qty) / 2)))) if buyer_qty else 2
            if sv.status == "Low stock":
                trial = min(trial, max(1, sv.available_units // 3))
            trial = min(trial, sv.available_units)

            margin = p.mrp_inr - p.price_inr
            if kind == "trade_up":
                small = self.store.products["P002"]
                per_ml_small = small.mrp_inr / 200
                per_ml_big = p.mrp_inr / 500
                pitch = (f"Trade-up from the 200 ml: shopper pays {1 - per_ml_big / per_ml_small:.0%} less per ml, and "
                         f"the retailer earns Rs {margin} per piece vs Rs {small.mrp_inr - small.price_inr} on 200 ml.")
            else:
                pitch = f"{p.display}: retailer margin Rs {margin} per {p.selling_unit} (MRP Rs {p.mrp_inr})."
            out.append(CrossSellCandidate(
                sku_id=sku_id, product=p.display, kind=kind, score=round(score, 3), reasons=reasons,
                trial_units=trial, stock_available=sv.available_units, unit_price_inr=p.price_inr,
                mrp_inr=p.mrp_inr, retailer_margin_per_unit_inr=margin, pitch_hint=pitch,
            ))
        out.sort(key=lambda c: -c.score)
        if hint_note and out:
            out[0].reasons.append(f"(label check: {hint_note})")
        return out[:limit]

    # ------------------------------------------------------------ briefing
    def briefing(self, retailer_id: str, stock: StockLookup, max_prompts: int = 3,
                 open_issues: list[dict] | None = None) -> dict:
        """Compact, post-verification context the agent receives for the call."""
        r = self.store.retailers[retailer_id]
        pref = self.store.preferences[retailer_id]
        repl = self.replenishment(retailer_id, stock)
        due = [l for l in repl if l.urgency != "not_due" and l.suggested_units > 0]
        due_oos = [l for l in repl if l.urgency != "not_due" and l.stock_available <= 0]
        not_due = [l for l in repl if l.urgency == "not_due"]
        xs = self.cross_sell(retailer_id, stock)

        def slim(l: ReplenishmentLine) -> dict:
            return {
                "sku_id": l.sku_id, "product": l.product, "last_qty": l.last_qty, "prev_qty": l.prev_qty,
                "avg_monthly_qty": l.avg_monthly_qty, "days_since_last_order": l.days_since_last_order,
                "urgency": l.urgency, "suggested_units": l.suggested_units, "cap_reason": l.cap_reason or None,
                "stock_available": l.stock_available, "unit_price_inr": l.unit_price_inr, "trend": l.trend,
                "talking_point": l.talking_point,
            }

        return {
            "retailer": {
                "retailer_id": r.retailer_id, "name": r.name, "city": r.city, "outlet_type": r.outlet_type,
                "preferred_language": r.language, "distributor_id": r.distributor_id,
                "purchase_cycle_days": pref.purchase_frequency_days,
                "typical_order_value_inr": pref.typical_order_value_inr,
                "preferred_brands": list(pref.preferred_brands),
            },
            "as_of_date": self.store.as_of.isoformat(),
            "days_since_most_recent_order": min((l.days_since_last_order for l in repl), default=None),
            "lead_with": [slim(l) for l in due[:max_prompts]],
            "also_due": [slim(l) for l in due[max_prompts:]],
            "regular_skus_out_of_stock": [
                {"sku_id": l.sku_id, "product": l.product, "last_qty": l.last_qty, "alternatives": l.alternatives}
                for l in due_oos
            ],
            "regular_skus_not_due": [
                {"sku_id": l.sku_id, "product": l.product, "last_qty": l.last_qty,
                 "days_since_last_order": l.days_since_last_order, "stock_available": l.stock_available}
                for l in not_due
            ],
            "cross_sell": {
                "primary": asdict(xs[0]) if xs else None,
                "backup": asdict(xs[1]) if len(xs) > 1 else None,
                "rule": "Offer at most ONE cross-sell, only after the replenishment order is captured and only if "
                        "the call is going well. If declined, accept and move on.",
            },
            "open_issues": open_issues or [],
            "suggested_basket_value_inr": sum(l.suggested_value_inr for l in due),
        }
