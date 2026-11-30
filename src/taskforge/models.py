"""Core Pydantic schemas for the TaskForge AI pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class Difficulty(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ModuleNode(BaseModel):
    module_name: str
    rel_path: str
    line_count: int
    classes: list[str] = Field(default_factory=list)
    functions: list[str] = Field(default_factory=list)
    methods_by_class: dict[str, list[str]] = Field(default_factory=dict)
    internal_imports: list[str] = Field(default_factory=list)
    external_imports: list[str] = Field(default_factory=list)
    class_bases: dict[str, list[str]] = Field(default_factory=dict)


class ExtensionPoint(BaseModel):
    name: str
    subsystem: str
    module: str
    symbol: str
    kind: str
    rationale: str


class RepoProfile(BaseModel):
    repo_name: str
    repo_url: str
    local_path: str
    base_commit: str
    git_tag: str | None = None
    license_id: str = "BSD-3-Clause"
    python_requires: str = ">=3.10"
    modules: list[ModuleNode] = Field(default_factory=list)
    dependency_edges: list[tuple[str, str]] = Field(default_factory=list)
    extension_points: list[ExtensionPoint] = Field(default_factory=list)
    allowed_stdlib_imports: list[str] = Field(default_factory=list)
    test_files: list[str] = Field(default_factory=list)
    total_loc: int = 0
    analyzed_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class FeatureCandidate(BaseModel):
    task_id: str
    title: str
    subsystem: str
    difficulty: Difficulty
    target_files: list[str]
    new_public_symbols: list[str]
    variation_dimension: str
    summary: str
    regression_test_files: list[str] = Field(default_factory=list)
    upstream_exists: bool = False
    rejected: bool = False
    rejection_reason: str | None = None
    backend_used: str = "ast-deterministic"


class SynthesizedArtifact(BaseModel):
    candidate: FeatureCandidate
    instruction_md: str
    patch_diff: str
    feature_test_code: str
    fail_to_pass: list[str]
    pass_to_pass: list[str]
    patch_stats: dict[str, int] = Field(default_factory=dict)


class HarborTrialResult(BaseModel):
    agent: str
    command: str
    exit_code: int
    reward: float | None = None
    duration_sec: float
    job_dir: str
    feature_passed: int = 0
    feature_total: int = 0
    regression_passed: int = 0
    regression_failed: int = 0
    stdout_tail: str = ""
    error: str | None = None


class MutantOutcome(BaseModel):
    mutant_id: str
    file_path: str
    line_no: int
    operator: str
    original_snippet: str
    mutated_snippet: str
    killed: bool
    killing_test: str | None = None
    duration_sec: float = 0.0


class MutationReport(BaseModel):
    task_id: str
    total_mutants: int
    killed_mutants: int
    survived_mutants: int
    kill_rate: float
    outcomes: list[MutantOutcome] = Field(default_factory=list)


class QualityGateResult(BaseModel):
    upstream_non_existent: bool
    anti_leakage_clean: bool
    anti_leakage_notes: list[str] = Field(default_factory=list)
    harbor_lint_clean: bool
    harbor_lint_findings: list[str] = Field(default_factory=list)
    nop_reward_valid: bool
    oracle_reward_valid: bool
    mutation_threshold_met: bool
    passed: bool


class TaskCertificate(BaseModel):
    task_id: str
    title: str
    subsystem: str
    difficulty: Difficulty
    variation_dimension: str
    repo_url: str
    base_commit: str
    task_dir: str
    fail_to_pass_count: int
    pass_to_pass_count: int
    patch_lines_added: int
    patch_lines_removed: int
    nop_trial: HarborTrialResult | None = None
    oracle_trial: HarborTrialResult | None = None
    mutation_report: MutationReport | None = None
    quality_gate: QualityGateResult | None = None
    stage_timings_ms: dict[str, float] = Field(default_factory=dict)
    generated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class PipelineRunSummary(BaseModel):
    pipeline_version: str = "1.0.0"
    repo_profile: RepoProfile
    certificates: list[TaskCertificate] = Field(default_factory=list)
    rejected_candidates: list[FeatureCandidate] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    completed_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
