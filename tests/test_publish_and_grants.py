#!/usr/bin/env python3
"""Static checks for publish.yml, GHCR tag-guard fail-closed behaviour, and W40/W41 hashes."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PUBLISH_YML = os.path.join(REPO_ROOT, ".github", "workflows", "publish.yml")
DEPLOY_MD = os.path.join(REPO_ROOT, "DEPLOY-UPGRADE.md")
GUARD_SH = os.path.join(REPO_ROOT, "tools", "ghcr_tag_guard.sh")

# Consumed grants (must not be sent) - full hashes per Security review
CONSUMED_GRANTS = {
    "W32": "cfd9c6444d014ef59d8fe04ef6d5f2ff6465d8aa00ede59cf09c46337bc2b154",
    "W33": "a411a7ed3d39ae9782b4231d6ea555af1dc0d2b83f51ad35084884a7969d0a01",
    "W40_PB5": "32e0b905acda79ce0561a3c30334eacf3466aa02b605ab0cd93f4e509b256df4",
    "W41_PB5": "c93f100b55152cf300a2dc4473fecea2a2cad32e38da6c37d3f7be84f79b7074",
}

# PR #5 grants (consumed, one-time) - for reference/tests
W40_PB5_MSG = {
    "endpoint": "/store/reload",
    "method": "post",
    "timeout": 120,
    "type": "supervisor/api",
}
W41_PB5_MSG = {
    "data": {"backup": False},
    "endpoint": "/addons/fc83ef65_predbat/update",
    "method": "post",
    "timeout": 1800,
    "type": "supervisor/api",
}

# PR #6 grants (W50/W51) - hardcoded, not generated at T-1
W50_MSG = {
    "endpoint": "/store/reload",
    "method": "post",
    "timeout": 121,
    "type": "supervisor/api",
}
W51_MSG = {
    "data": {"backup": False},
    "endpoint": "/addons/fc83ef65_predbat/update",
    "method": "post",
    "timeout": 1801,
    "type": "supervisor/api",
}
P6_BKP_MSG = {
    "data": {"compressed": True, "name": "pre-predbat-9108-2026-12-06"},
    "endpoint": "/backups/new/full",
    "method": "post",
    "timeout": 1800,
    "type": "supervisor/api",
}
P6_BKP_SHA = "78ccfd8ecfd4153ab7779fc1ca19def9b2bccbbc155869140e80b58c6877c3b1"
W50_SHA = "b9a5ce157cd04cbe08d0c32f031146464eb93a25805e01608700f393bfa44f57"
W51_SHA = "7428df00579bc5f5e2236fd67c8276100dbcb30c8a85f96fe2e4b8b8e7f28eee"

# Invalid grant (do not issue)
INVALID_W41_MSG = {
    "data": {"version": "1.7.1-kamien5.5"},
    "endpoint": "/addons/fc83ef65_predbat/update",
    "method": "post",
    "timeout": 1800,
    "type": "supervisor/api",
}
INVALID_W41_SHA = "20d0c320501867a3c844be5e3cbd567fa1b9f743e84840e50d4b103726978412"


def canon_sha256(obj: object) -> str:
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _classify(exit_code: int, output: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", GUARD_SH, "classify", str(exit_code)],
        input=output,
        text=True,
        capture_output=True,
        check=False,
    )


class CanonicalGrantTestCase(unittest.TestCase):
    def test_w40_pb5_hash(self) -> None:
        """PR #5 grants (consumed, one-time)."""
        self.assertEqual(canon_sha256(W40_PB5_MSG), CONSUMED_GRANTS["W40_PB5"])

    def test_w41_pb5_hash(self) -> None:
        """PR #5 grants (consumed, one-time)."""
        self.assertEqual(canon_sha256(W41_PB5_MSG), CONSUMED_GRANTS["W41_PB5"])
        self.assertNotEqual(CONSUMED_GRANTS["W41_PB5"], INVALID_W41_SHA)

    def test_p6_bkp_hash(self) -> None:
        """PR #6 P6-BKP backup grant (full, compressed, timeout 1800)."""
        self.assertEqual(canon_sha256(P6_BKP_MSG), P6_BKP_SHA)

    def test_w50_hash(self) -> None:
        """PR #6 W50 grant (timeout 121)."""
        self.assertEqual(canon_sha256(W50_MSG), W50_SHA)

    def test_w51_hash(self) -> None:
        """PR #6 W51 grant (timeout 1801, backup:false schema)."""
        self.assertEqual(canon_sha256(W51_MSG), W51_SHA)
        self.assertNotEqual(W51_SHA, INVALID_W41_SHA)

    def test_grant_hashes_are_unique(self) -> None:
        """All grant hashes must be unique (dict literal with duplicate key silently overwrites)."""
        all_hashes = list(CONSUMED_GRANTS.values()) + [P6_BKP_SHA, W50_SHA, W51_SHA, INVALID_W41_SHA]
        self.assertEqual(len(all_hashes), len(set(all_hashes)), "Duplicate grant hash detected")

    def test_active_grants_not_in_consumed_list(self) -> None:
        """Active PR #6 grants (W50/W51) must not be in consumed list."""
        consumed_values = set(CONSUMED_GRANTS.values())
        self.assertNotIn(P6_BKP_SHA, consumed_values, "P6-BKP found in consumed grants")
        self.assertNotIn(W50_SHA, consumed_values, "W50 found in consumed grants")
        self.assertNotIn(W51_SHA, consumed_values, "W51 found in consumed grants")

    def test_old_version_payload_is_the_invalid_hash(self) -> None:
        """Invalid W41 with version param (do not issue)."""
        self.assertEqual(canon_sha256(INVALID_W41_MSG), INVALID_W41_SHA)
    
    def test_deploy_doc_w50_w51_and_version_latest(self) -> None:
        """DEPLOY-UPGRADE.md must carry W50/W51 hashes and version_latest check."""
        with open(DEPLOY_MD, "r", encoding="utf-8") as handle:
            text = handle.read()
        # P6-BKP/W50/W51 full hashes
        self.assertIn(P6_BKP_SHA, text, "P6-BKP full hash not found")
        self.assertIn(W50_SHA, text, "W50 full hash not found")
        self.assertIn(W51_SHA, text, "W51 full hash not found")
        self.assertIn("W50", text)
        self.assertIn("W51", text)
        # version_latest check for 1.7.1-kamien5.6
        self.assertIn('version_latest == "1.7.1-kamien5.6"', text)
        # Tree-check rule (not hardcoded hash)
        self.assertIn("tree(merge commit) == tree(sha approved in review)", text.lower())
        # Consumed grants
        for label, sha in CONSUMED_GRANTS.items():
            self.assertIn(sha, text, f"Consumed grant {label} not found")


class PublishWorkflowTestCase(unittest.TestCase):
    def setUp(self) -> None:
        with open(PUBLISH_YML, "r", encoding="utf-8") as handle:
            self.pub = handle.read()

    def test_workflow_dispatch_requires_expected_sha(self) -> None:
        self.assertIn("workflow_dispatch:", self.pub)
        self.assertRegex(
            self.pub,
            r"expected_sha:\n(?:[ \t]+.+\n)*[ \t]+required:\s*true",
        )
        self.assertIn("github.sha ${GITHUB_SHA} != expected_sha ${EXPECTED_SHA}", self.pub)
        self.assertIn("^[0-9a-f]{40}$", self.pub)

    def test_minimal_permissions(self) -> None:
        self.assertNotIn("id-token:", self.pub)
        self.assertNotIn("attestations:", self.pub)
        block = re.search(r"(?m)^permissions:\n((?:[ \t]+.+\n)+)", self.pub)
        self.assertIsNotNone(block)
        assert block is not None
        perms = {
            line.strip()
            for line in block.group(1).splitlines()
            if line.strip()
        }
        self.assertEqual(perms, {"contents: read", "packages: write"})

    def test_login_before_tag_probe(self) -> None:
        login = self.pub.find("docker/login-action@")
        probe = self.pub.find("Refuse to overwrite an existing version tag")
        self.assertGreater(login, 0)
        self.assertGreater(probe, login)
        self.assertIn("bash tools/ghcr_tag_guard.sh inspect", self.pub)

    def test_immutable_tag_message_still_present_in_guard(self) -> None:
        with open(GUARD_SH, "r", encoding="utf-8") as handle:
            guard = handle.read()
        self.assertIn("already exists; version tags are immutable", guard)
        self.assertIn("refusing to publish", guard)


class GhcrTagGuardTestCase(unittest.TestCase):
    def test_existing_manifest_is_rejected(self) -> None:
        result = _classify(0, '{"schemaVersion": 2}')
        self.assertEqual(result.returncode, 1)
        self.assertIn("already exists", result.stderr)

    def test_missing_manifest_is_allowed(self) -> None:
        result = _classify(1, "no such manifest: ghcr.io/kamien5/predbat-addon/amd64:1.7.1-kamien5.5")
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        result = _classify(1, "manifest unknown: manifest unknown")
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        result = _classify(1, "Error response from daemon: manifest for x not found: manifest unknown")
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_auth_and_network_are_fail_closed(self) -> None:
        cases = (
            "unauthorized: authentication required",
            "denied: requested access to the resource is denied",
            "HTTP 403 Forbidden",
            "TOOMANYREQUESTS: rate limit exceeded",
            "HTTP 500 Internal Server Error",
            "dial tcp: connection refused",
            "tls handshake timeout",
            "command not found",
        )
        for output in cases:
            with self.subTest(output=output):
                result = _classify(1, output)
                self.assertEqual(result.returncode, 1, msg=output)
                self.assertIn("refusing to publish", result.stderr)

    def test_auth_wins_over_missing_manifest_text(self) -> None:
        result = _classify(1, "unauthorized: authentication required\nmanifest unknown")
        self.assertEqual(result.returncode, 1)
        self.assertIn("auth/network/server", result.stderr)


if __name__ == "__main__":
    unittest.main()
