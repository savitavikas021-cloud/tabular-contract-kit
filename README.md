# Tabular Contract Kit

A small, dependency-free **Python data-quality gate for CSV analytics pipelines**, with an independent **SQLite SQL** relational validation example and **Power BI** integration source.

CSV extracts can appear to load successfully while violating assumptions made by business intelligence reports: a duplicate key can inflate a total, a new status can disappear in a filter, or an invalid date can fail a refresh. This kit validates the schema and expected data before a downstream refresh.

> **Early-stage project (v0.2.0 source).** Developed with AI assistance; synthetic data only. There is no verified third-party adoption or production maintenance history. Review source, tests and limitations before relying on it.

## Architecture

```mermaid
flowchart LR
    CSV["Incoming CSV"] --> COPY["Private staging copy"]
    C["JSON data contract"] --> COPY
    COPY --> CHECK["Python validation"]
    CHECK -->|Fail| DIAG["Value-free JSON diagnostics"]
    CHECK -->|Pass| RUN["Run bundle: CSV + contract + report"]
    RUN --> M["SHA-256 manifest"]
    M --> VERIFY["verify: hashes + revalidation"]
    VERIFY -->|Fail| STOP["Block downstream refresh"]
    VERIFY -->|Pass| SQL["Optional SQLite relational gate"]
    SQL -->|Fail| STOP
    SQL -->|Pass| BI["Reporting view / Power BI"]
    DIAG --> MONITOR["Power BI quality monitor"]
```

The snapshot workflow is optional; the original single-file validation command remains available. The example SQL pipeline performs its own gate and can be adapted to a verified snapshot.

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
| 1 | Validation failed; unreadable/malformed CSV in original validation; or bundle verification failed |
| 2 | Invalid contract, CLI usage, or snapshot/report creation error |

A nonzero code should stop the analytics refresh. Do not load incomplete reports as evidence of good quality.

## Reproducible validation snapshots (v0.2)

A report that passes today is not evidence that a different CSV will pass tomorrow. The optional snapshot command creates a new run directory by copying the CSV and contract, validating the **copied bytes**, and saving an integrity manifest only for a passing run.

```bash
python -m tabular_contract snapshot examples/orders_valid.csv --contract examples/orders.contract.json --bundle outputs/run-001
python -m tabular_contract verify outputs/run-001
```

A successful run has this structure:

```text
outputs/run-001/
├── snapshot.csv   # Exact validated copy; retains original raw data.
├── contract.json  # Exact contract copy used to check it.
├── report.json    # The normal validation report.
└── manifest.json  # Byte lengths and SHA-256 digests of the three files.
```

- `snapshot` exits 0 on pass, 1 on data-quality failure, 2 on configuration or creation errors. A failed quality check prints the value-free report and never publishes a bundle.
- Existing destination directories are not overwritten. New run directories are created with restricted permissions on platforms that support POSIX directory modes; use explicit access controls and storage policies.
- The manifest is written last. Treat missing, incomplete or unverifiable manifests as failures, including after an interrupted write.
- `verify` recalculates all content lengths/hashes and reruns the current version of validation against the bundled contract and CSV. Exit code 0 means the bundle currently matches its manifest and passing report; 1 means verification failed.
- Hashes are **not signatures**. Anyone with write access could change the data and rebuild a matching bundle. Do not treat verification as authentication or proof that the data came from a trusted source.
- Run verification before each downstream load, use an access-controlled run directory and do not modify it between verification and consumption. The bundle format is not a filesystem lock or an orchestrator.

Only the diagnostics and manifest are value-free. The bundle contains the actual CSV and its contract. Keep those files private; do not commit real datasets or secrets to version control.

The JSON bundle format has its own `bundle_version: 1`; the original `report_version: 1` is unchanged.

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
| Bounds | Inclusive min/max for integer or number fields; decimal bounds are read exactly from JSON numeric literals or strings. |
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
- The SQLite demo expects inputs to remain unchanged during the run, including between the preflight and load. A passing run bundle supports that workflow, but production systems still need immutable storage, verified source provenance, audit identifiers, access control and retention.
- No time-series freshness, statistical anomaly detection, or general cross-dataset checks in the Python package. SQL checks are purpose-built illustrative examples. The package checks syntax and rules, not correctness of business assumptions.
- No external network or paid service is required. The included GitHub Actions configuration runs the test suite and CLI examples; the current release must pass CI before relying on its results. Hosting/account limits remain the publisher's responsibility.

## Contribution and roadmap

The project is published under the [MIT licence](LICENSE). Read the [contribution guide](CONTRIBUTING.md) and [changelog](CHANGELOG.md). Use fictional samples when reporting defects, and never upload employer or customer information.

Possible next work, driven by real needs and feedback:

- Verify the Power BI query examples in Desktop and document reproducible screenshots.
- Evaluate disk-backed key uniqueness for larger datasets.
- Add contract evolution checks so schema changes can be reviewed before deployment.

No external contribution or verified adoption is claimed. AI-assisted changes should be disclosed and tested; maintainers should review any generated patch before publication.
