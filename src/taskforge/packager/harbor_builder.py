"""Packages synthesized artifacts into Harbor v0.25.x compliant task directories."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import tomli_w

from taskforge.models import RepoProfile, SynthesizedArtifact


_RUN_VERIFIER_SCRIPT = '''#!/usr/bin/env python3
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
        feat_proc.stdout + "\\n" + feat_proc.stderr, encoding="utf-8"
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
        reg_proc.stdout + "\\n" + reg_proc.stderr, encoding="utf-8"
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

    (logs_dir / "reward.txt").write_text(f"{reward}\\n", encoding="utf-8")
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
    (logs_dir / "report.json").write_text(json.dumps(report, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


_TEST_SH = """#!/bin/bash
set -euo pipefail
python3 /tests/run_verifier.py
"""


_SOLVE_SH = """#!/bin/bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd /app
git apply --whitespace=nowarn "$SCRIPT_DIR/feature.patch"
"""


def _baseline_setup_cmd(profile: RepoProfile, extra_pip_pkgs: str = "") -> str:
    pkgs = f"flit-core==3.12.0 pytest==9.2.0 {extra_pip_pkgs}".strip()
    if profile.repo_name == "pallets/click" and profile.git_tag:
        ver = profile.git_tag.lstrip("v")
        return (
            f"RUN pip install --no-cache-dir {pkgs} \\\n"
            f"    && pip download --no-deps --no-binary=:all: click=={ver} -d /tmp \\\n"
            f"    && tar -xzf /tmp/click-{ver}.tar.gz --strip-components=1 -C /app \\\n"
            f"    && rm -f /tmp/click-{ver}.tar.gz \\\n"
            f"    && git init -q \\\n"
            f"    && git config user.email \"taskforge@local\" \\\n"
            f"    && git config user.name \"TaskForge AI\" \\\n"
            f"    && git add -A \\\n"
            f"    && git commit -q -m \"Baseline {profile.repo_name} {profile.git_tag} ({profile.base_commit})\" \\\n"
            f"    && pip install --no-cache-dir --no-build-isolation --no-deps -e ."
        )
    return (
        f"RUN git clone --no-checkout {profile.repo_url}.git /app \\\n"
        f"    && git checkout {profile.base_commit} \\\n"
        f"    && pip install --no-cache-dir {pkgs} \\\n"
        f"    && pip install --no-cache-dir --no-build-isolation --no-deps -e ."
    )


def _agent_dockerfile(profile: RepoProfile) -> str:
    return f"""FROM python:3.12.10-slim

RUN apt-get update \\
    && apt-get install -y --no-install-recommends git=1:2.* ca-certificates less \\
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

{_baseline_setup_cmd(profile)}
"""


def _verifier_dockerfile(profile: RepoProfile) -> str:
    return f"""FROM python:3.12.10-slim

RUN apt-get update \\
    && apt-get install -y --no-install-recommends git=1:2.* ca-certificates less \\
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

{_baseline_setup_cmd(profile, extra_pip_pkgs="hypothesis==6.170.26")}

COPY . /tests/
RUN chmod +x /tests/test.sh /tests/run_verifier.py
"""


def _make_executable(path: Path) -> None:
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def package_harbor_task(
    artifact: SynthesizedArtifact,
    profile: RepoProfile,
    output_root: str | Path,
) -> Path:
    """Write a complete Harbor v0.25.x task package directory and return its path."""
    candidate = artifact.candidate
    task_dir = Path(output_root) / candidate.task_id
    env_dir = task_dir / "environment"
    sol_dir = task_dir / "solution"
    tests_dir = task_dir / "tests"

    for d in (env_dir, sol_dir, tests_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. instruction.md (the ONLY file exposed to evaluated AI coding systems)
    (task_dir / "instruction.md").write_text(artifact.instruction_md, encoding="utf-8")

    # 2. task.toml (Harbor v0.25.x schema_version 1.4, separate tamper-proof verifier)
    task_config = {
        "schema_version": "1.4",
        "artifacts": ["/app/src"],
        "task": {
            "name": f"taskforge/{candidate.task_id}",
            "version": "1.0.0",
            "description": candidate.title,
            "authors": [{"name": "TaskForge AI"}],
            "keywords": [
                "click",
                "python",
                "feature-development",
                candidate.difficulty.value,
                candidate.subsystem.lower().replace(" ", "-").replace("&", "and"),
            ],
        },
        "metadata": {
            "base_commit": profile.base_commit,
            "repository": profile.repo_url,
            "repo_name": profile.repo_name,
            "git_tag": profile.git_tag or "",
            "license": profile.license_id,
            "subsystem": candidate.subsystem,
            "difficulty": candidate.difficulty.value,
            "variation_dimension": candidate.variation_dimension,
            "generator": "taskforge-ai/1.0.0",
            "backend": candidate.backend_used,
        },
        "verifier": {
            "timeout_sec": 300.0,
            "environment_mode": "separate",
            "environment": {
                "network_mode": "public",
                "cpus": 2,
                "memory_mb": 2048,
            },
        },
        "agent": {
            "timeout_sec": 600.0,
        },
        "environment": {
            "network_mode": "public",
            "build_timeout_sec": 600.0,
            "os": "linux",
            "cpus": 2,
            "memory_mb": 2048,
        },
    }
    (task_dir / "task.toml").write_text(tomli_w.dumps(task_config), encoding="utf-8")

    # 3. environment/Dockerfile (clean baseline commit, zero feature tests)
    (env_dir / "Dockerfile").write_text(_agent_dockerfile(profile), encoding="utf-8")

    # 4. solution/solve.sh + solution/feature.patch
    solve_path = sol_dir / "solve.sh"
    solve_path.write_text(_SOLVE_SH, encoding="utf-8")
    _make_executable(solve_path)
    (sol_dir / "feature.patch").write_text(artifact.patch_diff, encoding="utf-8")

    # 5. tests/ (dedicated verifier Dockerfile, test.sh, run_verifier.py, test_feature.py, F2P/P2P JSON)
    (tests_dir / "Dockerfile").write_text(_verifier_dockerfile(profile), encoding="utf-8")
    test_sh_path = tests_dir / "test.sh"
    test_sh_path.write_text(_TEST_SH, encoding="utf-8")
    _make_executable(test_sh_path)
    verifier_py_path = tests_dir / "run_verifier.py"
    verifier_py_path.write_text(_RUN_VERIFIER_SCRIPT, encoding="utf-8")
    _make_executable(verifier_py_path)
    (tests_dir / "test_feature.py").write_text(artifact.feature_test_code, encoding="utf-8")
    (tests_dir / "fail_to_pass.json").write_text(
        json.dumps(artifact.fail_to_pass, indent=2) + "\n", encoding="utf-8"
    )
    (tests_dir / "pass_to_pass.json").write_text(
        json.dumps(artifact.pass_to_pass, indent=2) + "\n", encoding="utf-8"
    )

    return task_dir
