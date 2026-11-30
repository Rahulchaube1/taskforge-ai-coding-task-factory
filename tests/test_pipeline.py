"""Unit and integration tests for the TaskForge AI Coding Task Factory pipeline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from taskforge.analyzer import analyze_repository, symbol_exists_in_repo
from taskforge.discovery import discover_features
from taskforge.packager import package_harbor_task
from taskforge.synthesizer import (
    build_instruction_md,
    synthesize_patch,
    synthesize_tests,
)
from taskforge.models import SynthesizedArtifact
from taskforge.verifier.mutation_engine import _parse_patch_added_lines
from taskforge.verifier.quality_gate import audit_anti_leakage

CLICK_REPO = Path("/home/antigravity/click-upstream")


@pytest.mark.skipif(not CLICK_REPO.exists(), reason="Local Click baseline clone not present")
def test_ast_analyzer_extracts_commit_modules_and_import_guard():
    profile = analyze_repository(CLICK_REPO)
    assert len(profile.base_commit) == 40
    assert profile.git_tag == "8.5.1"
    assert profile.repo_name == "pallets/click"
    assert len(profile.modules) >= 15
    assert len(profile.extension_points) == 6
    assert "json" not in profile.allowed_stdlib_imports
    assert "collections" in profile.allowed_stdlib_imports
    assert symbol_exists_in_repo(CLICK_REPO, "case_sensitive") is True
    assert symbol_exists_in_repo(CLICK_REPO, "exclusive_group") is False


@pytest.mark.skipif(not CLICK_REPO.exists(), reason="Local Click baseline clone not present")
def test_discovery_enforces_upstream_nonexistence_and_subsystem_variation():
    profile = analyze_repository(CLICK_REPO)
    accepted, rejected = discover_features(profile, max_tasks=6)
    assert len(accepted) == 6
    assert len({c.subsystem for c in accepted}) == 6

    rejected_ids = {r.task_id: r for r in rejected}
    assert "click-choice-case-insensitive" in rejected_ids
    assert rejected_ids["click-choice-case-insensitive"].upstream_exists is True
    assert "click-option-mutex-v2-reworded" in rejected_ids
    assert "Variation diversity" in (rejected_ids["click-option-mutex-v2-reworded"].rejection_reason or "")


@pytest.mark.skipif(not CLICK_REPO.exists(), reason="Local Click baseline clone not present")
def test_synthesizer_and_harbor_packager_produce_clean_anti_leakage_bundle(tmp_path):
    profile = analyze_repository(CLICK_REPO)
    accepted, _ = discover_features(profile, max_tasks=1)
    cand = accepted[0]

    instr = build_instruction_md(cand, profile)
    patch_diff, stats = synthesize_patch(cand, profile)
    test_code, f2p, p2p = synthesize_tests(cand, profile)

    assert stats["lines_added"] > 20
    assert len(f2p) >= 10
    assert len(p2p) >= 3

    artifact = SynthesizedArtifact(
        candidate=cand,
        instruction_md=instr,
        patch_diff=patch_diff,
        feature_test_code=test_code,
        fail_to_pass=f2p,
        pass_to_pass=p2p,
        patch_stats=stats,
    )
    task_dir = package_harbor_task(artifact, profile, tmp_path)

    # Required Harbor v0.25.x files
    for rel in (
        "instruction.md",
        "task.toml",
        "environment/Dockerfile",
        "solution/solve.sh",
        "solution/feature.patch",
        "tests/Dockerfile",
        "tests/test.sh",
        "tests/run_verifier.py",
        "tests/test_feature.py",
        "tests/fail_to_pass.json",
        "tests/pass_to_pass.json",
    ):
        assert (task_dir / rel).exists(), f"Missing {rel}"

    # Verify base_commit is recorded in task.toml
    toml_text = (task_dir / "task.toml").read_text(encoding="utf-8")
    assert profile.base_commit in toml_text
    assert 'environment_mode = "separate"' in toml_text

    # Verify fail_to_pass / pass_to_pass JSON validity
    assert json.loads((task_dir / "tests" / "fail_to_pass.json").read_text()) == f2p
    assert json.loads((task_dir / "tests" / "pass_to_pass.json").read_text()) == p2p

    # Anti-leakage audit must pass cleanly
    clean, notes = audit_anti_leakage(task_dir)
    assert clean is True, notes


def test_patch_added_lines_parser():
    sample_patch = (
        "diff --git a/src/click/foo.py b/src/click/foo.py\n"
        "--- a/src/click/foo.py\n"
        "+++ b/src/click/foo.py\n"
        "@@ -10,2 +10,4 @@ def f():\n"
        " context_line\n"
        "+added_1\n"
        "+added_2\n"
        " trailing\n"
    )
    added = _parse_patch_added_lines(sample_patch)
    assert added == {"src/click/foo.py": {11, 12}}


def test_autonomous_engine_json_extraction_and_ast_edit_guard(tmp_path):
    from taskforge.synthesizer.autonomous_engine import (
        _apply_search_replace_edits,
        _extract_json_block,
    )

    fenced = 'Here is the plan:\n```json\n[{"file": "a.py", "search": "x = 1", "replace": "x = 2"}]\n```'
    parsed = _extract_json_block(fenced)
    assert isinstance(parsed, list) and parsed[0]["replace"] == "x = 2"

    sample = tmp_path / "a.py"
    sample.write_text("x = 1\n", encoding="utf-8")
    modified = _apply_search_replace_edits(tmp_path, parsed)
    assert modified == ["a.py"]
    assert sample.read_text(encoding="utf-8") == "x = 2\n"

    # Syntax-invalid edit must be rejected by AST check before writing
    with pytest.raises(SyntaxError):
        _apply_search_replace_edits(
            tmp_path, [{"file": "a.py", "search": "x = 2", "replace": "def broken(:"}]
        )


def test_developer_workbench_renders_real_generated_tasks_and_probes():
    from taskforge.web import build_workbench_html

    repo_root = Path(__file__).resolve().parent.parent
    html = build_workbench_html(
        repo_root / "generated_tasks",
        repo_root / "validation_evidence",
        for_artifact_embed=False,
    )
    assert "click-option-mutex-requires" in html
    assert "solution/feature.patch" in html
    assert "Certified Feature Benchmarks" in html
    assert "/api/run-lint" in html

