"""Live distributor stock = workbook snapshot minus units reserved by confirmed orders."""
from __future__ import annotations

from dataclasses import dataclass

from .data_store import DataStore
from .ops_store import OpsStore


@dataclass(frozen=True)
class StockView:
    distributor_id: str
    sku_id: str
    snapshot_units: int
    reserved_units: int
    available_units: int
    status: str
    snapshot_date: str

    def as_dict(self) -> dict:
        return {
            "sku_id": self.sku_id,
            "available_units": self.available_units,
            "status": self.status,
            "snapshot_units": self.snapshot_units,
            "reserved_by_confirmed_orders": self.reserved_units,
            "snapshot_date": self.snapshot_date,
        }


class InventoryService:
    def __init__(self, store: DataStore, ops: OpsStore, low_threshold: int = 15):
        self.store = store
        self.ops = ops
        self.low_threshold = low_threshold

    def status_for(self, units: int) -> str:
        if units <= 0:
            return "Out of stock"
        if units <= self.low_threshold:
            return "Low stock"
        return "Available"

    def stock(self, distributor_id: str, sku_id: str) -> StockView:
        snap = self.store.snapshot_stock(distributor_id, sku_id)
        snapshot_units = snap.available_units if snap else 0
        reserved = self.ops.reserved_units(distributor_id, sku_id)
        available = max(0, snapshot_units - reserved)
        return StockView(
            distributor_id=distributor_id,
            sku_id=sku_id,
            snapshot_units=snapshot_units,
            reserved_units=reserved,
            available_units=available,
            status=self.status_for(available),
            snapshot_date=snap.last_updated.isoformat() if snap else "n/a",
        )

    def stock_map(self, distributor_id: str) -> dict[str, StockView]:
        return {sku: self.stock(distributor_id, sku) for sku in self.store.products}
