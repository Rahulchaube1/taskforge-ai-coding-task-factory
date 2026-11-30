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
    assert "/api/stream?action=" in html
    assert "EventSource" in html


def test_deep_anti_leakage_catches_verbatim_patch_leak_and_runtime_installs(tmp_path):
    tdir = tmp_path / "leaky-task"
    (tdir / "solution").mkdir(parents=True)
    (tdir / "tests").mkdir(parents=True)
    (tdir / "environment").mkdir(parents=True)
    (tdir / "solution" / "feature.patch").write_text(
        "+def secret_helper(x, y):\n"
        "+    total = x * 42 + y * 17\n"
        "+    adjusted = total + (x - y) * 3\n"
        "+    if adjusted > 99999:\n"
        "+        raise ValueError('overflow in secret_helper')\n"
        "+    return adjusted * 2 + 1\n",
        encoding="utf-8",
    )
    (tdir / "instruction.md").write_text(
        "# Spec\n"
        "def secret_helper(x, y):\n"
        "    total = x * 42 + y * 17\n"
        "    adjusted = total + (x - y) * 3\n"
        "    if adjusted > 99999:\n"
        "        raise ValueError('overflow in secret_helper')\n"
        "    return adjusted * 2 + 1\n",
        encoding="utf-8",
    )
    (tdir / "tests" / "test.sh").write_text("#!/bin/bash\npip install foo\n", encoding="utf-8")
    (tdir / "environment" / "Dockerfile").write_text("FROM python:3.12\n", encoding="utf-8")

    clean, notes = audit_anti_leakage(tdir)
    assert clean is False
    assert any("Verbatim solution code leak" in n for n in notes)
    assert any("pip install" in n for n in notes)


@pytest.mark.skipif(not CLICK_REPO.exists(), reason="Local Click baseline clone not present")
def test_autonomous_engine_self_repair_span_traces_and_mutation_hardening():
    from taskforge.discovery.llm_backend import LLMBackend
    from taskforge.synthesizer import (
        autonomous_discover_candidates,
        autonomous_harden_tests_from_mutants,
        autonomous_synthesize_task,
    )

    class _MockLiveLLM(LLMBackend):
        """Deterministic scripted LLM simulating realistic errors & self-repair."""

        def __init__(self) -> None:
            super().__init__(mode="litellm", model="mock-gpt-4o-autonomous")
            self.dev_calls = 0
            self.test_calls = 0

        @property
        def is_live_llm(self) -> bool:
            return True

        def complete(self, system_prompt: str, user_prompt: str) -> str | None:
            if "Propose" in user_prompt and "JSON array" in user_prompt:
                # 1 valid novel feature + 1 upstream-existing feature + 1 duplicate subsystem
                return json.dumps(
                    [
                        {
                            "task_id": "click-choice-dup-existing",
                            "title": "Existing case_sensitive",
                            "subsystem": "Parameters",
                            "difficulty": "medium",
                            "target_files": ["src/click/types.py"],
                            "new_public_symbols": ["case_sensitive"],
                            "variation_dimension": "duplicate",
                            "summary": "Already upstream",
                            "regression_test_files": ["tests/test_imports.py"],
                        },
                        {
                            "task_id": "click-echo-tag-helper",
                            "title": "Add click.format_tagged_line helper",
                            "subsystem": "Formatting",
                            "difficulty": "medium",
                            "target_files": ["src/click/utils.py"],
                            "new_public_symbols": ["format_tagged_line"],
                            "variation_dimension": "structured-output",
                            "summary": "Add format_tagged_line(tag, text) utility in click.utils",
                            "regression_test_files": ["tests/test_imports.py"],
                        },
                        {
                            "task_id": "click-formatting-dup-sub",
                            "title": "Second Formatting task",
                            "subsystem": "Formatting",
                            "difficulty": "medium",
                            "target_files": ["src/click/utils.py"],
                            "new_public_symbols": ["other_fmt_fn"],
                            "variation_dimension": "duplicate-subsystem",
                            "summary": "Duplicate subsystem should be rejected",
                            "regression_test_files": ["tests/test_imports.py"],
                        },
                    ]
                )

            if "Write a crystal-clear, black-box instruction.md" in user_prompt:
                return (
                    "# Add `click.utils.format_tagged_line(tag: str, message: str) -> str`\n\n"
                    "Return `f'[{tag.upper()}] {message}'`. Raise `ValueError` if `tag` is empty or whitespace."
                )

            if "search-and-replace edits" in user_prompt:
                self.dev_calls += 1
                if self.dev_calls == 1:
                    # Deliberate syntax error on attempt 1 -> triggers self-repair!
                    return json.dumps(
                        [
                            {
                                "file": "src/click/utils.py",
                                "search": "def _posixify(name: str) -> str:",
                                "replace": "def format_tagged_line(broken::\n\ndef _posixify(name: str) -> str:",
                            }
                        ]
                    )
                # Attempt 2: clean, AST-valid, zero-regression implementation
                assert "Previous attempt failed" in user_prompt
                return json.dumps(
                    [
                        {
                            "file": "src/click/utils.py",
                            "search": "def _posixify(name: str) -> str:",
                            "replace": (
                                "def format_tagged_line(tag: str, message: str) -> str:\n"
                                "    cleaned = tag.strip()\n"
                                "    if not cleaned:\n"
                                "        raise ValueError('tag must not be empty')\n"
                                "    return f'[{cleaned.upper()}] {message}'\n\n\n"
                                "def _posixify(name: str) -> str:"
                            ),
                        }
                    ]
                )

            if "Write a standalone pytest" in user_prompt:
                self.test_calls += 1
                if self.test_calls == 1:
                    # Attempt 1: trivially passes on unmodified baseline -> caught by nop guard!
                    return (
                        "```python\n"
                        "def test_trivial_a(): assert 1 == 1\n"
                        "def test_trivial_b(): assert 2 == 2\n"
                        "def test_trivial_c(): assert 3 == 3\n"
                        "```"
                    )
                # Attempt 2: genuine fail_to_pass tests
                assert "Baseline leakage detected" in user_prompt
                return (
                    "```python\n"
                    "import pytest\n"
                    "from click.utils import format_tagged_line\n\n"
                    "def test_basic_tag():\n"
                    "    assert format_tagged_line('info', 'hello') == '[INFO] hello'\n\n"
                    "def test_strips_whitespace():\n"
                    "    assert format_tagged_line(' warn ', 'disk') == '[WARN] disk'\n\n"
                    "def test_empty_tag_raises():\n"
                    "    with pytest.raises(ValueError):\n"
                    "        format_tagged_line('   ', 'msg')\n"
                    "```"
                )

            if "surviving mutants under these fault categories" in user_prompt:
                return (
                    "```python\n"
                    "import pytest\n"
                    "from click.utils import format_tagged_line\n\n"
                    "def test_basic_tag():\n"
                    "    assert format_tagged_line('info', 'hello') == '[INFO] hello'\n\n"
                    "def test_strips_whitespace():\n"
                    "    assert format_tagged_line(' warn ', 'disk') == '[WARN] disk'\n\n"
                    "def test_empty_tag_raises():\n"
                    "    with pytest.raises(ValueError):\n"
                    "        format_tagged_line('   ', 'msg')\n\n"
                    "def test_empty_string_tag_raises_hardened():\n"
                    "    with pytest.raises(ValueError):\n"
                    "        format_tagged_line('', 'msg')\n"
                    "```"
                )
            return None

    profile = analyze_repository(CLICK_REPO)
    mock_llm = _MockLiveLLM()

    # 1. Discovery + AST Rejection + Subsystem Dedup
    accepted, rejected = autonomous_discover_candidates(profile, mock_llm, count=3)
    assert len(accepted) == 1
    assert accepted[0].task_id == "click-echo-tag-helper"
    assert len(rejected) == 2

    # 2. Closed-Loop Self-Repair Synthesis + Span Tracing
    artifact, trace = autonomous_synthesize_task(accepted[0], profile, mock_llm, max_repair_attempts=3)
    assert artifact.patch_stats["lines_added"] >= 5
    assert len(artifact.fail_to_pass) == 3
    assert mock_llm.dev_calls == 2  # Failed syntax on 1, self-repaired on 2
    assert mock_llm.test_calls == 2  # Failed nop guard on 1, self-repaired on 2

    # Verify SpanRecord telemetry captured spec + retries + successes
    span_statuses = [(s.name, s.status) for s in trace.spans]
    assert ("spec_architect_blackbox", "OK") in span_statuses
    assert ("developer_patch_attempt_1", "RETRY") in span_statuses
    assert ("developer_patch_attempt_2", "OK") in span_statuses
    assert ("blind_test_agent_attempt_1", "RETRY") in span_statuses
    assert ("blind_test_agent_attempt_2", "OK") in span_statuses

    # 3. Closed-Loop Mutation Hardening
    hardened = autonomous_harden_tests_from_mutants(
        artifact.instruction_md,
        artifact.feature_test_code,
        ["UnaryNotDrop", "BranchDisable"],
        mock_llm,
    )
    assert "test_empty_string_tag_raises_hardened" in hardened


