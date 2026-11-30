"""100% Original Multi-Agent Autonomous Feature-Synthesis & Self-Repair Engine.

Zero dependency on external task-generation frameworks (no SWE-smith / Mutmut).
Implements strict role isolation and closed-loop repair:
  1. Discovery Agent     -> Proposes novel features grounded in RepoProfile AST
  2. Spec Architect      -> Writes black-box instruction.md (anti-leakage audited)
  3. Developer Agent     -> Applies edits in isolated git worktree + self-repairs
                            against AST syntax & Click regression suite
  4. Blind Test Agent    -> Sees ONLY instruction.md (never the patch), writes
                            pytest + Hypothesis tests, self-repairs baseline leakage
  5. Mutation Hardener   -> Feeds surviving AST mutant gaps back to Test Agent
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from taskforge.analyzer import symbol_exists_in_repo
from taskforge.discovery.llm_backend import (
    DEVELOPER_SYSTEM_PROMPT,
    DISCOVERY_SYSTEM_PROMPT,
    LLMBackend,
    TEST_GEN_SYSTEM_PROMPT,
)
from taskforge.models import Difficulty, FeatureCandidate, RepoProfile, SynthesizedArtifact


@dataclass
class RepairAttemptLog:
    stage: str
    attempt: int
    succeeded: bool
    diagnostic: str


@dataclass
class SpanRecord:
    span_id: str
    parent_span_id: str | None
    name: str
    kind: str  # AGENT | TOOL | GATE | VERIFIER
    start_ms: float
    duration_ms: float
    status: str  # OK | ERROR | RETRY
    inputs: dict = field(default_factory=dict)
    outputs: dict = field(default_factory=dict)
    scores: dict = field(default_factory=dict)


@dataclass
class AutonomousSynthesisTrace:
    task_id: str
    model: str
    repairs: list[RepairAttemptLog] = field(default_factory=list)
    spans: list[SpanRecord] = field(default_factory=list)


def _extract_json_block(text: str) -> dict | list:
    """Extract a JSON object or array from raw or markdown-fenced LLM output."""
    fenced = re.search(r"```(?:json)?\s*\n(.*?)\n```", text, flags=re.DOTALL)
    raw = fenced.group(1) if fenced else text.strip()
    return json.loads(raw)


def _extract_code_block(text: str, lang: str = "python") -> str:
    fenced = re.search(rf"```(?:{lang})?\s*\n(.*?)\n```", text, flags=re.DOTALL)
    return fenced.group(1).strip() + "\n" if fenced else text.strip() + "\n"


def _apply_search_replace_edits(worktree: Path, edits: list[dict[str, str]]) -> list[str]:
    """Apply structured {file, search, replace} edits inside an isolated worktree."""
    modified: list[str] = []
    for edit in edits:
        rel = edit["file"].lstrip("/")
        target = worktree / rel
        if not target.exists():
            raise FileNotFoundError(f"Target file not found in worktree: {rel}")
        content = target.read_text(encoding="utf-8")
        search = edit["search"]
        replace = edit["replace"]
        occurrences = content.count(search)
        if occurrences != 1:
            raise ValueError(
                f"Anchor mismatch in {rel}: expected 1 occurrence, found {occurrences}"
            )
        new_content = content.replace(search, replace, 1)
        if rel.endswith(".py"):
            ast.parse(new_content)
        target.write_text(new_content, encoding="utf-8")
        if rel not in modified:
            modified.append(rel)
    return modified


def autonomous_discover_candidates(
    profile: RepoProfile,
    backend: LLMBackend,
    *,
    count: int = 5,
) -> tuple[list[FeatureCandidate], list[FeatureCandidate]]:
    """Use the live LLM Discovery Agent to propose novel features verified against the AST."""
    if not backend.is_live_llm:
        raise RuntimeError("autonomous_discover_candidates requires an active LLM backend.")

    module_summary = [
        {
            "module": m.module_name,
            "path": m.rel_path,
            "loc": m.line_count,
            "classes": m.classes[:10],
            "functions": m.functions[:10],
        }
        for m in profile.modules
    ]
    prompt = (
        f"Repository: {profile.repo_name} @ {profile.base_commit} (tag={profile.git_tag})\n"
        f"Allowed top-level stdlib imports (test_imports.py): {profile.allowed_stdlib_imports}\n"
        f"Modules:\n{json.dumps(module_summary, indent=2)}\n\n"
        f"Propose {count + 2} distinct, hard, realistic NEW feature-development tasks.\n"
        "Rules:\n"
        "- No bug fixes. Features must NOT exist upstream.\n"
        "- Every task must target a DIFFERENT subsystem and behavioral contract.\n"
        "- Return strictly a JSON array of objects with keys: "
        "task_id, title, subsystem, difficulty ('medium'|'hard'), target_files (list), "
        "new_public_symbols (list), variation_dimension, summary, regression_test_files (list)."
    )
    raw = backend.complete(DISCOVERY_SYSTEM_PROMPT, prompt)
    if not raw:
        raise RuntimeError("LLM Discovery Agent returned an empty response.")

    proposals = _extract_json_block(raw)
    if not isinstance(proposals, list):
        raise ValueError("Discovery Agent output must be a JSON array.")

    repo_root = Path(profile.local_path)
    existing_tests = set(profile.test_files)
    accepted: list[FeatureCandidate] = []
    rejected: list[FeatureCandidate] = []
    used_subsystems: set[str] = set()

    for item in proposals:
        syms = list(item.get("new_public_symbols", []))
        sub = str(item.get("subsystem", "Core"))
        reg_files = [
            f for f in item.get("regression_test_files", []) if f in existing_tests
        ] or profile.test_files[:5]
        diff_raw = str(item.get("difficulty", "hard")).lower()
        difficulty = Difficulty(diff_raw) if diff_raw in ("easy", "medium", "hard") else Difficulty.HARD

        existing_syms = [s for s in syms if symbol_exists_in_repo(repo_root, s)]
        if existing_syms:
            rejected.append(
                FeatureCandidate(
                    task_id=str(item["task_id"]),
                    title=str(item["title"]),
                    subsystem=sub,
                    difficulty=difficulty,
                    target_files=list(item.get("target_files", [])),
                    new_public_symbols=syms,
                    variation_dimension=str(item.get("variation_dimension", "")),
                    summary=str(item.get("summary", "")),
                    regression_test_files=reg_files,
                    upstream_exists=True,
                    rejected=True,
                    rejection_reason=f"AST upstream gate failed: {existing_syms} already exist.",
                    backend_used=f"litellm:{backend.model}",
                )
            )
            continue

        if sub in used_subsystems:
            rejected.append(
                FeatureCandidate(
                    task_id=str(item["task_id"]),
                    title=str(item["title"]),
                    subsystem=sub,
                    difficulty=difficulty,
                    target_files=list(item.get("target_files", [])),
                    new_public_symbols=syms,
                    variation_dimension=str(item.get("variation_dimension", "")),
                    summary=str(item.get("summary", "")),
                    regression_test_files=reg_files,
                    upstream_exists=False,
                    rejected=True,
                    rejection_reason=f"Variation diversity gate failed: subsystem '{sub}' already covered.",
                    backend_used=f"litellm:{backend.model}",
                )
            )
            continue

        if len(accepted) >= count:
            continue

        used_subsystems.add(sub)
        accepted.append(
            FeatureCandidate(
                task_id=str(item["task_id"]),
                title=str(item["title"]),
                subsystem=sub,
                difficulty=difficulty,
                target_files=list(item.get("target_files", [])),
                new_public_symbols=syms,
                variation_dimension=str(item.get("variation_dimension", "")),
                summary=str(item.get("summary", "")),
                regression_test_files=reg_files,
                upstream_exists=False,
                rejected=False,
                backend_used=f"litellm:{backend.model}",
            )
        )

    return accepted, rejected


def autonomous_synthesize_task(
    candidate: FeatureCandidate,
    profile: RepoProfile,
    backend: LLMBackend,
    *,
    max_repair_attempts: int = 3,
) -> tuple[SynthesizedArtifact, AutonomousSynthesisTrace]:
    """Run the full closed-loop Spec -> Developer (self-repair) -> Blind Test Agent pipeline."""
    if not backend.is_live_llm:
        raise RuntimeError("autonomous_synthesize_task requires an active LLM backend.")

    trace = AutonomousSynthesisTrace(
        task_id=candidate.task_id, model=backend.model or "unknown"
    )

    t_pipeline_start = time.perf_counter()

    # 1. Spec Architect Agent (black-box instruction.md)
    t_spec_start = time.perf_counter()
    spec_prompt = (
        f"Write a crystal-clear, black-box instruction.md specification for:\n"
        f"- Task ID: {candidate.task_id}\n"
        f"- Title: {candidate.title}\n"
        f"- Subsystem: {candidate.subsystem}\n"
        f"- New Public Symbols: {candidate.new_public_symbols}\n"
        f"- Summary: {candidate.summary}\n"
        f"- Repository: {profile.repo_name} @ {profile.base_commit}\n"
        f"- Allowed top-level stdlib imports: {profile.allowed_stdlib_imports}\n\n"
        "Include exact signatures, edge cases, error semantics, backward-compatibility rules, "
        "and usage examples. Do NOT mention patches, solve.sh, or hidden test files."
    )
    instruction_md = backend.complete(DISCOVERY_SYSTEM_PROMPT, spec_prompt) or ""
    if not instruction_md.strip():
        raise RuntimeError(f"Spec Architect returned empty instruction.md for {candidate.task_id}")
    trace.spans.append(
        SpanRecord(
            span_id="spec-1",
            parent_span_id="root",
            name="spec_architect_blackbox",
            kind="AGENT",
            start_ms=round((t_spec_start - t_pipeline_start) * 1000.0, 2),
            duration_ms=round((time.perf_counter() - t_spec_start) * 1000.0, 2),
            status="OK",
            inputs={"task_id": candidate.task_id, "subsystem": candidate.subsystem},
            outputs={"instruction_bytes": len(instruction_md)},
        )
    )

    # 2. Developer Implementation Agent + Iterative Self-Repair Loop in isolated git worktree
    with tempfile.TemporaryDirectory(prefix=f"taskforge-auto-{candidate.task_id}-") as tmp:
        worktree = Path(tmp) / "repo"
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

        # Provide relevant file excerpts to Developer Agent
        file_context = {}
        for rel in candidate.target_files:
            p = worktree / rel
            if p.exists():
                file_context[rel] = p.read_text(encoding="utf-8")[:18000]

        patch_diff = ""
        last_error = ""
        env = os.environ.copy()
        env["PYTHONPATH"] = str(worktree / "src")
        base_env = os.environ.copy()
        base_env["PYTHONPATH"] = str(Path(profile.local_path) / "src")

        for attempt in range(1, max_repair_attempts + 1):
            t_dev_start = time.perf_counter()
            subprocess.run(
                ["git", "checkout", "--quiet", "--", "."],
                cwd=worktree,
                check=True,
                capture_output=True,
            )
            dev_prompt = (
                f"Implement the following feature specification in {profile.repo_name}:\n\n"
                f"{instruction_md}\n\n"
                f"Target files:\n{json.dumps(file_context)}\n\n"
                "Return strictly a JSON array of search-and-replace edits: "
                "[{\"file\": \"src/click/...\", \"search\": \"exact existing snippet\", \"replace\": \"updated snippet\"}].\n"
                "Respect lazy stdlib imports (do not violate tests/test_imports.py)."
            )
            if last_error:
                dev_prompt += f"\n\nPrevious attempt failed with:\n{last_error}\nFix the issue cleanly."

            raw_edits = backend.complete(DEVELOPER_SYSTEM_PROMPT, dev_prompt) or ""
            try:
                edits = _extract_json_block(raw_edits)
                if not isinstance(edits, list) or not edits:
                    raise ValueError("Developer Agent returned no edits.")
                _apply_search_replace_edits(worktree, edits)

                # Run Click regression subset to verify zero regressions
                reg_targets = [
                    str(worktree / f)
                    for f in candidate.regression_test_files
                    if (worktree / f).exists()
                ]
                proc = subprocess.run(
                    [sys.executable, "-m", "pytest", *reg_targets, "-x", "-q", "--tb=short"],
                    cwd=worktree,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=90,
                )
                if proc.returncode != 0:
                    raise RuntimeError(f"Regression suite failed:\n{proc.stdout[-1500:]}\n{proc.stderr[-500:]}")

                patch_diff = subprocess.run(
                    ["git", "diff", "--no-color"],
                    cwd=worktree,
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                if not patch_diff.strip():
                    raise RuntimeError("Empty git diff after edits.")

                trace.repairs.append(
                    RepairAttemptLog("developer_patch", attempt, True, "Applied cleanly & passed regressions")
                )
                trace.spans.append(
                    SpanRecord(
                        span_id=f"dev-{attempt}",
                        parent_span_id="root",
                        name=f"developer_patch_attempt_{attempt}",
                        kind="AGENT",
                        start_ms=round((t_dev_start - t_pipeline_start) * 1000.0, 2),
                        duration_ms=round((time.perf_counter() - t_dev_start) * 1000.0, 2),
                        status="OK",
                        inputs={"target_files": candidate.target_files, "attempt": attempt},
                        outputs={"diff_bytes": len(patch_diff)},
                        scores={"regression_clean": 1.0},
                    )
                )
                break
            except Exception as exc:
                last_error = str(exc)
                trace.repairs.append(
                    RepairAttemptLog("developer_patch", attempt, False, last_error[:300])
                )
                trace.spans.append(
                    SpanRecord(
                        span_id=f"dev-{attempt}",
                        parent_span_id="root",
                        name=f"developer_patch_attempt_{attempt}",
                        kind="AGENT",
                        start_ms=round((t_dev_start - t_pipeline_start) * 1000.0, 2),
                        duration_ms=round((time.perf_counter() - t_dev_start) * 1000.0, 2),
                        status="RETRY",
                        inputs={"target_files": candidate.target_files, "attempt": attempt},
                        outputs={"error": last_error[:240]},
                        scores={"regression_clean": 0.0},
                    )
                )
        else:
            raise RuntimeError(
                f"Developer Agent failed after {max_repair_attempts} repair attempts: {last_error}"
            )

        # 3. Blind Independent Test Agent (strictly NEVER sees patch_diff!)
        test_code = ""
        test_error = ""
        test_file = Path(tmp) / "test_feature.py"

        for attempt in range(1, max_repair_attempts + 1):
            t_test_start = time.perf_counter()
            t_prompt = (
                f"Write a standalone pytest + Hypothesis test file for this specification.\n"
                f"IMPORTANT: Every test function MUST fail on unmodified {profile.repo_name}@{profile.base_commit[:12]} "
                f"and pass on a compliant implementation.\n\n{instruction_md}"
            )
            if test_error:
                t_prompt += f"\n\nPrevious test suite failed validation:\n{test_error}\nFix it."

            raw_tests = backend.complete(TEST_GEN_SYSTEM_PROMPT, t_prompt) or ""
            try:
                candidate_code = _extract_code_block(raw_tests, "python")
                tree = ast.parse(candidate_code)
                f2p = [
                    f"test_feature.py::{n.name}"
                    for n in tree.body
                    if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
                ]
                if len(f2p) < 3:
                    raise ValueError(f"Expected >= 3 test functions, got {len(f2p)}")
                test_file.write_text(candidate_code, encoding="utf-8")

                # Verify tests FAIL on unmodified baseline (nop guard)
                proc_nop = subprocess.run(
                    [sys.executable, "-m", "pytest", str(test_file), "-q", "--tb=no"],
                    cwd=profile.local_path,
                    env=base_env,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if proc_nop.returncode == 0:
                    raise RuntimeError(
                        "Baseline leakage detected: generated tests passed on unmodified baseline (expected fail_to_pass)."
                    )

                # Verify tests PASS on patched worktree (oracle guard)
                proc_ora = subprocess.run(
                    [sys.executable, "-m", "pytest", str(test_file), "-q", "--tb=short"],
                    cwd=worktree,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if proc_ora.returncode != 0:
                    raise RuntimeError(f"Tests failed on oracle patch:\n{proc_ora.stdout[-1500:]}")

                test_code = candidate_code
                trace.repairs.append(
                    RepairAttemptLog(
                        "independent_tests",
                        attempt,
                        True,
                        f"{len(f2p)} tests failed baseline & passed oracle",
                    )
                )
                trace.spans.append(
                    SpanRecord(
                        span_id=f"test-{attempt}",
                        parent_span_id="root",
                        name=f"blind_test_agent_attempt_{attempt}",
                        kind="AGENT",
                        start_ms=round((t_test_start - t_pipeline_start) * 1000.0, 2),
                        duration_ms=round((time.perf_counter() - t_test_start) * 1000.0, 2),
                        status="OK",
                        inputs={"spec_bytes": len(instruction_md), "patch_hidden": True, "attempt": attempt},
                        outputs={"test_count": len(f2p)},
                        scores={"nop_fails": 1.0, "oracle_passes": 1.0},
                    )
                )
                break
            except Exception as exc:
                test_error = str(exc)
                trace.repairs.append(
                    RepairAttemptLog("independent_tests", attempt, False, test_error[:300])
                )
                trace.spans.append(
                    SpanRecord(
                        span_id=f"test-{attempt}",
                        parent_span_id="root",
                        name=f"blind_test_agent_attempt_{attempt}",
                        kind="AGENT",
                        start_ms=round((t_test_start - t_pipeline_start) * 1000.0, 2),
                        duration_ms=round((time.perf_counter() - t_test_start) * 1000.0, 2),
                        status="RETRY",
                        inputs={"spec_bytes": len(instruction_md), "patch_hidden": True, "attempt": attempt},
                        outputs={"error": test_error[:240]},
                        scores={"oracle_passes": 0.0},
                    )
                )
        else:
            raise RuntimeError(
                f"Independent Test Agent failed after {max_repair_attempts} attempts: {test_error}"
            )

    lines_added = sum(
        1 for line in patch_diff.splitlines() if line.startswith("+") and not line.startswith("+++")
    )
    lines_removed = sum(
        1 for line in patch_diff.splitlines() if line.startswith("-") and not line.startswith("---")
    )
    tree = ast.parse(test_code)
    f2p = [
        f"test_feature.py::{n.name}"
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
    ]

    artifact = SynthesizedArtifact(
        candidate=candidate,
        instruction_md=instruction_md,
        patch_diff=patch_diff,
        feature_test_code=test_code,
        fail_to_pass=f2p,
        pass_to_pass=list(candidate.regression_test_files),
        patch_stats={
            "files_changed": len(candidate.target_files),
            "lines_added": lines_added,
            "lines_removed": lines_removed,
        },
    )
    return artifact, trace


def autonomous_harden_tests_from_mutants(
    instruction_md: str,
    existing_test_code: str,
    surviving_operators: list[str],
    backend: LLMBackend,
) -> str:
    """Closed-loop mutation-feedback test hardener (zero patch leakage).

    Abstracts surviving AST mutant categories into black-box behavioral gaps and
    asks the Blind Test Agent to append additional edge-case tests.
    """
    if not backend.is_live_llm or not surviving_operators:
        return existing_test_code
    prompt = (
        "Our AST mutation tester detected surviving mutants under these fault categories "
        f"(without revealing implementation code): {sorted(set(surviving_operators))}.\n\n"
        f"Specification:\n{instruction_md}\n\n"
        f"Existing tests:\n```python\n{existing_test_code}\n```\n\n"
        "Return the complete updated Python test file with stronger boundary, negative-input, "
        "and edge-case assertions targeting those fault classes."
    )
    raw = backend.complete(TEST_GEN_SYSTEM_PROMPT, prompt)
    if not raw:
        return existing_test_code
    updated = _extract_code_block(raw, "python")
    ast.parse(updated)
    return updated
