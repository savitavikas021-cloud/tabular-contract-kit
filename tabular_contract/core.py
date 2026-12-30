"""Fail-closed CSV schema and quality checks with bounded, value-free reports."""
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

TYPES = {"string", "integer", "number", "date", "boolean"}
CONTRACT_FIELDS = {"name", "columns", "primary_key", "allow_extra_columns", "min_rows"}
COLUMN_FIELDS = {"type", "required", "min", "max", "enum", "pattern"}
INTEGER = re.compile(r"[+-]?[0-9]+\Z")
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


class ContractError(ValueError):
    """Invalid or unsupported contract; fix configuration before validation."""


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ContractError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _reject_json_constant(_: str) -> None:
    raise ContractError("JSON non-finite numeric literals are not supported")


def _number(value: str, kind: str) -> Decimal:
    pattern = INTEGER if kind == "integer" else NUMBER
    if not pattern.fullmatch(value):
        raise ValueError("invalid numeric syntax")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("invalid number") from exc
    if not result.is_finite():
        raise ValueError("non-finite number")
    return result


def _parse(value: str, kind: str) -> Any:
    if kind in {"integer", "number"}:
        return _number(value, kind)
    if kind == "date":
        if not ISO_DATE.fullmatch(value):
            raise ValueError("date must be YYYY-MM-DD")
        return date.fromisoformat(value)
    if kind == "boolean":
        if value not in {"true", "false"}:
            raise ValueError("boolean must be true or false")
        return value == "true"
    return value


def load_contract(path: str | Path) -> dict[str, Any]:
    """Parse JSON and reject typos, invalid types, and contradictory bounds."""
    try:
        with Path(path).open(encoding="utf-8-sig") as file:
            # Preserve JSON fractional limits until validation, without a float round trip.
            spec = json.load(file, object_pairs_hook=_object, parse_float=Decimal,
                             parse_constant=_reject_json_constant)
    except ContractError:
        raise
    except (OSError, ValueError, InvalidOperation) as exc:
        raise ContractError("unable to read valid UTF-8 JSON contract") from exc

    if not isinstance(spec, dict) or set(spec) - CONTRACT_FIELDS:
        raise ContractError("contract contains unknown fields or is not an object")
    if not isinstance(spec.get("name"), str) or not spec["name"].strip():
        raise ContractError("name must be a non-empty string")
    columns = spec.get("columns")
    if not isinstance(columns, dict) or not columns:
        raise ContractError("columns must contain at least one named column")
    if not isinstance(spec.get("allow_extra_columns", False), bool):
        raise ContractError("allow_extra_columns must be a boolean")
    minimum = spec.get("min_rows", 0)
    if type(minimum) is not int or minimum < 0:
        raise ContractError("min_rows must be a non-negative integer")

    for name, rules in columns.items():
        if not name or not name.strip():
            raise ContractError("column names must not be blank")
        if not isinstance(rules, dict) or set(rules) - COLUMN_FIELDS:
            raise ContractError(f"{name!r}: unknown column rules or invalid object")
        kind = rules.get("type")
        if not isinstance(kind, str) or kind not in TYPES:
            raise ContractError(f"{name!r}: unsupported type")
        if not isinstance(rules.get("required", False), bool):
            raise ContractError(f"{name!r}: required must be a boolean")
        if "pattern" in rules:
            if kind != "string" or not isinstance(rules["pattern"], str):
                raise ContractError(f"{name!r}: pattern requires a string column and regex")
            try:
                re.compile(rules["pattern"])
            except re.error as exc:
                raise ContractError(f"{name!r}: invalid regular expression") from exc
        if "enum" in rules:
            enum = rules["enum"]
            if not isinstance(enum, list) or not enum or not all(isinstance(v, str) and v for v in enum):
                raise ContractError(f"{name!r}: enum must be non-empty strings")
            try:
                parsed = [_parse(v, kind) for v in enum]
                if len(set(parsed)) != len(parsed):
                    raise ValueError("duplicate enum value")
            except ValueError as exc:
                raise ContractError(f"{name!r}: invalid or duplicate enum value") from exc
        bounds: dict[str, Decimal] = {}
        for op in ("min", "max"):
            if op not in rules:
                continue
            raw = rules[op]
            if kind not in {"integer", "number"} or type(raw) not in {int, Decimal, str}:
                raise ContractError(f"{name!r}: {op} requires a numeric value and column")
            try:
                bounds[op] = _number(str(raw), kind)
                if isinstance(raw, Decimal):
                    # Keep the returned contract JSON-serializable.
                    rules[op] = str(raw)
            except ValueError as exc:
                raise ContractError(f"{name!r}: invalid {op} bound") from exc
        if "min" in bounds and "max" in bounds and bounds["min"] > bounds["max"]:
            raise ContractError(f"{name!r}: min exceeds max")

    pk = spec.get("primary_key", [])
    if not isinstance(pk, list) or any(not isinstance(v, str) for v in pk):
        raise ContractError("primary_key must be a list of column names")
    if len(set(pk)) != len(pk) or any(v not in columns for v in pk):
        raise ContractError("primary_key contains a duplicate or unknown column")
    if any(not columns[v].get("required", False) for v in pk):
        raise ContractError("all primary_key columns must be required")
    return spec


def validate_csv(path: str | Path, spec: dict[str, Any], *, sample_limit: int = 20) -> dict[str, Any]:
    """Validate a CSV against a loaded contract.

    Reports column names, rule codes and 1-based data-record numbers, never
    input cell values. Duplicate keys are tracked in memory exactly. A malformed
    header or broken CSV syntax stops validation instead of trusting partial rows.
    """
    if type(sample_limit) is not int or sample_limit < 0:
        raise ValueError("sample_limit must be a non-negative integer")

    columns = spec["columns"]
    primary_key = spec.get("primary_key", [])
    all_counts: Counter[tuple[str, str]] = Counter()
    samples: list[dict[str, Any]] = []
    rows_checked = 0
    rows_with_errors = 0
    complete = True
    seen: set[tuple[Any, ...]] = set()
    parsed_enum = {
        name: {_parse(v, rules["type"]) for v in rules["enum"]}
        for name, rules in columns.items() if "enum" in rules
    }

    def add(rule: str, column: str = "", record: int | None = None) -> None:
        all_counts[(rule, column)] += 1
        if len(samples) < sample_limit:
            samples.append({"rule": rule, "column": column or None, "record": record})

    # io errors and decoding failures are reported without revealing paths/data.
    try:
        with Path(path).open(newline="", encoding="utf-8-sig") as file:
            reader = csv.reader(file, strict=True)
            header = next(reader, None)
            if not header:
                add("missing_header")
                complete = False
            else:
                bad_header = False
                if any(not h.strip() for h in header):
                    add("blank_header")
                    bad_header = True
                # Never report unknown or duplicated input header names.
                if len(set(header)) != len(header):
                    add("duplicate_header")
                    bad_header = True
                for name in columns:
                    if name not in header:
                        add("missing_column", name)
                        bad_header = True
                if not spec.get("allow_extra_columns", False):
                    for _ in set(header) - set(columns):
                        add("unexpected_column")
                        bad_header = True
                if bad_header:
                    complete = False
                else:
                    indices = {name: header.index(name) for name in columns}
                    for row in reader:
                        rows_checked += 1
                        record = rows_checked
                        previous = sum(all_counts.values())
                        if len(row) != len(header):
                            add("row_width", record=record)
                        else:
                            parsed: dict[str, Any] = {}
                            for name, rules in columns.items():
                                # No implicit trim: reject whitespace-padded numbers
                                # and dates; a whitespace-only field is considered null.
                                value = row[indices[name]]
                                if not value.strip():
                                    if rules.get("required", False):
                                        add("required", name, record)
                                    continue
                                try:
                                    item = _parse(value, rules["type"])
                                except ValueError:
                                    add("type", name, record)
                                    continue
                                parsed[name] = item
                                if name in parsed_enum and item not in parsed_enum[name]:
                                    add("enum", name, record)
                                if "pattern" in rules and not re.fullmatch(rules["pattern"], value):
                                    add("pattern", name, record)
                                if "min" in rules and item < _number(str(rules["min"]), rules["type"]):
                                    add("min", name, record)
                                if "max" in rules and item > _number(str(rules["max"]), rules["type"]):
                                    add("max", name, record)
                            if primary_key and all(name in parsed for name in primary_key):
                                key = tuple(parsed[name] for name in primary_key)
                                if key in seen:
                                    # Report only the later occurrence; do not retain row links.
                                    add("duplicate_key", record=record)
                                else:
                                    seen.add(key)
                        if sum(all_counts.values()) > previous:
                            rows_with_errors += 1
    except (csv.Error, UnicodeError):
        add("csv_parse")
        complete = False
    except OSError:
        add("file_read")
        complete = False

    if complete and rows_checked < spec.get("min_rows", 0):
        add("min_rows")

    return {
        "report_version": 1,
        "contract": spec["name"],
        "status": "pass" if complete and not all_counts else "fail",
        "complete": complete,
        "rows_checked": rows_checked,
        "rows_with_errors": rows_with_errors,
        "error_count": sum(all_counts.values()),
        "checks": [
            {"rule": rule, "column": column or None, "count": count}
            for (rule, column), count in sorted(all_counts.items())
        ],
        "samples": samples,
        "samples_truncated": sum(all_counts.values()) > len(samples),
    }
