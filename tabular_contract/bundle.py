"""Publish a passing data snapshot with a locally verifiable SHA-256 manifest.

The manifest detects accidental changes, not malicious tampering. It is not
signed and a caller must control access to the snapshot directory.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Any

from .core import load_contract, validate_csv

BUNDLE_VERSION = 1
CONTENT_FILES = ("snapshot.csv", "contract.json", "report.json")
HEX_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


class BundleError(ValueError):
    """A bundle was not created or is incomplete, invalid or modified."""


def _fingerprint(path: Path) -> dict[str, Any]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return {"bytes": size, "sha256": digest.hexdigest()}


def _regular_file(path: Path) -> bool:
    # lstat rejects symlinks and special files rather than following them.
    return stat.S_ISREG(path.lstat().st_mode)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    with path.open("x", encoding="utf-8") as file:
        json.dump(payload, file, indent=2, ensure_ascii=False, sort_keys=True)
        file.write("\n")


def create_bundle(
    source: str | Path, contract: str | Path, destination: str | Path,
    *, sample_limit: int = 20,
) -> dict[str, Any]:
    """Copy inputs, validate that exact copy and publish only a passing bundle.

    A new destination directory is exclusively reserved; a manifest written
    last is the commit marker. Existing directories are never modified.
    A failed quality check returns its normal value-free report instead.
    """
    source, contract, destination = Path(source), Path(contract), Path(destination)
    if destination.exists() or destination.is_symlink():
        raise BundleError("destination already exists; choose a fresh run directory")
    if type(sample_limit) is not int or sample_limit < 0:
        raise BundleError("sample_limit must be a non-negative integer")
    try:
        # Refuse directories, pipes and devices. Symlinks to regular inputs are
        # fine when chosen by the caller; published files are regular copies.
        if not source.is_file() or not contract.is_file():
            raise BundleError("source and contract must be regular files")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".contract-staging-", dir=destination.parent) as temp:
            stage = Path(temp)
            shutil.copyfile(source, stage / "snapshot.csv")
            shutil.copyfile(contract, stage / "contract.json")
            spec = load_contract(stage / "contract.json")
            report = validate_csv(stage / "snapshot.csv", spec, sample_limit=sample_limit)
            if report["status"] != "pass":
                return report

            _write_json(stage / "report.json", report)
            manifest = {
                "bundle_version": BUNDLE_VERSION,
                "files": {name: _fingerprint(stage / name) for name in CONTENT_FILES},
            }
            _write_json(stage / "manifest.json", manifest)
            # Do not use replace/rename on destination itself: on some OSes
            # that overwrites an existing empty directory. Reserve exclusively.
            try:
                destination.mkdir(mode=0o700)
            except FileExistsError as exc:
                raise BundleError("destination already exists; choose a fresh run directory") from exc
            installed: list[Path] = []
            try:
                for name in (*CONTENT_FILES, "manifest.json"):
                    # A directory can be visible while being written. Readers
                    # must verify its complete manifest before consuming it.
                    # Exclusive file creation avoids overwriting a raced entry.
                    target = destination / name
                    with target.open("xb") as output, (stage / name).open("rb") as input_file:
                        installed.append(target)
                        shutil.copyfileobj(input_file, output, length=1024 * 1024)
            except BaseException:
                # Best effort only, and never delete unrelated directory files.
                for path in reversed(installed):
                    try:
                        path.unlink()
                    except OSError:
                        pass
                try:
                    destination.rmdir()
                except OSError:
                    pass
                raise
            return report
    except OSError as exc:
        raise BundleError("unable to create the snapshot bundle") from exc


def _load_object(path: Path) -> dict[str, Any]:
    try:
        if not _regular_file(path):
            raise BundleError(f"bundle file is not a regular file: {path.name}")
        with path.open(encoding="utf-8") as stream:
            def unique_object(pairs):
                result = {}
                for key, value in pairs:
                    if key in result:
                        raise BundleError("bundle JSON contains duplicate keys")
                    result[key] = value
                return result
            def reject_constant(_):
                raise BundleError("bundle JSON contains a non-finite literal")
            data = json.load(stream, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BundleError(f"invalid or missing bundle file: {path.name}") from exc
    if not isinstance(data, dict):
        raise BundleError(f"bundle file must be a JSON object: {path.name}")
    return data


def verify_bundle(directory: str | Path) -> dict[str, Any]:
    """Check all content digests and rerun validation on the bundled copy."""
    directory = Path(directory)
    if not directory.is_dir() or directory.is_symlink():
        raise BundleError("bundle must be a directory, not a symlink")
    manifest = _load_object(directory / "manifest.json")
    if set(manifest) != {"bundle_version", "files"} or type(manifest["bundle_version"]) is not int or manifest["bundle_version"] != BUNDLE_VERSION:
        raise BundleError("unsupported or malformed manifest")
    files = manifest["files"]
    if not isinstance(files, dict) or set(files) != set(CONTENT_FILES):
        raise BundleError("manifest must describe exactly the three content files")
    for name in CONTENT_FILES:
        metadata = files[name]
        if (
            not isinstance(metadata, dict) or set(metadata) != {"bytes", "sha256"}
            or type(metadata["bytes"]) is not int or metadata["bytes"] < 0
            or not isinstance(metadata["sha256"], str)
            or not HEX_SHA256.fullmatch(metadata["sha256"])
        ):
            raise BundleError(f"invalid manifest entry: {name}")
        path = directory / name
        try:
            if not _regular_file(path):
                raise BundleError(f"bundle file is not a regular file: {name}")
            actual = _fingerprint(path)
        except OSError as exc:
            raise BundleError(f"missing or unreadable bundle file: {name}") from exc
        if actual != metadata:
            raise BundleError(f"content fingerprint mismatch: {name}")
    report = _load_object(directory / "report.json")
    # Compare exactly the validator's current report, not only a 'pass' flag.
    # A passing report contains no samples; the sample limit is immaterial.
    actual_report = validate_csv(
        directory / "snapshot.csv", load_contract(directory / "contract.json")
    )
    if (
        actual_report["status"] != "pass"
        or json.dumps(report, sort_keys=True) != json.dumps(actual_report, sort_keys=True)
    ):
        raise BundleError("reported passing validation does not match the snapshot")
    return {
        "bundle_version": BUNDLE_VERSION,
        "status": "pass",
        "verified_files": len(CONTENT_FILES),
        "rows_checked": actual_report["rows_checked"],
    }
