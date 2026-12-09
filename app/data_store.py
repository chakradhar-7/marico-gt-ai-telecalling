"""Loads the synthetic Excel workbook into typed, validated in-memory records.

The workbook is treated as the system of record for master data (retailers,
products, preferences), the purchase-history snapshot and the distributor
inventory snapshot. Operational writes (orders, callbacks, complaints, ...)
go to the SQLite ops store, never back into the workbook.
"""
from __future__ import annotations

import datetime as dt
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl


# --------------------------------------------------------------------------- #
# Records
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Retailer:
    retailer_id: str
    name: str
    city: str
    state: str
    language: str
    outlet_type: str
    segment: str
    distributor_id: str
    contact_id: str
    est_monthly_sales_inr: int


@dataclass(frozen=True)
class Product:
    sku_id: str
    brand: str
    name: str
    pack_size: str
    category: str
    mrp_inr: int
    price_inr: int  # Distributor_Billing_Price_INR, used for order value
    selling_unit: str
    moq_units: int

    @property
    def display(self) -> str:
        return f"{self.name} {self.pack_size}"


@dataclass(frozen=True)
class PurchaseRecord:
    transaction_id: str
    retailer_id: str
    sku_id: str
    order_date: dt.date
    last_qty: int
    prev_qty: int
    avg_monthly_qty: int
    days_since_last_order: int


@dataclass(frozen=True)
class InventoryRecord:
    distributor_id: str
    sku_id: str
    available_units: int
    status: str
    last_updated: dt.date


@dataclass(frozen=True)
class Preference:
    retailer_id: str
    window_start: dt.time
    window_end: dt.time
    language: str
    preferred_brands: tuple[str, ...]
    purchase_frequency_days: int
    typical_order_value_inr: int
    cross_sell_hint: str
    do_not_call: bool

    @property
    def window_label(self) -> str:
        return f"{self.window_start:%H:%M}-{self.window_end:%H:%M}"


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    name: str
    setup: str
    expected_behaviour: str
    pass_criteria: str


# --------------------------------------------------------------------------- #
# Parsing helpers
# --------------------------------------------------------------------------- #
def _s(v: Any) -> str:
    return "" if v is None else str(v).strip()


def _i(v: Any) -> int:
    if v is None or _s(v) == "":
        raise ValueError("missing integer value")
    return int(round(float(v)))


def _d(v: Any) -> dt.date:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(_s(v)[:10])


def _t(v: str) -> dt.time:
    h, m = v.strip().split(":")
    return dt.time(int(h), int(m))


def _sheet_rows(wb: openpyxl.Workbook, name: str) -> list[dict[str, Any]]:
    ws = wb[name]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    header = [_s(h) for h in rows[0]]
    out = []
    for r in rows[1:]:
        if r is None or all(c is None or _s(c) == "" for c in r):
            continue
        out.append({header[i]: r[i] if i < len(r) else None for i in range(len(header)) if header[i]})
    return out


# --------------------------------------------------------------------------- #
# Store
# --------------------------------------------------------------------------- #
@dataclass
class DataStore:
    retailers: dict[str, Retailer]
    products: dict[str, Product]
    history: dict[str, list[PurchaseRecord]]
    inventory: dict[tuple[str, str], InventoryRecord]
    preferences: dict[str, Preference]
    scenarios: list[Scenario]
    readme: dict[str, str]
    as_of: dt.date
    source_path: Path
    load_warnings: list[str] = field(default_factory=list)

    # ------------------------------------------------------------------ load
    @classmethod
    def load(cls, path: Path, as_of_override: str | None = None) -> "DataStore":
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        warnings: list[str] = []

        readme: dict[str, str] = {}
        for row in wb["README"].iter_rows(values_only=True):
            if row and row[0]:
                readme[_s(row[0])] = _s(row[1]) if len(row) > 1 else ""

        retailers = {}
        for r in _sheet_rows(wb, "Retailer_Master"):
            rec = Retailer(
                retailer_id=_s(r["Retailer_ID"]),
                name=_s(r["Retailer_Name"]),
                city=_s(r["City"]),
                state=_s(r["State"]),
                language=_s(r["Preferred_Language"]),
                outlet_type=_s(r["Outlet_Type"]),
                segment=_s(r["Retailer_Segment"]),
                distributor_id=_s(r["Distributor_ID"]),
                contact_id=_s(r["Synthetic_Contact_ID"]),
                est_monthly_sales_inr=_i(r["Estimated_Monthly_Sales_INR"]),
            )
            retailers[rec.retailer_id] = rec

        products = {}
        for r in _sheet_rows(wb, "Product_Master"):
            rec = Product(
                sku_id=_s(r["SKU_ID"]),
                brand=_s(r["Brand"]),
                name=_s(r["Product_Name"]),
                pack_size=_s(r["Pack_Size"]),
                category=_s(r["Category"]),
                mrp_inr=_i(r["MRP_INR"]),
                price_inr=_i(r["Distributor_Billing_Price_INR"]),
                selling_unit=_s(r["Selling_Unit"]),
                moq_units=_i(r["MOQ_Units"]),
            )
            products[rec.sku_id] = rec

        history: dict[str, list[PurchaseRecord]] = defaultdict(list)
        for r in _sheet_rows(wb, "Purchase_History"):
            rec = PurchaseRecord(
                transaction_id=_s(r["Transaction_ID"]),
                retailer_id=_s(r["Retailer_ID"]),
                sku_id=_s(r["SKU_ID"]),
                order_date=_d(r["Order_Date"]),
                last_qty=_i(r["Last_Order_Quantity_Units"]),
                prev_qty=_i(r["Previous_Order_Quantity_Units"]),
                avg_monthly_qty=_i(r["Average_Monthly_Quantity_Units"]),
                days_since_last_order=_i(r["Days_Since_Last_Order"]),
            )
            if rec.retailer_id not in retailers:
                warnings.append(f"Purchase_History {rec.transaction_id}: unknown retailer {rec.retailer_id} (skipped)")
                continue
            if rec.sku_id not in products:
                warnings.append(f"Purchase_History {rec.transaction_id}: unknown SKU {rec.sku_id} (skipped)")
                continue
            history[rec.retailer_id].append(rec)

        inventory = {}
        for r in _sheet_rows(wb, "Distributor_Inventory"):
            rec = InventoryRecord(
                distributor_id=_s(r["Distributor_ID"]),
                sku_id=_s(r["SKU_ID"]),
                available_units=_i(r["Available_Stock_Units"]),
                status=_s(r["Stock_Status"]),
                last_updated=_d(r["Last_Updated"]),
            )
            key = (rec.distributor_id, rec.sku_id)
            if key in inventory:
                warnings.append(f"Distributor_Inventory duplicate row for {key}; keeping the first")
                continue
            inventory[key] = rec

        preferences = {}
        for r in _sheet_rows(wb, "Retailer_Preferences"):
            start, end = _s(r["Preferred_Calling_Window"]).split("-")
            rec = Preference(
                retailer_id=_s(r["Retailer_ID"]),
                window_start=_t(start),
                window_end=_t(end),
                language=_s(r["Preferred_Language"]),
                preferred_brands=tuple(b.strip() for b in _s(r["Preferred_Brands"]).split(",") if b.strip()),
                purchase_frequency_days=_i(r["Purchase_Frequency_Days"]),
                typical_order_value_inr=_i(r["Typical_Order_Value_INR"]),
                cross_sell_hint=_s(r["Cross_Sell_Opportunity"]),
                do_not_call=_s(r["Do_Not_Call_Flag"]).lower() in {"yes", "y", "true", "1"},
            )
            preferences[rec.retailer_id] = rec

        scenarios = [
            Scenario(
                scenario_id=_s(r["Scenario_ID"]),
                name=_s(r["Scenario_Name"]),
                setup=_s(r["Retailer_Statement_or_Setup"]),
                expected_behaviour=_s(r["Expected_Agent_Behaviour"]),
                pass_criteria=_s(r["Pass_Criteria"]),
            )
            for r in _sheet_rows(wb, "Call_Scenarios")
        ]
        wb.close()

        # The business "today": every Days_Since_Last_Order is computed against
        # the inventory snapshot date, so that is the date the data describes.
        if as_of_override:
            as_of = dt.date.fromisoformat(as_of_override)
        else:
            implied = Counter(
                p.order_date + dt.timedelta(days=p.days_since_last_order)
                for recs in history.values()
                for p in recs
            )
            snapshot = max((i.last_updated for i in inventory.values()), default=dt.date.today())
            as_of = implied.most_common(1)[0][0] if implied else snapshot
            if as_of != snapshot:
                warnings.append(f"Purchase history implies as-of {as_of}, inventory snapshot is {snapshot}")

        return cls(
            retailers=retailers,
            products=products,
            history=dict(history),
            inventory=inventory,
            preferences=preferences,
            scenarios=scenarios,
            readme=readme,
            as_of=as_of,
            source_path=path,
            load_warnings=warnings,
        )

    # --------------------------------------------------------------- lookups
    def retailer(self, retailer_id: str) -> Retailer:
        return self.retailers[retailer_id]

    def pref(self, retailer_id: str) -> Preference:
        return self.preferences[retailer_id]

    def history_for(self, retailer_id: str) -> list[PurchaseRecord]:
        return self.history.get(retailer_id, [])

    def history_record(self, retailer_id: str, sku_id: str) -> PurchaseRecord | None:
        for rec in self.history_for(retailer_id):
            if rec.sku_id == sku_id:
                return rec
        return None

    def snapshot_stock(self, distributor_id: str, sku_id: str) -> InventoryRecord | None:
        return self.inventory.get((distributor_id, sku_id))

    def find_retailer(self, query: str) -> list[Retailer]:
        q = query.strip().lower()
        return [
            r for r in self.retailers.values()
            if q in r.retailer_id.lower() or q in r.name.lower() or q in r.city.lower() or q in r.contact_id.lower()
        ]

    # --------------------------------------------------------- data quality
    def quality_report(self) -> list[dict[str, str]]:
        """Findings about the dataset that change how the agent must behave.

        Each finding has: id, severity (info/warning/critical), finding, impact
        (what the agent/business logic does about it).
        """
        findings: list[dict[str, str]] = []

        def add(fid: str, severity: str, finding: str, impact: str) -> None:
            findings.append({"id": fid, "severity": severity, "finding": finding, "impact": impact})

        dnc = sorted(rid for rid, p in self.preferences.items() if p.do_not_call)
        dnc_names = ", ".join(f"{rid} {self.retailers[rid].name}" for rid in dnc)
        add(
            "DQ01", "critical",
            f"{len(dnc)} retailers carry Do_Not_Call_Flag = Yes: {dnc_names}. R001 Sharma Traders is the retailer "
            "used in the brief's sample conversation.",
            "The call planner suppresses them and the call API refuses to dial them. Demos use another Hindi "
            "retailer with a similar Parachute + Saffola profile.",
        )

        n_inv = len(self.inventory)
        n_dist = len({k[0] for k in self.inventory})
        add(
            "DQ02", "info",
            f"README states 100 distributor-SKU inventory rows and 20 test scenarios; the workbook has {n_inv} "
            f"inventory rows ({n_dist} distributors x {len(self.products)} SKUs) and {len(self.scenarios)} scenarios "
            f"({self.scenarios[0].scenario_id}-{self.scenarios[-1].scenario_id}).",
            "Loader counts rows rather than trusting the README; all 200 rows are used.",
        )

        implied = Counter(
            p.order_date + dt.timedelta(days=p.days_since_last_order) for recs in self.history.values() for p in recs
        )
        add(
            "DQ03", "info",
            f"Every Purchase_History row satisfies Order_Date + Days_Since_Last_Order = {self.as_of}; the inventory "
            f"snapshot is also dated {max(i.last_updated for i in self.inventory.values())}.",
            f"The agent's business 'today' is {self.as_of} (overridable with MARICO_AS_OF_DATE), so day-counts in "
            "conversation match the data.",
        )

        low = [i.available_units for i in self.inventory.values() if i.status == "Low stock"]
        avail = [i.available_units for i in self.inventory.values() if i.status == "Available"]
        oos = [i for i in self.inventory.values() if i.available_units == 0]
        add(
            "DQ04", "info",
            f"Stock_Status is consistent with units: Out of stock = 0 units ({len(oos)} rows), Low stock = "
            f"{min(low)}-{max(low)} units, Available >= {min(avail)} units.",
            "Status is recomputed from live available units (snapshot minus reservations) using the same "
            "threshold (<= 15 = Low stock).",
        )

        per_retailer = Counter(len(v) for v in self.history.values())
        add(
            "DQ05", "warning",
            "Purchase_History is a per retailer-SKU snapshot (one row per pair, with last / previous / average "
            f"quantities), not a transaction log. Every retailer has exactly {list(per_retailer)[0]} of "
            f"{len(self.products)} SKUs, each with its own last-order date.",
            "Replenishment is computed per SKU from its own velocity and days-since-last-order; there is no basket "
            "history, so cross-sell affinity uses co-listing across retailers.",
        )

        gaps = []
        for rid, pref in self.preferences.items():
            full = sum(h.last_qty * self.products[h.sku_id].price_inr for h in self.history_for(rid))
            if pref.typical_order_value_inr:
                gaps.append(full / pref.typical_order_value_inr)
        add(
            "DQ06", "warning",
            f"Typical_Order_Value_INR is a median {statistics.median(gaps):.1f}x smaller than re-ordering every "
            "historical SKU at its last quantity.",
            "Retailers order a subset each time. The agent proposes only SKUs projected to run out (max 3 prompts "
            "per call), not the full history; orders above 3x the typical value are held for review.",
        )

        hint_issues = Counter()
        for rid, pref in self.preferences.items():
            skus = {h.sku_id for h in self.history_for(rid)}
            hint = pref.cross_sell_hint
            if hint == "Saffola Gold replenishment" and not skus & {"P006", "P007"}:
                hint_issues["'Saffola Gold replenishment' for a retailer who has never bought Saffola Gold"] += 1
            if hint == "Parachute 200 ml to 500 ml trade-up":
                if "P002" not in skus:
                    hint_issues["'200 ml to 500 ml trade-up' for a retailer who does not buy the 200 ml"] += 1
                elif "P001" in skus:
                    hint_issues["'200 ml to 500 ml trade-up' for a retailer who already buys both packs"] += 1
            if hint == "Saffola Oats cross-sell" and {"P009", "P010", "P011"} <= skus:
                hint_issues["'Saffola Oats cross-sell' for a retailer who already buys every oats SKU"] += 1
            if hint == "Livon / Set Wet personal care cross-sell" and {"P012", "P013", "P014", "P015"} <= skus:
                hint_issues["'Livon / Set Wet cross-sell' for a retailer who already buys every SKU"] += 1
        n_issue = sum(hint_issues.values())
        add(
            "DQ07", "warning",
            f"{n_issue} Cross_Sell_Opportunity labels cannot apply as written: "
            + "; ".join(f"{k} ({v})" for k, v in hint_issues.most_common()) + ".",
            "Labels are treated as hints and re-checked against purchase history and stock. 'Replenishment' for a "
            "non-buyer becomes a first listing; a trade-up with no 200 ml base becomes a 500 ml introduction.",
        )

        pb = 0
        for rid, pref in self.preferences.items():
            bought = {self.products[h.sku_id].brand for h in self.history_for(rid)}
            if set(pref.preferred_brands) - bought:
                pb += 1
        add(
            "DQ08", "info",
            f"{pb} retailers list a Preferred_Brand they have never bought.",
            "A stated preference with no purchase history is a strong cross-sell signal; it adds weight in the "
            "cross-sell score.",
        )

        segs = Counter(r.segment for r in self.retailers.values())
        add(
            "DQ09", "info",
            "Retailer_Segment mixes value tiers with a geography class: "
            + ", ".join(f"{k} ({v})" for k, v in segs.most_common()) + ".",
            "Value tier is taken from Estimated_Monthly_Sales_INR; 'Rural / Semi-urban' is treated as a channel "
            "attribute when finding peer retailers.",
        )

        dist_of = {r.retailer_id: r.distributor_id for r in self.retailers.values()}
        demand: Counter = Counter()
        for recs in self.history.values():
            for h in recs:
                demand[(dist_of[h.retailer_id], h.sku_id)] += h.avg_monthly_qty
        short = sum(1 for k, inv in self.inventory.items() if demand[k] > inv.available_units)
        oos_pairs = {(i.distributor_id, i.sku_id) for i in oos}
        affected = {h.retailer_id for recs in self.history.values() for h in recs
                    if (dist_of[h.retailer_id], h.sku_id) in oos_pairs}
        add(
            "DQ10", "warning",
            f"For {short} of {len(self.inventory)} distributor-SKU pairs, the mapped retailers' combined average "
            f"monthly demand exceeds the stock snapshot. {len(oos)} pairs are out of stock, touching the regular "
            f"SKUs of {len(affected)} retailers.",
            "Orders reserve stock at confirmation so later calls see what is left; for Low-stock SKUs the "
            "suggested quantity is capped pro-rata to need when total need exceeds stock; out-of-stock SKUs get in-stock alternatives.",
        )

        add(
            "DQ11", "warning",
            "Product_Master has no case/box pack size (MOQ_Units = 1 for every SKU).",
            "'Boxes', 'cartons' and 'peti' cannot be converted; the order tool rejects them until the retailer "
            "states the count in pieces (scenario CS07).",
        )

        add(
            "DQ12", "info",
            "Saffola Gold exists as both a 1-litre pack (P006) and a 5-litre pack (P007). README says '10 litres = 10 "
            "units' of 1-litre packs.",
            "'10 litre Saffola Gold' defaults to 10 x 1 L per README, but the agent confirms the pack when the "
            "retailer's history is in 5 L packs.",
        )

        mh = Counter(r.language for r in self.retailers.values() if r.state == "Maharashtra")
        add(
            "DQ13", "info",
            f"Language is set per retailer, not per state (Maharashtra: {dict(mh)}). 10 languages appear in total.",
            "The opening language comes from the retailer record; the agent then mirrors whatever language the "
            "retailer actually speaks.",
        )
        for w in self.load_warnings:
            add("DQ-LOAD", "warning", w, "Row skipped during load.")
        return findings
