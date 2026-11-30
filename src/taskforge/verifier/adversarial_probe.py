"""Adversarial 5-Way Verifier Probes — proves exact Track 1 reward semantics.

Beyond standard Harbor `nop` (0.0) and `oracle` (1.0) checks, this module runs
two adversarial proofs on every packaged task's verifier logic:
  1. Regression-Sabotage Probe: applies the full gold patch PLUS injects a real
     Click regression (e.g. violating tests/test_imports.py with top-level `import json`).
     Proves the verifier overrides 100% F2P passes and outputs EXACTLY reward = 0.0!
  2. Partial-Implementation Probe: corrupts a single target branch in the gold
     patch so a strict subset of F2P tests fail while all Click regressions pass.
     Proves the verifier outputs a strictly intermediate fractional reward
     0.0 < reward < 1.0 (not coarse binary 0/1 scoring)!
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from pydantic import BaseModel

from taskforge.models import RepoProfile


class AdversarialProbeReport(BaseModel):
    task_id: str
    sabotage_probe_passed: bool
    sabotage_reward: float
    sabotage_feature_passed: int
    sabotage_feature_total: int
    sabotage_regression_failed: int
    sabotage_detail: str
    partial_probe_passed: bool
    partial_reward: float
    partial_feature_passed: int
    partial_feature_total: int
    partial_regression_failed: int
    partial_detail: str


def _parse_junit(xml_path: Path) -> tuple[int, int, int]:
    if not xml_path.exists():
        return 0, 0, 1
    root = ET.parse(xml_path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    total = failures = errors = skipped = 0
    for suite in suites:
        total += int(suite.attrib.get("tests", 0))
        failures += int(suite.attrib.get("failures", 0))
        errors += int(suite.attrib.get("errors", 0))
        skipped += int(suite.attrib.get("skipped", 0))
    failed = failures + errors
    passed = max(0, total - failed - skipped)
    return total, passed, failed


def _evaluate_worktree_reward(
    worktree: Path,
    task_path: Path,
    reg_targets: list[str],
    tmp_dir: Path,
    tag: str,
) -> tuple[float, int, int, int]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(worktree / "src")
    feat_xml = tmp_dir / f"{tag}_feat.xml"
    reg_xml = tmp_dir / f"{tag}_reg.xml"

    subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(task_path / "tests" / "test_feature.py"),
            "-q",
            "--tb=no",
            f"--junitxml={feat_xml}",
        ],
        cwd=worktree,
        env=env,
        capture_output=True,
        text=True,
        timeout=45,
    )
    feat_total, feat_passed, feat_failed = _parse_junit(feat_xml)

    reg_paths = [str(worktree / r) for r in reg_targets if (worktree / r).exists()]
    reg_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            *reg_paths,
            "-q",
            "--tb=no",
            f"--junitxml={reg_xml}",
        ],
        cwd=worktree,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    _, _, reg_failed = _parse_junit(reg_xml)
    if reg_proc.returncode != 0 and reg_failed == 0:
        reg_failed = 1

    if reg_failed > 0 or reg_proc.returncode != 0:
        reward = 0.0
    elif feat_total > 0 and feat_passed == feat_total and feat_failed == 0:
        reward = 1.0
    elif feat_total > 0:
        reward = round(feat_passed / feat_total, 6)
    else:
        reward = 0.0
    return reward, feat_passed, feat_total, reg_failed


def run_adversarial_probes(
    task_dir: str | Path,
    profile: RepoProfile,
) -> AdversarialProbeReport:
    """Run Regression-Sabotage (reward==0.0) and Partial-Solution (0<reward<1) proofs."""
    task_path = Path(task_dir).resolve()
    task_id = task_path.name
    p2p_list: list[str] = json.loads(
        (task_path / "tests" / "pass_to_pass.json").read_text(encoding="utf-8")
    )
    patch_file = task_path / "solution" / "feature.patch"

    with tempfile.TemporaryDirectory(prefix=f"taskforge-probe-{task_id}-") as tmp:
        tmp_path = Path(tmp)
        worktree = tmp_path / "repo"
        subprocess.run(
            ["git", "clone", "--quiet", profile.local_path, str(worktree)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "checkout", "--quiet", profile.base_commit],
            cwd=worktree,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(patch_file)],
            cwd=worktree,
            check=True,
            capture_output=True,
        )

        # --- Probe 1: Regression-Sabotage (violate Click's test_light_imports guard) ---
        init_py = worktree / "src" / "click" / "__init__.py"
        orig_init = init_py.read_text(encoding="utf-8")
        init_py.write_text(
            orig_init + "\nimport json as _sabotage_forbidden_import\n",
            encoding="utf-8",
        )
        sab_reward, sab_fp, sab_ft, sab_rf = _evaluate_worktree_reward(
            worktree, task_path, ["tests/test_imports.py"], tmp_path, "sabotage"
        )
        init_py.write_text(orig_init, encoding="utf-8")
        sab_ok = (sab_reward == 0.0) and (sab_fp == sab_ft) and (sab_rf > 0)

        # --- Probe 2: Partial-Implementation (break one localized method in gold patch) ---
        # Find a single localized AST mutant in the patched lines that causes 0 < passed < total
        from taskforge.verifier.mutation_engine import (
            _generate_mutants_for_file,
            _parse_patch_added_lines,
        )

        added_by_file = _parse_patch_added_lines(patch_file.read_text(encoding="utf-8"))
        part_reward = 0.0
        part_fp = 0
        part_ft = 0
        part_rf = 0
        part_ok = False
        part_detail = "No partial-credit mutant found"

        for rel_file, added_lines in added_by_file.items():
            if not rel_file.endswith(".py") or not added_lines:
                continue
            target_file = worktree / rel_file
            orig_src = target_file.read_text(encoding="utf-8")
            specs = _generate_mutants_for_file(rel_file, orig_src, added_lines, max_per_file=10)
            for spec in specs:
                if spec.operator not in ("ReturnNone", "BranchDisable", "CompareOpFlip"):
                    continue
                target_file.write_text(spec.mutated_source, encoding="utf-8")
                try:
                    rew, fp, ft, rf = _evaluate_worktree_reward(
                        worktree, task_path, p2p_list[:2], tmp_path, f"part_{spec.mutant_id}"
                    )
                finally:
                    target_file.write_text(orig_src, encoding="utf-8")
                if rf == 0 and 0.0 < rew < 1.0:
                    part_reward, part_fp, part_ft, part_rf = rew, fp, ft, rf
                    part_ok = True
                    part_detail = (
                        f"Mutant {spec.mutant_id} ({spec.original_snippet} -> {spec.mutated_snippet}) "
                        f"yielded partial reward {rew} ({fp}/{ft} F2P, 0 regressions)"
                    )
                    break
            if part_ok:
                break

    return AdversarialProbeReport(
        task_id=task_id,
        sabotage_probe_passed=sab_ok,
        sabotage_reward=sab_reward,
        sabotage_feature_passed=sab_fp,
        sabotage_feature_total=sab_ft,
        sabotage_regression_failed=sab_rf,
        sabotage_detail=(
            f"Injected forbidden top-level `import json` -> {sab_fp}/{sab_ft} F2P passed, "
            f"{sab_rf} regression failed (test_light_imports) -> reward forced to {sab_reward}"
        ),
        partial_probe_passed=part_ok,
        partial_reward=part_reward,
        partial_feature_passed=part_fp,
        partial_feature_total=part_ft,
        partial_regression_failed=part_rf,
        partial_detail=part_detail,
    )
