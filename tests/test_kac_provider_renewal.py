# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.validate_kac_factory_integration import FILES


SYSTEMCTL = """#!/bin/sh
set -eu
printf '%s\n' "$*" >> "$FIXTURE/calls"
case "$*" in
    '--quiet is-active aos-kuksa-verifier-prepare.service')
        test "$SCENARIO" != 'verifier-inactive' ;;
    '--quiet is-active aos-vehicle-data-provider-bootstrap.service')
        test "$SCENARIO" != 'bootstrap-inactive' ;;
    '--quiet is-active aos-kuksa-tls-prepare.service')
        test "$SCENARIO" != 'tls-inactive' ;;
    '--quiet is-active kuksa-databroker.service')
        test "$SCENARIO" != 'broker-inactive' ;;
    'start aos-kuksa-provider-prepare.service')
        test "$SCENARIO" != 'issue-failed' ;;
    'show aos-kuksa-provider-prepare.service --property=ConditionResult --value')
        if [ "$SCENARIO" = 'issuer-skipped' ]; then printf 'no\n'; else printf 'yes\n'; fi ;;
    'restart aos-kuksa-provider-credential-check.service')
        cmp_status=0
        cmp -s "$FIXTURE/source" "$FIXTURE/loaded" || cmp_status=$?
        printf '%s\n' "$cmp_status" > "$FIXTURE/cmp-status"
        [ "$cmp_status" -le 1 ] ;;
    'show aos-kuksa-provider-credential-check.service --property=ConditionResult --value')
        printf 'yes\n' ;;
    'show aos-kuksa-provider-credential-check.service --property=ExecMainStatus --value')
        cat "$FIXTURE/cmp-status" ;;
    'stop aos-kuksa-provider-credential-check.service')
        exit 0 ;;
    '--quiet is-active aos-vehicle-data-provider.service')
        [ "$SCENARIO" != 'provider-inactive' ] &&
            ! { [ "$SCENARIO" = 'inactive-after-refresh' ] && [ -f "$FIXTURE/refreshed" ]; } ;;
    'show aos-vehicle-data-provider.service --property=MainPID --value')
        if [ "$SCENARIO" = 'owner-changed' ] && [ -f "$FIXTURE/pid-read" ]; then
            printf '102\n'
        else
            : > "$FIXTURE/pid-read"
            cat "$FIXTURE/pid"
        fi ;;
    'try-restart aos-vehicle-data-provider.service')
        [ "$SCENARIO" != 'refresh-failed' ] || exit 1
        printf '102\n' > "$FIXTURE/pid"
        : > "$FIXTURE/refreshed"
        if [ "$SCENARIO" != 'wrong-snapshot' ]; then
            cp "$FIXTURE/source" "$FIXTURE/loaded"
        fi ;;
    *) exit 99 ;;
esac
"""


class ProviderRenewalTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source"
        self.loaded = self.root / "loaded"
        self.source.write_text("new test credential\n", encoding="utf-8")
        self.loaded.write_text("old test credential\n", encoding="utf-8")
        (self.root / "pid").write_text("101\n", encoding="ascii")
        systemctl = self.root / "systemctl"
        systemctl.write_text(SYSTEMCTL, encoding="utf-8")
        systemctl.chmod(0o700)
        self.program = (FILES / "aos-kuksa-provider-renew").read_text(encoding="utf-8")

    def run_job(self, scenario: str) -> tuple[subprocess.CompletedProcess, list[str]]:
        log_path = self.root / "calls"
        log_path.write_text("", encoding="ascii")
        (self.root / "pid-read").unlink(missing_ok=True)
        (self.root / "refreshed").unlink(missing_ok=True)
        result = subprocess.run(
            ["/bin/sh", "-c", self.program],
            env={"PATH": f"{self.root}{os.pathsep}/usr/bin:/bin",
                 "FIXTURE": str(self.root), "SCENARIO": scenario},
            capture_output=True, text=True, timeout=5, check=False,
        )
        self.assertNotIn("test credential", result.stdout + result.stderr)
        return result, log_path.read_text(encoding="ascii").splitlines()

    def test_equal_credential_does_not_restart_the_provider(self) -> None:
        self.loaded.write_bytes(self.source.read_bytes())
        result, calls = self.run_job("current")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("credential-current", result.stdout)
        self.assertNotIn("try-restart aos-vehicle-data-provider.service", calls)

    def test_refreshes_only_active_vdp_and_is_idempotent(self) -> None:
        result, calls = self.run_job("refresh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([x for x in calls if x.startswith("try-restart ")],
                         ["try-restart aos-vehicle-data-provider.service"])
        self.assertEqual(self.loaded.read_bytes(), self.source.read_bytes())
        self.assertIn("credential-loaded", result.stdout)
        result, calls = self.run_job("current")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("try-restart aos-vehicle-data-provider.service", calls)

    def test_no_restart_if_issuer_failed_inactive_vdp_or_owner_changed(self) -> None:
        for scenario, status, finding in (
            ("verifier-inactive", 1, "verifier-inactive"),
            ("bootstrap-inactive", 1, "bootstrap-inactive"),
            ("issue-failed", 1, "issue-failed"),
            ("issuer-skipped", 1, "issuer-skipped"),
            ("provider-inactive", 0, "provider-inactive"),
            ("tls-inactive", 1, "tls-inactive"),
            ("broker-inactive", 1, "broker-inactive"),
            ("owner-changed", 1, "provider-owner-changed"),
        ):
            with self.subTest(scenario=scenario):
                result, calls = self.run_job(scenario)
                self.assertEqual(result.returncode, status)
                self.assertIn(finding, result.stdout + result.stderr)
                self.assertNotIn("try-restart aos-vehicle-data-provider.service", calls)
                self.assertFalse(any(call == "start kuksa-databroker.service" for call in calls))

    def test_snapshot_read_failure_does_not_restart_vdp(self) -> None:
        self.loaded.unlink()
        result, calls = self.run_job("unreadable")
        self.assertEqual(result.returncode, 1)
        self.assertIn("credential-read", result.stderr)
        self.assertNotIn("try-restart aos-vehicle-data-provider.service", calls)

    def test_failed_or_wrong_snapshot_readback_is_not_success(self) -> None:
        for scenario, finding in (
            ("refresh-failed", "provider-refresh-failed"),
            ("wrong-snapshot", "refreshed-credential-not-loaded"),
            ("inactive-after-refresh", "provider-inactive-after-refresh"),
        ):
            with self.subTest(scenario=scenario):
                result, calls = self.run_job(scenario)
                self.assertEqual(result.returncode, 1)
                self.assertIn(finding, result.stderr)
                self.assertEqual(calls.count("try-restart aos-vehicle-data-provider.service"), 1)


if __name__ == "__main__":
    unittest.main()
