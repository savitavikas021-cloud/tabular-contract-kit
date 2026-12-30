# Tabular Contract Kit

A small, dependency-free **Python data-quality gate for CSV analytics pipelines**, with an independent **SQLite SQL** relational validation example and **Power BI** integration source.

CSV extracts can appear to load successfully while violating assumptions made by business intelligence reports: a duplicate key can inflate a total, a new status can disappear in a filter, or an invalid date can fail a refresh. This kit validates the schema and expected data before a downstream refresh.

> **Initial release (v0.1.0).** Designed with AI assistance as a portfolio seed; synthetic data only. It is a new project with no verified third-party adoption or production maintenance history. Review source, tests and limitations before relying on it.

## Architecture

```text
         JSON contract
              |
              v
 CSV ----> Python validation --------> value-free JSON diagnostics
              |                                    |
         exit code 0                           Quality monitor
              |                                  Power BI
              v
      typed SQLite staging
              |
         SQL key checks ---------> fail if duplicate dimension/orphan
              |
              v
        reporting_orders
```

## Quick start (Python 3.10+)

No package installation is necessary. Run these from the repository root.

```bash
python -m tabular_contract examples/orders_valid.csv --contract examples/orders.contract.json
python -m tabular_contract examples/orders_invalid.csv --contract examples/orders.contract.json --sample-limit 3 --report outputs/invalid_report.json
python examples/run_sql_pipeline.py --database outputs/analytics.sqlite
```

Run the first two commands before the third so the `outputs/` folder exists. The valid example has five data records and no errors. The invalid example has six records, five erroneous records, and eight violations; exit status 1 is expected. The SQL demo checks product keys and referential integrity, then prints a regional revenue summary and optionally persists a new SQLite database (never overwrites one). Running without `--database` keeps the database in memory.

Use `python -m unittest discover -s tests -v` to run the test suite. Optional installation in a virtual environment is possible via `python -m pip install .`, when setuptools is available. The validation runtime itself uses only the Python standard library.

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | All checks passed |
| 1 | Validation failed, unreadable CSV, or a fatal CSV/header error |
| 2 | Invalid contract, CLI usage, or report write error |

A nonzero code should stop the analytics refresh. Do not load incomplete reports as evidence of good quality.

## Configure a contract

```json
{
  "name": "customer_orders_v1",
  "min_rows": 1,
  "allow_extra_columns": false,
  "primary_key": ["order_id"],
  "columns": {
    "order_id": {"type": "string", "required": true, "pattern": "ORD-[0-9]{4}"},
    "amount": {"type": "number", "required": true, "min": 0, "max": "10000.00"},
    "status": {"type": "string", "required": true, "enum": ["open", "closed"]},
    "order_date": {"type": "date", "required": true}
  }
}
```

| Feature | Behaviour |
| --- | --- |
| Header | Every declared column must exist once, including optional-value columns; order is flexible. Extra columns are rejected by default. Names are case-sensitive. |
| Required | Empty and whitespace-only cells fail when required. Nonempty values are not automatically trimmed or normalised by the validator. |
| Types | String, integer, finite decimal number, calendar date (`YYYY-MM-DD`), Boolean (`true` or `false`). Thousands separators and locale-specific decimals are not accepted. |
| Bounds | Inclusive min/max for integer or number fields; use strings for exact decimal bounds. |
| Enum | Nonempty string list; values are parsed according to column type, then compared. |
| Pattern | Full regular-expression match for string columns. |
| Key | Required composite-key columns; duplicated keys are reported on second and subsequent records. Numeric keys use parsed numbers. |
| Min rows | Minimum count of data records (including invalid records); all other checks must also pass. |

An invalid contract is rejected instead of silently ignoring misspelled rules. It is a small documented format, not a JSON Schema implementation.

### Report semantics

The JSON report has a version, contract name, pass/fail, completion flag, record and failure counts, grouped violations by rule/column, and bounded samples containing rule, column and **data-record number** (1-based, excluding the header). Because quoted CSV values may span multiple physical lines, the sample records aren't necessarily physical line numbers. No input cell values, unexpected header names or file paths are written to the report. Known column names and the configured contract name are included; do not make those sensitive.

`error_count` counts all violations, not distinct rows. `rows_with_errors` counts affected parsed data records; fatal file/header errors and dataset minimum-row failures can produce errors without an affected data record. `complete: false` means a structural or read error stopped validation. Samples can be truncated without truncating aggregate counts. Use `--sample-limit 0` for aggregate-only reporting.

`--report` writes a complete report atomically (replace an existing report if specified); the CLI rejects a report destination identical to its input or contract. The source CSV is opened read-only. Report paths and contract rules should still be treated as trusted configuration.

## SQL and BI example

The SQLite script first runs the Python contract. On pass it stages the included order and product CSVs, validates uniqueness of dimension keys and detects facts with no matching dimension entry, then creates a semantic reporting view. It stores integer cents to avoid silent binary-float errors in the included currency example, rejecting fractional cents. It demonstrates how Python file checks and SQL relational checks complement each other.

Expected regional totals for the **synthetic** input:

| Region | Net revenue (EUR) |
| --- | ---: |
| North | 33.00 |
| South | 62.50 |
| West | -7.97 |
| **Total** | **87.53** |

For a Power BI quality monitor and optional validated CSV import, see [powerbi/README.md](powerbi/README.md). M and DAX source are included rather than claiming a tested PBIX or Service deployment.

Example files are completely fictional, unrelated to any employer. There are no company data, customer names, credentials, or proprietary data structures.

## Scope and limitations

- Standard comma-separated UTF-8 CSV only (UTF-8 BOM accepted). It is not a general database profiler, schema registry, or enterprise ETL framework.
- Rows are parsed incrementally; exact duplicate detection retains distinct key tuples in memory. Large datasets may need database-side key checks or disk-backed state. The SQLite demonstration also uses an in-memory staging DB.
- The input contract is trusted: complex regular expressions can be computationally expensive. Do not run untrusted contracts, or accept arbitrary paths from untrusted remote users. A validator report is not an anonymisation guarantee.
- The demo pipeline expects files to remain unchanged during the run, including between the preflight and the load. For production, orchestrate an immutable per-run snapshot, authenticated sources, audit identifiers, access controls, and report retention.
- No time-series freshness, statistical anomaly detection, or general cross-dataset checks in the Python package. SQL checks are purpose-built illustrative examples. The package checks syntax and rules, not correctness of business assumptions.
- No external network or paid service is required. The included GitHub Actions file is a suggested CI configuration; it has not been run on GitHub and hosting/account limits remain the publisher's responsibility.

## Before publishing

The proposed MIT licence contains placeholders and is **a draft only**. The intended maintainer must assess ownership, fill the copyright year and holder, confirm the licence, review the implementation and test the BI examples. No public release, usage or contribution record exists yet.

Suggested first issues after review: test real quoting edge cases with synthetic input; add a content digest and immutable-run manifest for refresh lineage; evaluate a disk-backed uniqueness mode with generated data; verify the Power BI query examples in Desktop. Welcome genuine feedback after publication and record only actual work.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).
