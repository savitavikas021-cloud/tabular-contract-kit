# Power BI integration example (source only)

These are readable Power Query M and DAX examples, **not** a PBIX file. Power BI Desktop and Service refresh were not available during verification; the Python report and SQLite checks were actually run.

## Build a quality monitor

1. Run the CLI from the repository root:

   ```bash
   python -m tabular_contract examples/orders_invalid.csv --contract examples/orders.contract.json --report outputs/invalid_report.json
   python -m tabular_contract examples/orders_valid.csv --contract examples/orders.contract.json --report outputs/valid_report.json
   ```

   The invalid run is expected to return status code 1. In a real refresh job, stop on any nonzero code.

2. Open a new Power BI Desktop file, go to **Transform Data → Manage Parameters**, and create the text parameters:
   - `ReportPath`: full local path to `outputs/invalid_report.json` for the quality monitor only.
   - `SnapshotPath`: full local path to the exact validated CSV, if importing the Orders query.
3. Create two blank Power Query queries named `QualityStatus` and `QualityChecks`. Paste the corresponding `.pq` contents using the Advanced Editor. The table with one status row remains disconnected from the error table.
4. Close & Apply. Add cards for Validation Status, Rows Checked, Rows With Errors and Validation Error Count; add a clustered bar chart with `QualityChecks[rule]` versus `SUM(QualityChecks[count])`. Add a column-level table with rule/column/count to locate failures. Create the first four measures in `Measures.dax` one at a time.
5. The synthetic invalid file should show six data records, five affected records, and eight rule violations. The failing records have no real customer data.

## Load only validated data

For the version 0.2 snapshot workflow, create and verify a local run directory:

```bash
python -m tabular_contract snapshot examples/orders_valid.csv --contract examples/orders.contract.json --bundle outputs/run-001
python -m tabular_contract verify outputs/run-001
```

Then set `ReportPath` to `outputs/run-001/report.json` and `SnapshotPath` to `outputs/run-001/snapshot.csv` (absolute paths) instead of the original files. The orchestrator must stop on any nonzero exit from either command and prevent writes to the run directory before consumption. The Power Query source does not independently verify the SHA-256 manifest.

For the original CLI workflow:

For a separate analytics report, switch to the valid report and use its matching `examples/orders_valid.csv` as `SnapshotPath`. Create a query named `Orders` from `Orders.pq`. Then add the revenue measure in `Measures.dax`, format it as EUR and optionally show it by region.

Expected totals per region from the CLI/SQL-tested sample: North €33.00, South €62.50, West −€7.97. Their sum is **€87.53**. Prices represent synthetic unit prices with returns treated as negative. The CSV schema allows decimal prices; the SQLite demo requires exact cents and rejects fractional cents. For consistency use the included two-decimal sample. For real financial data, specify rounding and currency conventions explicitly.

A contract pass alone is not a referential-integrity guarantee. For a relational model, also run the supplied SQLite example (or equivalent SQL checks in your own system) before loading a trusted fact view. This demo does not connect to a real SQL server.

## Important deployment limitations

- The CLI and Power Query source must refer to the **same immutable input snapshot**. A stale report, or changing the CSV after validation, defeats the guard.
- File-based queries need correct privacy settings and an available gateway for scheduled Power BI Service refresh. This is not a hosted service, and no gateway/credentials are included.
- In production, run validation in a pipeline, stop on failures, record artifacts under a run ID, and expose only a passed snapshot to the BI refresh. Do not rely on an M expression alone as a security or compliance control.
