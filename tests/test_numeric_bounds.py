"""Regression cases for numeric limits in JSON contracts."""
import tempfile
import unittest
from pathlib import Path

from tabular_contract import ContractError, load_contract, validate_csv


class NumericBoundsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.contract = Path(tmp.name) / "spec.json"
        self.data = Path(tmp.name) / "prices.csv"

    def test_exact_decimal_minimum(self):
        self.contract.write_text(
            '{"name":"prices","columns":{"price":{"type":"number","min":0.10000000000000001}}}'
        )
        self.data.write_text("price\n0.1\n0.10000000000000001\n")
        report = validate_csv(self.data, load_contract(self.contract))
        self.assertEqual(report["rows_with_errors"], 1)
        self.assertEqual(report["checks"], [{"rule": "min", "column": "price", "count": 1}])

    def test_close_reversed_bounds_are_invalid(self):
        self.contract.write_text(
            '{"name":"prices","columns":{"price":{"type":"number","min":0.10000000000000001,"max":0.1}}}'
        )
        with self.assertRaises(ContractError):
            load_contract(self.contract)
