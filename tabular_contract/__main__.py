"""Command line: python -m tabular_contract FILE --contract CONTRACT."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .core import ContractError, load_contract, validate_csv
from .bundle import BundleError, create_bundle, verify_bundle


def _write_atomic(path: Path, payload: str) -> None:
    # Replace only when the full report is written; keep source files intact.
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as file:
            name = Path(file.name)
            file.write(payload)
        name.replace(path)
    finally:
        if name is not None:
            name.unlink(missing_ok=True)


def _validate_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Validate CSV data before SQL/Power BI refresh.",
                                     epilog="Also available: snapshot --help and verify --help.")
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--contract", type=Path, required=True, help="JSON contract")
    parser.add_argument("--report", type=Path, help="Atomic JSON report file; default stdout")
    parser.add_argument("--sample-limit", type=int, default=20, help="Max value-free error entries")
    args = parser.parse_args(argv)
    if args.sample_limit < 0:
        parser.error("--sample-limit must be non-negative")
    if args.report and args.report.resolve() in {args.csv_file.resolve(), args.contract.resolve()}:
        parser.error("--report cannot replace input or contract")
    try:
        report = validate_csv(args.csv_file, load_contract(args.contract), sample_limit=args.sample_limit)
        payload = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        if args.report:
            _write_atomic(args.report, payload)
        else:
            sys.stdout.write(payload)
    except ContractError as exc:
        print(f"Contract error: {exc}", file=sys.stderr)
        return 2
    except OSError:
        print("Unable to write report.", file=sys.stderr)
        return 2
    return 0 if report["status"] == "pass" else 1


def _snapshot_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="tabular-contract snapshot",
        description="Validate a copied CSV and publish a new fingerprinted run directory on pass.",
    )
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True, help="New run directory; must not exist")
    parser.add_argument("--sample-limit", type=int, default=20)
    args = parser.parse_args(argv)
    if args.sample_limit < 0:
        parser.error("--sample-limit must be non-negative")
    try:
        report = create_bundle(args.csv_file, args.contract, args.bundle, sample_limit=args.sample_limit)
    except (BundleError, ContractError) as exc:
        print(f"Snapshot error: {exc}", file=sys.stderr)
        return 2
    sys.stdout.write(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return 0 if report["status"] == "pass" else 1


def _verify_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="tabular-contract verify",
        description="Check bundle fingerprints and rerun its CSV validation.",
    )
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args(argv)
    try:
        report = verify_bundle(args.bundle)
    except (BundleError, ContractError) as exc:
        # Bundle corruption/mismatch is a failed check, not a success or usage error.
        sys.stdout.write(json.dumps({"status": "fail", "reason": str(exc)}, indent=2) + "\n")
        return 1
    sys.stdout.write(json.dumps(report, indent=2) + "\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "snapshot":
        return _snapshot_main(args[1:])
    if args and args[0] == "verify":
        return _verify_main(args[1:])
    return _validate_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
