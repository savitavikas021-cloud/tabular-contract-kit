"""Local SQLite analytics demo: validate, load typed staging, check, report."""
from __future__ import annotations

import argparse
from contextlib import closing
import csv
import json
import sqlite3
from decimal import Decimal, DecimalException, localcontext
from pathlib import Path
import sys

# Supports execution from the repository root without installation.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tabular_contract import load_contract, validate_csv  # noqa: E402


def pipeline(orders: Path, products: Path, database: Path | str = ":memory:") -> dict:
    report = validate_csv(orders, load_contract(ROOT / "examples/orders.contract.json"))
    if report["status"] != "pass":
        return {"status": "fail", "stage": "csv_contract", "report": report}
    # Avoid an implicit SQLite overwrite/mutation of prior deliverables.
    if database != ":memory:" and Path(database).exists():
        return {"status": "fail", "stage": "database_exists"}
    # Load and check in memory first so failed checks never leave an output DB.
    db = sqlite3.connect(":memory:")
    try:
        db.execute("""CREATE TABLE fact_order (
            order_id TEXT NOT NULL, line_id INTEGER NOT NULL, order_date TEXT NOT NULL,
            product_id TEXT NOT NULL, quantity INTEGER NOT NULL, unit_price_cents INTEGER NOT NULL,
            region TEXT NOT NULL, is_returned INTEGER NOT NULL,
            PRIMARY KEY (order_id, line_id))""")
        db.execute("CREATE TABLE dim_product (product_id TEXT, category TEXT)")
        with products.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            if reader.fieldnames != ["product_id", "category"]:
                return {"status": "fail", "stage": "product_header"}
            for row in reader:
                if None in row or None in row.values() or not row["category"].strip():
                    return {"status": "fail", "stage": "product_row"}
                db.execute("INSERT INTO dim_product VALUES (?, ?)", (row["product_id"], row["category"]))
        with orders.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file, strict=True):
                # Exact integer cents. Reject fractional cents instead of rounding silently.
                value = Decimal(row["unit_price_eur"])
                # Scale with sufficient precision to avoid rounding long decimals.
                # Values are contract-limited to 1 million euros per unit.
                with localcontext() as context:
                    context.prec = max(28, len(value.as_tuple().digits) + 2)
                    cents = value * 100
                if cents != cents.to_integral_value():
                    return {"status": "fail", "stage": "fractional_cents"}
                db.execute("INSERT INTO fact_order VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                    row["order_id"], int(row["line_id"]), row["order_date"], row["product_id"],
                    int(row["quantity"]), int(cents), row["region"], row["is_returned"] == "true"
                ))
        db.executescript((ROOT / "sql/quality_checks.sql").read_text())
        checks = [dict(zip(("rule", "violations"), result)) for result in db.execute("SELECT * FROM data_quality")]
        if any(c["violations"] for c in checks):
            return {"status": "fail", "stage": "sql_checks", "checks": checks}
        totals = [
            dict(zip(("region", "net_revenue_cents"), row))
            for row in db.execute("""SELECT region,
                SUM(CASE WHEN is_returned = 1 THEN -line_revenue_cents ELSE line_revenue_cents END)
                FROM reporting_orders GROUP BY region ORDER BY region""")
        ]
        if database != ":memory:":
            # Exclusively reserve the destination; never overwrite another file.
            destination = Path(database)
            try:
                with destination.open("xb"):
                    pass
            except FileExistsError:
                return {"status": "fail", "stage": "database_exists"}
            try:
                with closing(sqlite3.connect(destination)) as target:
                    db.backup(target)
            except Exception:
                destination.unlink(missing_ok=True)
                raise
        return {"status": "pass", "stage": "done", "checks": checks, "totals": totals}
    except (OSError, UnicodeError, csv.Error, sqlite3.Error, OverflowError, DecimalException):
        return {"status": "fail", "stage": "pipeline_input_or_sql_error"}
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orders", type=Path, default=ROOT / "examples/orders_valid.csv")
    parser.add_argument("--products", type=Path, default=ROOT / "examples/products.csv")
    parser.add_argument("--database", type=Path, help="Optional new SQLite file (never overwritten)")
    args = parser.parse_args()
    result = pipeline(args.orders, args.products, args.database or ":memory:")
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["status"] == "pass" else 1)
