"""Quality & anti-leakage gate enforcing Track 1 validity criteria."""

from __future__ import annotations

from pathlib import Path

from taskforge.models import (
    HarborTrialResult,
    MutationReport,
    QualityGateResult,
)


def audit_anti_leakage(task_dir: Path) -> tuple[bool, list[str]]:
    """Verify instruction.md is strictly black-box and leaks zero solution/test artifacts."""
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

    # Verify environment/Dockerfile does not leak feature tests
    env_df = task_dir / "environment" / "Dockerfile"
    if env_df.exists():
        df_text = env_df.read_text(encoding="utf-8")
        if "test_feature.py" in df_text or "feature.patch" in df_text:
            notes.append("environment/Dockerfile references feature tests or patch")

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
