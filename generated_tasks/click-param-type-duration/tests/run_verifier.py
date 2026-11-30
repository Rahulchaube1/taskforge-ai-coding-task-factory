#!/usr/bin/env python3
"""Harbor v0.25.x verifier runner implementing exact Track 1 reward semantics.

Reward rules:
- If ANY existing regression test fails -> reward = 0.0
- Else if ALL new feature tests pass    -> reward = 1.0
- Else                                  -> reward = passed_feature / total_feature
"""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def _parse_junit(xml_path: Path) -> tuple[int, int, int, int]:
    """Return (total, passed, failed_or_errors, skipped) from a JUnit XML report."""
    if not xml_path.exists():
        return 0, 0, 1, 0
    tree = ET.parse(xml_path)
    root = tree.getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    total = failures = errors = skipped = 0
    for suite in suites:
        total += int(suite.attrib.get("tests", 0))
        failures += int(suite.attrib.get("failures", 0))
        errors += int(suite.attrib.get("errors", 0))
        skipped += int(suite.attrib.get("skipped", 0))
    failed = failures + errors
    passed = max(0, total - failed - skipped)
    return total, passed, failed, skipped


def main() -> int:
    logs_dir = Path("/logs/verifier")
    logs_dir.mkdir(parents=True, exist_ok=True)
    tests_dir = Path("/tests")
    app_dir = Path("/app")

    f2p_manifest = json.loads((tests_dir / "fail_to_pass.json").read_text(encoding="utf-8"))
    p2p_manifest = json.loads((tests_dir / "pass_to_pass.json").read_text(encoding="utf-8"))

    # 1. Run independent feature tests (fail_to_pass)
    feat_xml = logs_dir / "feature_junit.xml"
    feat_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(tests_dir / "test_feature.py"),
            "-v",
            "--tb=short",
            f"--junitxml={feat_xml}",
        ],
        cwd=app_dir,
        capture_output=True,
        text=True,
    )
    (logs_dir / "feature_pytest.log").write_text(
        feat_proc.stdout + "\n" + feat_proc.stderr, encoding="utf-8"
    )
    feat_total, feat_passed, feat_failed, feat_skipped = _parse_junit(feat_xml)
    expected_feat_total = len(f2p_manifest)
    if feat_total == 0 and expected_feat_total > 0:
        feat_total = expected_feat_total
        feat_failed = expected_feat_total

    # 2. Run the ENTIRE Click upstream regression suite (/app/tests) so zero
    #    regressions anywhere in the repository can ever bypass the verifier.
    reg_xml = logs_dir / "regression_junit.xml"
    full_tests_dir = app_dir / "tests"
    if full_tests_dir.is_dir():
        reg_targets = [str(full_tests_dir)]
    else:
        reg_targets = [str(app_dir / t) for t in p2p_manifest if (app_dir / t).exists()]

    reg_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            *reg_targets,
            "-q",
            "--tb=short",
            f"--junitxml={reg_xml}",
        ],
        cwd=app_dir,
        capture_output=True,
        text=True,
    )
    (logs_dir / "regression_pytest.log").write_text(
        reg_proc.stdout + "\n" + reg_proc.stderr, encoding="utf-8"
    )
    reg_total, reg_passed, reg_failed, reg_skipped = _parse_junit(reg_xml)
    if reg_proc.returncode != 0 and reg_failed == 0:
        reg_failed = 1

    # 3. Compute exact Track 1 reward
    if reg_failed > 0 or reg_proc.returncode != 0:
        reward = 0.0
    elif feat_total > 0 and feat_passed == feat_total and feat_failed == 0:
        reward = 1.0
    elif feat_total > 0:
        reward = round(feat_passed / feat_total, 6)
    else:
        reward = 0.0

    (logs_dir / "reward.txt").write_text(f"{reward}\n", encoding="utf-8")
    report = {
        "reward": reward,
        "feature": {
            "total": feat_total,
            "passed": feat_passed,
            "failed": feat_failed,
            "skipped": feat_skipped,
            "exit_code": feat_proc.returncode,
            "expected_fail_to_pass": expected_feat_total,
        },
        "regression": {
            "total": reg_total,
            "passed": reg_passed,
            "failed": reg_failed,
            "skipped": reg_skipped,
            "exit_code": reg_proc.returncode,
            "targets": p2p_manifest,
        },
    }
    (logs_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
