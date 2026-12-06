#!/usr/bin/env python3
"""
Unit tests for apps.yaml v9.10.8 specific options (kamien5 fork).

Verifies:
- battery_rate_grid_auto: False (disable learning, plan from literals)
- discharge_* services all map to "Self Use" (no forced export from battery)
- Comment header references v9.10.8 commit

Run from the repository root:
  python3 -m unittest discover -s tests -v

Uses only the standard library. Requires Python 3.9+.
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APPS_YAML = os.path.join(REPO_ROOT, "predbat", "rootfs", "apps.yaml")


class AppsYamlV9108TestCase(unittest.TestCase):
    def setUp(self) -> None:
        with open(APPS_YAML, "r", encoding="utf-8") as handle:
            self.apps_yaml_text = handle.read()
        self.apps_yaml_lines = self.apps_yaml_text.splitlines()

    def test_battery_rate_grid_auto_false(self) -> None:
        """battery_rate_grid_auto: False — disable learning charge/discharge curves."""
        self.assertRegex(
            self.apps_yaml_text,
            r"(?m)^\s+battery_rate_grid_auto:\s*False\s*$",
            msg="battery_rate_grid_auto must be False (disable rate grid learning)",
        )

    def test_no_battery_rate_grid_auto_true(self) -> None:
        """Ensure battery_rate_grid_auto is not set to True (would enable learning)."""
        self.assertNotRegex(
            self.apps_yaml_text,
            r"(?m)^\s+battery_rate_grid_auto:\s*True\s*$",
            msg="battery_rate_grid_auto must NOT be True",
        )

    def test_discharge_services_all_self_use(self) -> None:
        """All discharge_* services map to 'Self Use' (no forced export from battery)."""
        # Find discharge_start_service, discharge_stop_service, discharge_freeze_service blocks
        discharge_services = [
            "discharge_start_service",
            "discharge_stop_service",
            "discharge_freeze_service",
        ]
        for service_name in discharge_services:
            # Find the service block: "service_name:\n    service: select.select_option\n    entity_id: select.work_mode\n    option: \"Self Use\""
            pattern = re.compile(
                r"{}:\s+service:\s+select\.select_option\s+entity_id:\s+select\.work_mode\s+option:\s+[\"']Self Use[\"']".format(
                    re.escape(service_name)
                ),
                re.MULTILINE | re.DOTALL,
            )
            self.assertRegex(
                self.apps_yaml_text,
                pattern,
                msg=f"{service_name} must map to 'Self Use' (no forced discharge)",
            )

    def test_comment_header_v9_10_8(self) -> None:
        """apps.yaml comment header references v9.10.8 commit 3ab0b441."""
        self.assertIn(
            "dla Predbat v9.10.8", self.apps_yaml_text, msg="Comment header must mention v9.10.8"
        )
        self.assertIn(
            "3ab0b4419390d1d890530b943a14551ae0c093ea",
            self.apps_yaml_text,
            msg="Comment header must have v9.10.8 commit SHA",
        )

    def test_no_v9_7_10_references(self) -> None:
        """Ensure apps.yaml does not still reference old v9.7.10."""
        # Allow historical mentions in comments or git history, but not as the active version
        # We check for the pattern "dla Predbat v9.7.10" which was the header in PR #5
        self.assertNotIn(
            "dla Predbat v9.7.10",
            self.apps_yaml_text,
            msg="apps.yaml should not reference v9.7.10 (now v9.10.8)",
        )

    def test_no_mcp_enable_true(self) -> None:
        """MCP is OFF in kamien5 fork (hardening)."""
        self.assertNotRegex(
            self.apps_yaml_text,
            r"(?m)^\s+mcp_enable:\s*[Tt]rue\s*$",
            msg="mcp_enable must NOT be True (hardening)",
        )

    def test_no_auto_update_true(self) -> None:
        """auto_update is OFF in kamien5 fork (hardening)."""
        # Note: auto_update is typically in launch.py, not apps.yaml, but check apps.yaml doesn't override
        self.assertNotRegex(
            self.apps_yaml_text,
            r"(?m)^\s+auto_update:\s*[Tt]rue\s*$",
            msg="auto_update must NOT be True in apps.yaml (hardening)",
        )


if __name__ == "__main__":
    unittest.main()
