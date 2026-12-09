"""Wires the domain services together once per process."""
from __future__ import annotations

from dataclasses import dataclass

from .catalog import Catalog
from .config import Settings, load_settings
from .data_store import DataStore
from .inventory import InventoryService
from .oms import DistributorOMS
from .ops_store import OpsStore
from .planner import CallPlanner
from .recommender import Recommender


@dataclass
class Services:
    settings: Settings
    store: DataStore
    ops: OpsStore
    inventory: InventoryService
    recommender: Recommender
    catalog: Catalog
    planner: CallPlanner
    oms: DistributorOMS


def build_services(settings: Settings | None = None) -> Services:
    settings = settings or load_settings()
    store = DataStore.load(settings.data_path, settings.as_of_date)
    ops = OpsStore(settings.db_path)
    inventory = InventoryService(store, ops, settings.low_stock_threshold)
    recommender = Recommender(store, settings.delivery_lead_days, settings.low_stock_threshold)
    catalog = Catalog(store)
    planner = CallPlanner(store, inventory, recommender, ops, settings.concurrent_lines, settings.avg_call_minutes)
    oms = DistributorOMS(settings.outputs_dir / "oms_inbox")
    return Services(settings, store, ops, inventory, recommender, catalog, planner, oms)
