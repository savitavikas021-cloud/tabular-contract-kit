import sqlite3
import tempfile
import unittest
from pathlib import Path

from examples.run_sql_pipeline import pipeline

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)

    def test_pass_and_totals(self):
        result = pipeline(EX / "orders_valid.csv", EX / "products.csv")
        self.assertEqual(result["status"], "pass")
        self.assertTrue(all(c["violations"] == 0 for c in result["checks"]))
        self.assertEqual(result["totals"], [
            {"region": "North", "net_revenue_cents": 3300},
            {"region": "South", "net_revenue_cents": 6250},
            {"region": "West", "net_revenue_cents": -797},
        ])

    def test_gate_stops_invalid_contract(self):
        path = self.dir / "analytics.sqlite"
        result = pipeline(EX / "orders_invalid.csv", EX / "products.csv", path)
        self.assertEqual(result["stage"], "csv_contract")
        self.assertFalse(path.exists())

    def test_relational_orphans(self):
        orders = self.dir / "orders.csv"
        orders.write_text((EX / "orders_valid.csv").read_text().replace("SKU-103", "SKU-999"))
        result = pipeline(orders, EX / "products.csv", self.dir / "analytics.sqlite")
        self.assertEqual(result["stage"], "sql_checks")
        self.assertIn({"rule": "unmatched_product", "violations": 1}, result["checks"])
        self.assertFalse((self.dir / "analytics.sqlite").exists())

    def test_duplicate_dimension(self):
        products = self.dir / "products.csv"
        products.write_text((EX / "products.csv").read_text() + "SKU-101,Duplicate\n")
        result = pipeline(EX / "orders_valid.csv", products)
        self.assertEqual(result["stage"], "sql_checks")
        self.assertIn({"rule": "duplicate_product_key", "violations": 1}, result["checks"])

    def test_persistent_output_and_no_overwrite(self):
        destination = self.dir / "analytics.sqlite"
        result = pipeline(EX / "orders_valid.csv", EX / "products.csv", destination)
        self.assertEqual(result["status"], "pass")
        with sqlite3.connect(destination) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM reporting_orders").fetchone()[0], 5)
        original = destination.read_bytes()
        self.assertEqual(pipeline(EX / "orders_valid.csv", EX / "products.csv", destination)["stage"], "database_exists")
        self.assertEqual(destination.read_bytes(), original)

    def test_fractional_cents_rejected(self):
        path = self.dir / "orders.csv"
        path.write_text((EX / "orders_valid.csv").read_text().replace("12.50", "12.501"))
        result = pipeline(path, EX / "products.csv")
        self.assertEqual(result["stage"], "fractional_cents")


if __name__ == "__main__":
    unittest.main()
