from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tabular_contract import BundleError, ContractError, create_bundle, verify_bundle

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
CONTRACT = EXAMPLES / "orders.contract.json"
VALID = EXAMPLES / "orders_valid.csv"
INVALID = EXAMPLES / "orders_invalid.csv"


class BundleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "tabular_contract", *map(str, args)],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )

    def fresh_bundle(self, name="bundle"):
        destination = self.root / name
        self.assertEqual(create_bundle(VALID, CONTRACT, destination)["status"], "pass")
        return destination

    def test_create_and_verify_fingerprinted_bytes(self):
        bundle = self.fresh_bundle()
        self.assertEqual({p.name for p in bundle.iterdir()}, {
            "snapshot.csv", "contract.json", "report.json", "manifest.json"
        })
        manifest = json.loads((bundle / "manifest.json").read_text())
        self.assertEqual(manifest["bundle_version"], 1)
        for name, metadata in manifest["files"].items():
            content = (bundle / name).read_bytes()
            self.assertEqual(metadata["sha256"], hashlib.sha256(content).hexdigest())
            self.assertEqual(metadata["bytes"], len(content))
        self.assertEqual((bundle / "snapshot.csv").read_bytes(), VALID.read_bytes())
        self.assertEqual((bundle / "contract.json").read_bytes(), CONTRACT.read_bytes())
        self.assertEqual(verify_bundle(bundle), {
            "bundle_version": 1, "verified_files": 3, "rows_checked": 5, "status": "pass"
        })
        self.assertNotIn(str(VALID), (bundle / "manifest.json").read_text())

    def test_original_changes_do_not_change_bundled_snapshot(self):
        source = self.root / "source.csv"
        source.write_bytes(VALID.read_bytes())
        destination = self.root / "bundle"
        self.assertEqual(create_bundle(source, CONTRACT, destination)["status"], "pass")
        source.write_bytes(INVALID.read_bytes())
        self.assertEqual(verify_bundle(destination)["status"], "pass")
        self.assertEqual((destination / "snapshot.csv").read_bytes(), VALID.read_bytes())

    def test_invalid_input_never_publishes_bundle(self):
        destination = self.root / "bad"
        report = create_bundle(INVALID, CONTRACT, destination, sample_limit=2)
        self.assertEqual(report["status"], "fail")
        self.assertEqual(report["error_count"], 8)
        self.assertEqual(len(report["samples"]), 2)
        self.assertFalse(destination.exists())
        self.assertFalse(list(self.root.glob(".contract-staging-*")))

    def test_existing_destination_is_unchanged(self):
        destination = self.root / "existing"
        destination.mkdir()
        (destination / "keep.txt").write_text("leave intact")
        with self.assertRaises(BundleError):
            create_bundle(VALID, CONTRACT, destination)
        self.assertEqual(list(destination.iterdir()), [destination / "keep.txt"])
        self.assertEqual((destination / "keep.txt").read_text(), "leave intact")

    def test_invalid_contract_never_publishes_bundle(self):
        bad_contract = self.root / "bad.json"
        bad_contract.write_text("{}")
        with self.assertRaises(ContractError):
            create_bundle(VALID, bad_contract, self.root / "bundle")
        self.assertFalse((self.root / "bundle").exists())

    def test_each_content_file_tamper_detected(self):
        for name in ("snapshot.csv", "contract.json", "report.json"):
            with self.subTest(name=name):
                bundle = self.fresh_bundle(name + "-bundle")
                target = bundle / name
                target.write_bytes(target.read_bytes() + b"\n")
                with self.assertRaisesRegex(BundleError, "fingerprint mismatch: " + name):
                    verify_bundle(bundle)

    def test_missing_manifest_is_incomplete(self):
        bundle = self.fresh_bundle()
        (bundle / "manifest.json").unlink()
        with self.assertRaisesRegex(BundleError, "manifest.json"):
            verify_bundle(bundle)

    def test_invalid_manifest_is_rejected(self):
        bundle = self.fresh_bundle()
        manifest = bundle / "manifest.json"
        original = json.loads(manifest.read_text())
        mutations = [
            {"bundle_version": True, "files": original["files"]},
            {"bundle_version": 2, "files": original["files"]},
            {"bundle_version": 1, "files": {"../private.csv": original["files"]["snapshot.csv"]}},
            {"bundle_version": 1, "files": {**original["files"], "snapshot.csv": {"bytes": True, "sha256": "0"*64}}},
            {"bundle_version": 1, "files": {**original["files"], "snapshot.csv": {"bytes": 1, "sha256": "oops"}}},
        ]
        for data in mutations:
            manifest.write_text(json.dumps(data))
            with self.assertRaises(BundleError):
                verify_bundle(bundle)

    def test_duplicate_manifest_keys_rejected(self):
        bundle = self.fresh_bundle()
        manifest = bundle / "manifest.json"
        manifest.write_text('{"bundle_version": 1, "bundle_version": 1, "files": {}}')
        with self.assertRaisesRegex(BundleError, "duplicate keys"):
            verify_bundle(bundle)

    def test_verify_revalidates_even_when_manifest_was_rehashed(self):
        bundle = self.fresh_bundle()
        snapshot = bundle / "snapshot.csv"
        snapshot.write_bytes(INVALID.read_bytes())
        manifest_path = bundle / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        content = snapshot.read_bytes()
        manifest["files"]["snapshot.csv"] = {
            "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()
        }
        manifest_path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(BundleError, "does not match"):
            verify_bundle(bundle)

    def test_verify_refuses_symlink_file(self):
        bundle = self.fresh_bundle()
        snapshot = bundle / "snapshot.csv"
        snapshot.unlink()
        try:
            snapshot.symlink_to(VALID)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation is not supported on this platform")
        with self.assertRaisesRegex(BundleError, "not a regular file"):
            verify_bundle(bundle)

    def test_public_cli_snapshot_verify_and_failure_codes(self):
        destination = self.root / "cli" / "accepted"
        passed = self.invoke("snapshot", VALID, "--contract", CONTRACT, "--bundle", destination)
        self.assertEqual(passed.returncode, 0, passed.stderr)
        self.assertEqual(json.loads(passed.stdout)["status"], "pass")
        verified = self.invoke("verify", destination)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        self.assertEqual(json.loads(verified.stdout)["rows_checked"], 5)
        existing = self.invoke("snapshot", VALID, "--contract", CONTRACT, "--bundle", destination)
        self.assertEqual(existing.returncode, 2)
        failed = self.invoke("snapshot", INVALID, "--contract", CONTRACT, "--bundle", self.root / "rejected")
        self.assertEqual(failed.returncode, 1)
        self.assertFalse((self.root / "rejected").exists())
        (destination / "snapshot.csv").write_bytes(b"tampered")
        rejected = self.invoke("verify", destination)
        self.assertEqual(rejected.returncode, 1)
        self.assertEqual(json.loads(rejected.stdout)["status"], "fail")


if __name__ == "__main__":
    unittest.main()
