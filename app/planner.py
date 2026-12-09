"""Call planner: who to call today, in what order, and when.

Decision rules (docs/SOLUTION.md section C.1):

1. Suppress: Do_Not_Call_Flag in the workbook, or a do-not-call request
   recorded on an earlier call. These are never dialled.
2. Honour callbacks: a callback promised for today is scheduled at the
   requested time and goes to the top of the list.
3. Call today when the retailer is due:
     * order-cycle progress >= 85% (days since most recent order / cycle), or
     * SKUs already projected to be out of stock are worth at least one
       typical order AND at least half the cycle has elapsed (urgent
       replenishment, without calling someone who ordered two days ago).
   Otherwise the next call date is projected from the cycle.
4. Rank by expected order value = P(order) x expected basket, where
   P(order) is a transparent heuristic until pilot data trains a model.
5. Slot within the retailer's preferred calling window, staggered by the
   number of concurrent lines, with a retry policy for unanswered calls.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass, field

from .data_store import DataStore
from .inventory import InventoryService
from .ops_store import OpsStore
from .recommender import Recommender

RETRY_POLICY = (
    "No answer / busy: retry after 45 min, max 3 attempts inside the preferred window; then move to the next "
    "day's window. After 2 days unanswered, hand over to the distributor salesman's beat plan."
)


@dataclass
class PlannedCall:
    retailer_id: str
    retailer_name: str
    city: str
    language: str
    distributor_id: str
    window: str
    decision: str  # call_today | callback | rep_callback | not_due | suppressed
    slot_time: str | None
    priority_rank: int | None
    priority_score: float
    p_order: float
    expected_basket_inr: int
    cycle_progress: float
    urgent_value_inr: int
    reasons: list[str] = field(default_factory=list)
    lead_skus: list[str] = field(default_factory=list)
    cross_sell: str | None = None
    next_call_date: str | None = None


def _add_minutes(t: dt.time, minutes: float) -> dt.time:
    base = dt.datetime.combine(dt.date(2000, 1, 1), t) + dt.timedelta(minutes=minutes)
    return base.time()


class CallPlanner:
    def __init__(self, store: DataStore, inventory: InventoryService, recommender: Recommender, ops: OpsStore,
                 concurrent_lines: int = 5, avg_call_minutes: float = 3.0):
        self.store = store
        self.inventory = inventory
        self.rec = recommender
        self.ops = ops
        self.lines = concurrent_lines
        self.avg_call_minutes = avg_call_minutes

    def is_suppressed(self, retailer_id: str) -> tuple[bool, str]:
        if self.store.preferences[retailer_id].do_not_call:
            return True, "Do_Not_Call_Flag = Yes in Retailer_Preferences"
        if self.ops.dnc_override(retailer_id):
            return True, "Retailer asked not to be called (recorded on an earlier call)"
        return False, ""

    def assess(self, retailer_id: str) -> PlannedCall:
        r = self.store.retailers[retailer_id]
        pref = self.store.preferences[retailer_id]
        stock = self.inventory.stock
        base = dict(retailer_id=r.retailer_id, retailer_name=r.name, city=r.city, language=r.language,
                    distributor_id=r.distributor_id, window=pref.window_label)

        suppressed, why = self.is_suppressed(retailer_id)
        if suppressed:
            return PlannedCall(**base, decision="suppressed", slot_time=None, priority_rank=None,
                               priority_score=0.0, p_order=0.0, expected_basket_inr=0, cycle_progress=0.0,
                               urgent_value_inr=0, reasons=[why])

        repl = self.rec.replenishment(retailer_id, stock)
        xs = self.rec.cross_sell(retailer_id, stock, limit=1)
        days_since = min((l.days_since_last_order for l in repl), default=0)
        cycle = pref.purchase_frequency_days
        progress = days_since / cycle if cycle else 1.0
        due = [l for l in repl if l.urgency != "not_due" and l.suggested_units > 0]
        due_now = [l for l in due if l.urgency == "due_now"]
        urgent_value = sum(l.suggested_value_inr for l in due_now)
        basket = sum(l.suggested_value_inr for l in due)
        expected_basket = int(min(basket, 1.5 * pref.typical_order_value_inr))
        oos_regulars = [l for l in repl if l.urgency != "not_due" and l.stock_available <= 0]
        complaints = [t for t in self.ops.list_tasks("complaint", retailer_id) if t.get("status") == "OPEN"]

        p = 0.35 + 0.35 * min(progress, 1.2) / 1.2 + (0.10 if len(due_now) >= 3 else 0.0)
        p -= 0.10 if complaints else 0.0
        p -= 0.05 * min(len(oos_regulars), 2)
        p = max(0.05, min(0.9, p))

        reasons = [f"Most recent order {days_since} days ago vs {cycle}-day cycle ({progress:.0%} of cycle)"]
        if due_now:
            reasons.append(f"{len(due_now)} SKUs projected out of stock (Rs {urgent_value:,} to replenish)")
        if oos_regulars:
            reasons.append("Regular SKUs out of stock at distributor: "
                           + ", ".join(l.product for l in oos_regulars) + " (offer alternatives)")
        if complaints:
            reasons.append("Open complaint: acknowledge before selling")

        today = [t for t in self.ops.list_tasks("callback", retailer_id)
                 if t.get("status") == "OPEN" and t.get("callback_date") == self.store.as_of.isoformat()]
        rep_callbacks = [t for t in today if t.get("with_human_representative")]
        callbacks = [t for t in today if not t.get("with_human_representative")]
        is_due = progress >= 0.85 or (urgent_value >= pref.typical_order_value_inr and progress >= 0.5)
        if rep_callbacks:  # the retailer asked for a person: the representative calls, not the AI
            decision = "rep_callback"
            reasons.insert(0, f"Sales representative calls back {rep_callbacks[-1].get('when_text') or 'today'} "
                              f"(retailer asked for a person): {rep_callbacks[-1].get('reason', '')}")
        elif callbacks:
            decision = "callback"
            reasons.insert(0, f"Callback promised for {callbacks[-1].get('callback_time') or 'today'}: "
                              f"{callbacks[-1].get('reason', '')}")
        elif is_due:
            decision = "call_today"
        else:
            decision = "not_due"

        next_date = None
        if decision == "not_due":
            days_left = max(1, round(0.85 * cycle - days_since))
            next_date = (self.store.as_of + dt.timedelta(days=days_left)).isoformat()

        return PlannedCall(
            **base, decision=decision, slot_time=None, priority_rank=None,
            priority_score=round(p * expected_basket, 1), p_order=round(p, 2), expected_basket_inr=expected_basket,
            cycle_progress=round(progress, 2), urgent_value_inr=urgent_value, reasons=reasons,
            lead_skus=[f"{l.product} x{l.suggested_units}" for l in due[:3]],
            cross_sell=xs[0].product if xs else None, next_call_date=next_date,
        )

    def build_plan(self) -> dict:
        assessed = [self.assess(rid) for rid in sorted(self.store.retailers)]
        to_call = [c for c in assessed if c.decision in ("call_today", "callback")]
        to_call.sort(key=lambda c: (c.decision != "callback", -c.priority_score))
        for rank, c in enumerate(to_call, start=1):
            c.priority_rank = rank

        # Stagger inside each preferred window by available concurrent lines.
        by_window: dict[str, list[PlannedCall]] = {}
        for c in to_call:
            by_window.setdefault(c.window, []).append(c)
        overflow = 0
        for window, calls in by_window.items():
            start = self.store.preferences[calls[0].retailer_id].window_start
            end = self.store.preferences[calls[0].retailer_id].window_end
            for i, c in enumerate(calls):
                slot = _add_minutes(start, (i // self.lines) * self.avg_call_minutes)
                if slot >= end:
                    overflow += 1
                    c.reasons.append("Window full at current line capacity: first slot of next window")
                c.slot_time = slot.strftime("%H:%M")

        suppressed = [c for c in assessed if c.decision == "suppressed"]
        rep_callbacks = [c for c in assessed if c.decision == "rep_callback"]
        not_due = sorted((c for c in assessed if c.decision == "not_due"), key=lambda c: c.next_call_date or "")
        total_expected = sum(c.p_order * c.expected_basket_inr for c in to_call)
        return {
            "as_of_date": self.store.as_of.isoformat(),
            "summary": {
                "retailers": len(assessed),
                "to_call_today": len(to_call),
                "callbacks": sum(1 for c in to_call if c.decision == "callback"),
                "representative_callbacks": len(rep_callbacks),
                "not_due": len(not_due),
                "suppressed_do_not_call": len(suppressed),
                "expected_orders": round(sum(c.p_order for c in to_call), 1),
                "expected_order_value_inr": int(total_expected),
                "concurrent_lines": self.lines,
                "window_overflow": overflow,
                "by_window": {w: len(v) for w, v in sorted(by_window.items())},
            },
            "retry_policy": RETRY_POLICY,
            "calls": [asdict(c) for c in sorted(to_call, key=lambda c: c.priority_rank or 0)],
            "not_due": [asdict(c) for c in not_due],
            "suppressed": [asdict(c) for c in suppressed],
            "representative_callbacks": [asdict(c) for c in rep_callbacks],
        }
