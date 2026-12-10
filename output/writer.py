"""Order, event and call-summary records (design 13) as JSON files, plus CSV/JSONL roll-ups."""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import config
from data.loader import Data


class StockBook:
    """Live stock: the snapshot minus units in orders confirmed during this run (E5)."""

    def __init__(self, data: Data):
        self.data = data
        self.reserved: Counter = Counter()
        self.override: dict[tuple[str, str], int] = {}     # tests and demos can change stock mid-call

    def available(self, rid: str, sku: str) -> int:
        key = (self.data.retailers[rid].distributor, sku)
        base = self.override.get(key, self.data.inventory.get(key, 0))
        return max(0, base - self.reserved[key])

    def reserve(self, rid: str, lines: list[dict]) -> None:
        d = self.data.retailers[rid].distributor
        for ln in lines:
            self.reserved[(d, ln["sku_id"])] += ln["qty_units"]


class Writer:
    def __init__(self, base: Path | None = None):
        self.base = Path(base or config.RUNS_DIR)
        for sub in ("orders", "events", "calls"):
            (self.base / sub).mkdir(parents=True, exist_ok=True)

    def _next_id(self, prefix: str, sub: str, day: str) -> str:
        n = len(list((self.base / sub).glob(f"{prefix}-{day}-*.json"))) + 1
        return f"{prefix}-{day}-{n:04d}"

    def next_call_id(self, rid: str, day: str) -> str:
        n = len([p for p in (self.base / "calls").glob(f"CALL-{day}-{rid}-*.json")
                 if not p.name.endswith(".transcript.json")]) + 1
        return f"CALL-{day}-{rid}-{n:02d}"

    def write_order(self, order: dict, day: str) -> dict:
        order["order_id"] = self._next_id("ORD", "orders", day)
        (self.base / "orders" / f"{order['order_id']}.json").write_text(json.dumps(order, ensure_ascii=False, indent=2))
        csv_path = self.base / "orders.csv"
        new = not csv_path.exists()
        with csv_path.open("a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["order_id", "call_id", "retailer_id", "distributor_id", "sku_id", "product", "pack_size",
                            "qty_units", "unit_price_inr", "line_value_inr", "source", "order_value_inr",
                            "confirmation_status", "created_at"])
            for ln in order["lines"]:
                w.writerow([order["order_id"], order["call_id"], order["retailer_id"], order["distributor_id"],
                            ln["sku_id"], ln["product"], ln["pack_size"], ln["qty_units"], ln["unit_price_inr"],
                            ln["line_value_inr"], ln["source"], order["order_value_inr"],
                            order["confirmation_status"], order["created_at"]])
        return order

    def write_event(self, event: dict, day: str) -> dict:
        event["event_id"] = self._next_id("EVT", "events", day)
        (self.base / "events" / f"{event['event_id']}.json").write_text(json.dumps(event, ensure_ascii=False, indent=2))
        with (self.base / "events.jsonl").open("a") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def write_call(self, summary: dict, transcript: list[dict]) -> None:
        cid = summary["call_id"]
        (self.base / "calls" / f"{cid}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
        (self.base / "calls" / f"{cid}.transcript.json").write_text(json.dumps(transcript, ensure_ascii=False, indent=2))

    def set_dnc(self, rid: str, when: datetime) -> None:
        path = self.base / "dnc_updates.json"
        cur = json.loads(path.read_text()) if path.exists() else {}
        cur[rid] = when.isoformat()
        path.write_text(json.dumps(cur, indent=2))
