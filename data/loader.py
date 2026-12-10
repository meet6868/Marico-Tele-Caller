"""Load the synthetic Excel pack, validate the facts the design relies on (5.1), and expose plain dicts.

The runtime uses in-memory dicts. A SQLite copy is written to data/marico.db for inspection.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

import config

SHEETS = ["Retailer_Master", "Product_Master", "Purchase_History", "Distributor_Inventory", "Retailer_Preferences"]


@dataclass
class Product:
    sku: str
    brand: str
    name: str
    pack: str            # "500 ml", "1 litre", "40 g"
    category: str
    mrp: int
    price: int           # distributor billing price
    unit: str            # piece, 1-litre pack, 5-litre pack, sachet
    moq: int

    @property
    def label(self) -> str:
        return f"{self.name} {self.pack}"

    @property
    def pack_amount(self) -> tuple[float, str]:
        """(amount, base unit) with base units ml or g: '1 litre' -> (1000, 'ml')."""
        num, unit = self.pack.split()
        num = float(num)
        if unit.startswith("litre"):
            return num * 1000, "ml"
        if unit == "kg":
            return num * 1000, "g"
        return num, unit


@dataclass
class HistoryRow:
    sku: str
    last_qty: int
    prev_qty: int
    avg_monthly: int
    days_since: int
    order_date: str


@dataclass
class Retailer:
    rid: str
    name: str
    city: str
    state: str
    language: str
    outlet_type: str
    segment: str
    distributor: str
    contact: str
    monthly_sales: int
    window: str
    brands: list[str]
    frequency_days: int
    typical_order_value: int
    cross_sell_tag: str
    dnc: bool
    history: dict[str, HistoryRow] = field(default_factory=dict)


@dataclass
class Data:
    retailers: dict[str, Retailer]
    products: dict[str, Product]
    inventory: dict[tuple[str, str], int]        # (distributor, sku) -> available units
    scenarios: list[dict]

    def stock(self, rid: str, sku: str) -> int:
        return self.inventory.get((self.retailers[rid].distributor, sku), 0)


def load(xlsx: Path = config.XLSX, write_db: bool = False) -> Data:
    x = pd.read_excel(xlsx, sheet_name=None)
    products = {
        r.SKU_ID: Product(r.SKU_ID, r.Brand, r.Product_Name, str(r.Pack_Size), r.Category, int(r.MRP_INR),
                          int(r.Distributor_Billing_Price_INR), r.Selling_Unit, int(r.MOQ_Units))
        for r in x["Product_Master"].itertuples()
    }
    prefs = {r.Retailer_ID: r for r in x["Retailer_Preferences"].itertuples()}
    retailers = {}
    for r in x["Retailer_Master"].itertuples():
        p = prefs[r.Retailer_ID]
        retailers[r.Retailer_ID] = Retailer(
            rid=r.Retailer_ID, name=r.Retailer_Name, city=r.City, state=r.State, language=r.Preferred_Language,
            outlet_type=r.Outlet_Type, segment=r.Retailer_Segment, distributor=r.Distributor_ID,
            contact=r.Synthetic_Contact_ID, monthly_sales=int(r.Estimated_Monthly_Sales_INR),
            window=p.Preferred_Calling_Window, brands=[b.strip() for b in str(p.Preferred_Brands).split(",")],
            frequency_days=int(p.Purchase_Frequency_Days), typical_order_value=int(p.Typical_Order_Value_INR),
            cross_sell_tag=p.Cross_Sell_Opportunity, dnc=str(p.Do_Not_Call_Flag).strip() == "Yes",
        )
    for r in x["Purchase_History"].itertuples():
        retailers[r.Retailer_ID].history[r.SKU_ID] = HistoryRow(
            r.SKU_ID, int(r.Last_Order_Quantity_Units), int(r.Previous_Order_Quantity_Units),
            int(r.Average_Monthly_Quantity_Units), int(r.Days_Since_Last_Order), str(r.Order_Date)[:10])
    inventory = {(r.Distributor_ID, r.SKU_ID): int(r.Available_Stock_Units) for r in x["Distributor_Inventory"].itertuples()}
    data = Data(retailers, products, inventory, x["Call_Scenarios"].to_dict("records"))
    validate(data, x)
    if write_db:
        config.DB_PATH.parent.mkdir(exist_ok=True)
        with sqlite3.connect(config.DB_PATH) as con:
            for name in SHEETS + ["Call_Scenarios"]:
                x[name].to_sql(name, con, if_exists="replace", index=False)
    return data


def validate(data: Data, x: dict) -> None:
    """Fail loudly if a fact the design relies on (5.1) does not hold."""
    assert len(data.retailers) == 100 and len(data.products) == 20
    assert {r for r, v in data.retailers.items() if v.dnc} == {"R001", "R025", "R082"}
    for p in data.products.values():
        assert p.price * 5 == p.mrp * 4, f"billing != 80% MRP for {p.sku}"
        assert p.moq == 1
    assert all(len(r.history) == 10 for r in data.retailers.values())
    inv = x["Distributor_Inventory"]
    assert len(inv) == 200
    for r in inv.itertuples():
        s = r.Available_Stock_Units
        expected = "Out of stock" if s == 0 else "Low stock" if s <= 15 else "Available"
        assert r.Stock_Status == expected, f"status rule broken at {r.Distributor_ID}/{r.SKU_ID}"
    ph = x["Purchase_History"]
    days = (pd.Timestamp(config.SIM_DATE) - pd.to_datetime(ph.Order_Date)).dt.days
    assert (days == ph.Days_Since_Last_Order).all(), "Days_Since_Last_Order not counted from SIM_DATE"


_cache: Data | None = None


def get() -> Data:
    global _cache
    if _cache is None:
        _cache = load()
    return _cache
