from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tabular_contract import ContractError, load_contract, validate_csv

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
CONTRACT = EXAMPLES / "orders.contract.json"


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.spec = load_contract(CONTRACT)
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)

    def report(self, text: str, **kwargs):
        path = self.dir / "input.csv"
        path.write_text(text, encoding="utf-8")
        return validate_csv(path, self.spec, **kwargs)

    def change_contract(self, update):
        spec = json.loads(CONTRACT.read_text())
        update(spec)
        path = self.dir / "contract.json"
        path.write_text(json.dumps(spec))
        return load_contract(path)

    def test_valid(self):
        report = validate_csv(EXAMPLES / "orders_valid.csv", self.spec)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["rows_checked"], 5)
        self.assertEqual(report["error_count"], 0)

    def test_invalid_is_counted_and_value_free(self):
        report = validate_csv(EXAMPLES / "orders_invalid.csv", self.spec)
        self.assertEqual(report["status"], "fail")
        self.assertEqual(report["rows_checked"], 6)
        self.assertEqual(report["rows_with_errors"], 5)
        self.assertEqual(report["error_count"], 8)
        text = json.dumps(report)
        for value in ("SKU-999", "2026-02-30", "ORD-0001", "East"):
            self.assertNotIn(value, text)
        self.assertIn("duplicate_key", text)
        self.assertIn("row_width", text)

    def test_bounded_samples_preserve_totals(self):
        report = validate_csv(EXAMPLES / "orders_invalid.csv", self.spec, sample_limit=2)
        self.assertEqual(report["error_count"], 8)
        self.assertEqual(len(report["samples"]), 2)
        self.assertTrue(report["samples_truncated"])

    def test_missing_and_duplicate_headers_are_fatal(self):
        report = self.report("order_id,order_id\nORD-0001,ORD-0002\n")
        self.assertFalse(report["complete"])
        self.assertEqual(report["rows_checked"], 0)
        self.assertEqual(report["status"], "fail")
        self.assertIn("duplicate_header", {c["rule"] for c in report["checks"]})

    def test_unknown_header_name_not_disclosed(self):
        text = (EXAMPLES / "orders_valid.csv").read_text().splitlines()[0]
        report = self.report(text + ",personal@example.test\n")
        self.assertFalse(report["complete"])
        self.assertNotIn("personal@example.test", json.dumps(report))

    def test_empty_header_and_min_rows(self):
        self.assertFalse(self.report("")["complete"])
        header = (EXAMPLES / "orders_valid.csv").read_text().splitlines()[0]
        report = self.report(header + "\n")
        self.assertTrue(report["complete"])
        self.assertEqual(report["checks"], [{"rule": "min_rows", "column": None, "count": 1}])

    def test_bom_and_reordered_header(self):
        header, row = (EXAMPLES / "orders_valid.csv").read_text().splitlines()[:2]
        order = list(reversed(range(8)))
        text = "\ufeff" + ",".join(header.split(",")[i] for i in order) + "\n"
        text += ",".join(row.split(",")[i] for i in order) + "\n"
        self.assertEqual(self.report(text)["status"], "pass")

    def test_invalid_csv_stops(self):
        header = (EXAMPLES / "orders_valid.csv").read_text().splitlines()[0]
        report = self.report(header + '\n"unfinished\n')
        self.assertFalse(report["complete"])
        self.assertEqual(report["checks"][0]["rule"], "csv_parse")

    def test_non_numeric_and_non_iso_fields(self):
        header = (EXAMPLES / "orders_valid.csv").read_text().splitlines()[0]
        row = "ORD-0001,1,20261001,SKU-101,2.0,Infinity,North,TRUE"
        report = self.report(header + "\n" + row + "\n")
        self.assertEqual(report["error_count"], 4)

    def test_optional_cell_and_extra_columns(self):
        self.spec = self.change_contract(lambda s: (s.update({"allow_extra_columns": True}), s["columns"]["region"].update({"required": False})))
        header = (EXAMPLES / "orders_valid.csv").read_text().splitlines()[0]
        row = "ORD-0001,1,2026-10-01,SKU-101,2,12.5,,false"
        self.assertEqual(self.report(header + ",anything\n" + row + ",example\n")["status"], "pass")

    def test_normalised_composite_duplicate_key(self):
        header = (EXAMPLES / "orders_valid.csv").read_text().splitlines()[0]
        row1 = "ORD-0001,1,2026-10-01,SKU-101,2,12.5,North,false"
        row2 = row1.replace(",1,", ",01,", 1)
        report = self.report(header + "\n" + row1 + "\n" + row2 + "\n")
        self.assertEqual(report["error_count"], 1)
        self.assertEqual(report["checks"][0]["rule"], "duplicate_key")

    def test_bad_contracts_fail_closed(self):
        changes = [
            lambda s: s.update({"min_rows": True}),
            lambda s: s.update({"typo": 1}),
            lambda s: s.update({"primary_key": ["nope"]}),
            lambda s: s["columns"]["quantity"].update({"max": -1}),
            lambda s: s["columns"]["quantity"].update({"minimum": 1}),
            lambda s: s["columns"]["order_id"].update({"pattern": "["}),
            lambda s: s["columns"]["line_id"].update({"required": False}),
            lambda s: s["columns"]["quantity"].update({"type": []}),
        ]
        for change in changes:
            with self.subTest(change=change):
                with self.assertRaises(ContractError):
                    self.change_contract(change)

    def test_duplicate_json_keys(self):
        path = self.dir / "contract.json"
        path.write_text('{"name": "a", "name": "b"}')
        with self.assertRaises(ContractError):
            load_contract(path)


class CliTests(unittest.TestCase):
    def invoke(self, csv_file, *args):
        return subprocess.run(
            [sys.executable, "-m", "tabular_contract", str(csv_file), "--contract", str(CONTRACT), *args],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )

    def test_exit_code_pass_fail_and_json(self):
        passed = self.invoke(EXAMPLES / "orders_valid.csv")
        self.assertEqual(passed.returncode, 0)
        self.assertEqual(json.loads(passed.stdout)["status"], "pass")
        failed = self.invoke(EXAMPLES / "orders_invalid.csv")
        self.assertEqual(failed.returncode, 1)
        self.assertEqual(json.loads(failed.stdout)["status"], "fail")

    def test_report_and_input_protection(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "nested" / "report.json"
            result = self.invoke(EXAMPLES / "orders_valid.csv", "--report", str(report))
            self.assertEqual(result.returncode, 0)
            self.assertEqual(json.loads(report.read_text())["status"], "pass")
        original = (EXAMPLES / "orders_valid.csv").read_bytes()
        result = self.invoke(EXAMPLES / "orders_valid.csv", "--report", str(EXAMPLES / "orders_valid.csv"))
        self.assertEqual(result.returncode, 2)
        self.assertEqual((EXAMPLES / "orders_valid.csv").read_bytes(), original)

    def test_configuration_error(self):
        result = self.invoke(EXAMPLES / "orders_valid.csv", "--contract", "not_found.json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
