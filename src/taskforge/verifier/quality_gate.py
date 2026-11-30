"""Quality & deep anti-leakage + Harbor bundle integrity gate for Track 1."""

from __future__ import annotations

import ast
import json
import re
import tomllib
from pathlib import Path

from taskforge.models import (
    HarborTrialResult,
    MutationReport,
    QualityGateResult,
)


def _extract_patch_added_code_lines(patch_text: str) -> list[str]:
    """Return normalized implementation-body lines added by solution/feature.patch.

    Excludes public function signature/parameter declarations (which belong in
    black-box API specifications) while catching leaked implementation logic.
    """
    sig_param_re = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*\s*:\s*[^=]+(?:=\s*[^,]+)?,?$")
    lines: list[str] = []
    for raw in patch_text.splitlines():
        if raw.startswith("+") and not raw.startswith("+++"):
            s = raw[1:].strip()
            if (
                len(s) >= 18
                and not s.startswith(("#", '"""', "'''", "def ", "class ", "@", ") ->"))
                and not sig_param_re.match(s)
            ):
                lines.append(s)
    return lines


def audit_anti_leakage(task_dir: Path) -> tuple[bool, list[str]]:
    """Deep black-box anti-leakage & Harbor v0.25.x structural integrity audit.

    Checks:
      1. Zero forbidden internal file/harness references in ``instruction.md``
      2. Zero verbatim multi-line solution patch code blocks leaked into ``instruction.md``
      3. Zero test/patch leakage in ``environment/Dockerfile``
      4. Zero runtime network installs (``pip install``/``curl``/``wget``/``git clone``) in ``tests/test.sh``
      5. Exact 1-to-1 AST alignment between ``tests/test_feature.py`` and ``tests/fail_to_pass.json``
      6. Strict ``task.toml`` schema (``1.4``, ``separate`` verifier, ``/app/src`` artifact, 40-char ``base_commit``)
    """
    notes: list[str] = []
    instr_path = task_dir / "instruction.md"
    if not instr_path.exists():
        return False, ["instruction.md is missing"]

    text = instr_path.read_text(encoding="utf-8")
    forbidden_markers = [
        ("diff --git", "Contains raw git diff header"),
        ("feature.patch", "References internal solution patch file"),
        ("solve.sh", "References internal oracle solve script"),
        ("test_feature.py", "References hidden verifier test module"),
        ("run_verifier.py", "References hidden verifier runner"),
        ("/logs/verifier/reward", "References internal verifier reward path"),
    ]
    for marker, reason in forbidden_markers:
        if marker in text:
            notes.append(f"Leak detected ({marker!r}): {reason}")

    # Check verbatim multi-line patch code block leakage (>= 4 consecutive added lines)
    patch_path = task_dir / "solution" / "feature.patch"
    if patch_path.exists():
        added = _extract_patch_added_code_lines(patch_path.read_text(encoding="utf-8"))
        instr_norm_lines = {ln.strip() for ln in text.splitlines() if ln.strip()}
        consecutive = 0
        for line in added:
            if line in instr_norm_lines:
                consecutive += 1
                if consecutive >= 4:
                    notes.append(
                        f"Verbatim solution code leak: >=4 consecutive added lines near {line[:60]!r}"
                    )
                    break
            else:
                consecutive = 0

    # Verify environment/Dockerfile does not leak feature tests or solution patch
    env_df = task_dir / "environment" / "Dockerfile"
    if env_df.exists():
        df_text = env_df.read_text(encoding="utf-8")
        if "test_feature.py" in df_text or "feature.patch" in df_text or "solve.sh" in df_text:
            notes.append("environment/Dockerfile references feature tests or solution files")

    # Verify tests/test.sh contains zero runtime downloads or package installs
    test_sh = task_dir / "tests" / "test.sh"
    if test_sh.exists():
        sh_text = test_sh.read_text(encoding="utf-8")
        for banned in ("pip install", "curl ", "wget ", "git clone", "apt-get "):
            if banned in sh_text:
                notes.append(f"tests/test.sh performs forbidden runtime fetch/install ({banned.strip()})")

    # Verify fail_to_pass.json matches AST test_* definitions in tests/test_feature.py 1-to-1
    f2p_path = task_dir / "tests" / "fail_to_pass.json"
    feat_path = task_dir / "tests" / "test_feature.py"
    if f2p_path.exists() and feat_path.exists():
        try:
            f2p = json.loads(f2p_path.read_text(encoding="utf-8"))
            tree = ast.parse(feat_path.read_text(encoding="utf-8"))
            ast_nodes = [
                f"test_feature.py::{n.name}"
                for n in tree.body
                if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
            ]
            if sorted(f2p) != sorted(ast_nodes):
                notes.append(
                    f"fail_to_pass.json ({len(f2p)}) out of sync with AST test functions ({len(ast_nodes)})"
                )
        except Exception as exc:
            notes.append(f"Test manifest AST verification error: {exc}")

    # Verify task.toml critical Harbor v0.25.x security & provenance fields
    toml_path = task_dir / "task.toml"
    if toml_path.exists():
        try:
            cfg = tomllib.loads(toml_path.read_text(encoding="utf-8"))
            if cfg.get("schema_version") != "1.4":
                notes.append(f"Unexpected task.toml schema_version: {cfg.get('schema_version')!r}")
            if cfg.get("verifier", {}).get("environment_mode") != "separate":
                notes.append("verifier.environment_mode must be 'separate' for tamper-proof grading")
            if "/app/src" not in (cfg.get("artifacts") or []):
                notes.append("artifacts must include '/app/src'")
            bc = str(cfg.get("metadata", {}).get("base_commit", ""))
            if not re.fullmatch(r"[0-9a-f]{40}", bc):
                notes.append(f"metadata.base_commit must be a 40-char git SHA (got {bc!r})")
        except Exception as exc:
            notes.append(f"Invalid task.toml: {exc}")

    return len(notes) == 0, notes


def evaluate_quality_gate(
    task_dir: str | Path,
    *,
    upstream_non_existent: bool,
    harbor_lint_clean: bool,
    harbor_lint_findings: list[str],
    nop_trial: HarborTrialResult | None,
    oracle_trial: HarborTrialResult | None,
    mutation_report: MutationReport | None,
    min_mutation_kill_rate: float = 85.0,
) -> QualityGateResult:
    """Evaluate all automated Track 1 quality, integrity, and adversarial gates."""
    anti_clean, anti_notes = audit_anti_leakage(Path(task_dir))

    nop_valid = (
        nop_trial is not None
        and nop_trial.reward == 0.0
        and nop_trial.regression_failed == 0
    )
    oracle_valid = (
        oracle_trial is not None
        and oracle_trial.reward == 1.0
        and oracle_trial.regression_failed == 0
        and oracle_trial.feature_total > 0
        and oracle_trial.feature_passed == oracle_trial.feature_total
    )
    mutation_met = (
        mutation_report is not None
        and mutation_report.total_mutants > 0
        and mutation_report.kill_rate >= min_mutation_kill_rate
    )

    passed = all(
        [
            upstream_non_existent,
            anti_clean,
            harbor_lint_clean,
            nop_valid,
            oracle_valid,
            mutation_met,
        ]
    )

    return QualityGateResult(
        upstream_non_existent=upstream_non_existent,
        anti_leakage_clean=anti_clean,
        anti_leakage_notes=anti_notes,
        harbor_lint_clean=harbor_lint_clean,
        harbor_lint_findings=harbor_lint_findings,
        nop_reward_valid=nop_valid,
        oracle_reward_valid=oracle_valid,
        mutation_threshold_met=mutation_met,
        passed=passed,
    )
