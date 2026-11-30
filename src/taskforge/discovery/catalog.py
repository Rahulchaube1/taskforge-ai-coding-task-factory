"""AST-grounded feature discovery & variation taxonomy engine."""

from __future__ import annotations

from pathlib import Path

from taskforge.analyzer import symbol_exists_in_repo
from taskforge.discovery.llm_backend import LLMBackend, get_backend
from taskforge.models import Difficulty, FeatureCandidate, RepoProfile


def _candidate_blueprints() -> list[dict]:
    """Candidate feature blueprints anchored to Click extension points.

    Includes both novel high-difficulty candidates across 6 distinct subsystems
    and intentional negative-control candidates to exercise automated rejection gates.
    """
    return [
        {
            "task_id": "click-option-mutex-requires",
            "title": "Declarative Option Mutual Exclusion Groups & Dependency Requirements",
            "subsystem": "Parameter Validation & Help Metadata",
            "extension_point": "option-constraint-lifecycle",
            "difficulty": Difficulty.HARD,
            "target_files": ["src/click/core.py", "src/click/types.py"],
            "new_public_symbols": ["exclusive_group", "requires"],
            "variation_dimension": "cross-parameter constraint graph & source-aware CLI/envvar validation",
            "summary": (
                "Add declarative `exclusive_group` and `requires` constraints to `click.Option` "
                "with source-aware validation in `Command.parse_args`, deterministic `UsageError` "
                "reporting, help metadata annotations, and backward-compatible `to_info_dict()`."
            ),
            "regression_test_files": [
                "tests/test_options.py",
                "tests/test_info_dict.py",
                "tests/test_imports.py",
                "tests/test_formatting.py",
                "tests/test_defaults.py",
                "tests/test_basic.py",
            ],
        },
        {
            "task_id": "click-param-type-duration",
            "title": "Compound Human-Readable Duration ParamType with Bounds, Clamping & Completion",
            "subsystem": "Type System & Shell Completion",
            "extension_point": "param-type-hierarchy",
            "difficulty": Difficulty.HARD,
            "target_files": ["src/click/types.py", "src/click/__init__.py"],
            "new_public_symbols": ["Duration", "DURATION"],
            "variation_dimension": "compound unit parser, timedelta range clamping & prefix-aware completion",
            "summary": (
                "Add a first-class `click.Duration` (`click.DURATION`) ParamType parsing compound "
                "and fractional human-readable durations (`1h30m`, `500ms`, `2d 4h`, bare default_unit) "
                "into `datetime.timedelta`, with `min`/`max` bounds, `clamp`, `allow_negative`, "
                "`to_info_dict()`, and numeric-prefix `shell_complete()`."
            ),
            "regression_test_files": [
                "tests/test_imports.py",
                "tests/test_info_dict.py",
                "tests/test_shell_completion.py",
                "tests/test_options.py",
                "tests/test_types/test_datetime.py",
                "tests/test_types/test_number_range.py",
            ],
        },
        {
            "task_id": "click-group-command-aliases",
            "title": "First-Class Group Command Aliases with Collision Guard, Normalization & Completion",
            "subsystem": "Group Command Routing & Completion",
            "extension_point": "group-command-dispatch",
            "difficulty": Difficulty.HARD,
            "target_files": ["src/click/core.py"],
            "new_public_symbols": ["resolve_alias", "get_aliases"],
            "variation_dimension": "command dispatch routing, alias collision invariants, help & fuzzy matching",
            "summary": (
                "Support `aliases` in `Group.add_command()`, `Group.command()`, and `Group.group()`, "
                "with collision detection, `token_normalize_func` support, `CommandCollection` and "
                "chained-group dispatch, deduplicated help formatting (`cmd (a, b)`), fuzzy suggestions "
                "including aliases, and alias-aware shell completion."
            ),
            "regression_test_files": [
                "tests/test_commands.py",
                "tests/test_command_decorators.py",
                "tests/test_chain.py",
                "tests/test_normalization.py",
                "tests/test_info_dict.py",
                "tests/test_shell_completion.py",
                "tests/test_imports.py",
            ],
        },
        {
            "task_id": "click-config-file-default-map",
            "title": "Hierarchical JSON/TOML/INI Configuration Loader & Declarative config_option",
            "subsystem": "Context Lifecycle & Config Precedence",
            "extension_point": "context-default-map-loader",
            "difficulty": Difficulty.HARD,
            "target_files": ["src/click/core.py", "src/click/decorators.py", "src/click/__init__.py"],
            "new_public_symbols": ["load_default_map", "config_option"],
            "variation_dimension": "multi-format config ingestion, recursive key normalization & precedence layering",
            "summary": (
                "Add `Context.load_default_map()` and eager `click.config_option()` decorator "
                "supporting JSON, TOML (stdlib `tomllib`), and INI files with section extraction, "
                "recursive hyphen-to-underscore normalization, deep-merge strategies "
                "(`override`, `preserve_existing`, `replace`), and strict CLI > envvar > config precedence."
            ),
            "regression_test_files": [
                "tests/test_context.py",
                "tests/test_defaults.py",
                "tests/test_commands.py",
                "tests/test_options.py",
                "tests/test_imports.py",
            ],
        },
        {
            "task_id": "click-command-cli-schema-export",
            "title": "Machine-Readable JSON-Schema CLI Introspection & Eager schema_option",
            "subsystem": "CLI Introspection & Schema Serialization",
            "extension_point": "command-schema-introspection",
            "difficulty": Difficulty.HARD,
            "target_files": ["src/click/core.py", "src/click/decorators.py", "src/click/__init__.py"],
            "new_public_symbols": ["to_cli_schema", "schema_option"],
            "variation_dimension": "recursive AST/command-tree serialization & ParamType-to-JSON-Schema mapping",
            "summary": (
                "Add `Command.to_cli_schema()` / `Group.to_cli_schema()` mapping Click commands, "
                "options, arguments, nested subcommands (with `include_hidden` and `max_depth`), "
                "and every built-in `ParamType` (including ranges, choices, tuples, paths, dates, "
                "multiples) into JSON-Schema-aligned descriptors, plus eager `click.schema_option()`."
            ),
            "regression_test_files": [
                "tests/test_info_dict.py",
                "tests/test_commands.py",
                "tests/test_options.py",
                "tests/test_arguments.py",
                "tests/test_imports.py",
            ],
        },
        {
            "task_id": "click-testing-runner-assertions",
            "title": "Structured CliRunner Batch Invocation, Timing & Fluent Result Assertions",
            "subsystem": "Testing Harness & Stream Assertions",
            "extension_point": "testing-runner-harness",
            "difficulty": Difficulty.MEDIUM,
            "target_files": ["src/click/testing.py"],
            "new_public_symbols": ["invoke_many", "assert_ok", "assert_error", "plain_output"],
            "variation_dimension": "test harness ergonomics, ANSI-stripped stream assertions & batch orchestration",
            "summary": (
                "Enhance `click.testing.Result` with `plain_output`/`plain_stdout`/`plain_stderr`, "
                "`json(strip_ansi=False)`, `duration_ms`, `argv`, fluent `assert_ok()` and "
                "`assert_error()`, and add `CliRunner.invoke_many()` with `stop_on_error` and "
                "non-mutating `shared_env` propagation."
            ),
            "regression_test_files": [
                "tests/test_testing.py",
                "tests/test_imports.py",
                "tests/test_basic.py",
            ],
        },
        # --- Negative-control candidates exercised by automated Quality/Novelty Gates ---
        {
            "task_id": "click-choice-case-insensitive",
            "title": "Case-Insensitive Choice Parameter Matching",
            "subsystem": "Type System & Shell Completion",
            "extension_point": "param-type-hierarchy",
            "difficulty": Difficulty.EASY,
            "target_files": ["src/click/types.py"],
            "new_public_symbols": ["case_sensitive"],
            "variation_dimension": "duplicate upstream feature (negative control)",
            "summary": "Add case_sensitive flag to click.Choice (already implemented upstream).",
            "regression_test_files": ["tests/test_imports.py"],
        },
        {
            "task_id": "click-option-mutex-v2-reworded",
            "title": "Conflicting Flag Validator for CLI Options",
            "subsystem": "Parameter Validation & Help Metadata",
            "extension_point": "option-constraint-lifecycle",
            "difficulty": Difficulty.MEDIUM,
            "target_files": ["src/click/core.py"],
            "new_public_symbols": ["conflict_set"],
            "variation_dimension": "subsystem collision / insufficient variation (negative control)",
            "summary": "Alternative wording for mutually exclusive options in the same subsystem.",
            "regression_test_files": ["tests/test_options.py"],
        },
    ]


def discover_features(
    profile: RepoProfile,
    max_tasks: int = 6,
    backend: LLMBackend | None = None,
) -> tuple[list[FeatureCandidate], list[FeatureCandidate]]:
    """Discover novel, subsystem-diverse feature candidates grounded in the AST profile.

    Returns ``(accepted_candidates, rejected_candidates)``.
    """
    active_backend = backend or get_backend()
    repo_root = Path(profile.local_path)
    available_eps = {ep.name for ep in profile.extension_points}
    existing_test_set = set(profile.test_files)

    accepted: list[FeatureCandidate] = []
    rejected: list[FeatureCandidate] = []
    used_subsystems: set[str] = set()

    for bp in _candidate_blueprints():
        reg_files = [
            tf for tf in bp["regression_test_files"] if tf in existing_test_set
        ]
        if not reg_files:
            reg_files = profile.test_files[:5]

        # Gate 1: Extension point must exist in the analyzed repo AST
        if bp["extension_point"] not in available_eps:
            rejected.append(
                FeatureCandidate(
                    task_id=bp["task_id"],
                    title=bp["title"],
                    subsystem=bp["subsystem"],
                    difficulty=bp["difficulty"],
                    target_files=bp["target_files"],
                    new_public_symbols=bp["new_public_symbols"],
                    variation_dimension=bp["variation_dimension"],
                    summary=bp["summary"],
                    regression_test_files=reg_files,
                    upstream_exists=False,
                    rejected=True,
                    rejection_reason=(
                        f"Required AST extension point '{bp['extension_point']}' not found in repository."
                    ),
                    backend_used=active_backend.mode,
                )
            )
            continue

        # Gate 2: Upstream non-existence check via AST symbol scan
        existing_syms = [
            sym
            for sym in bp["new_public_symbols"]
            if symbol_exists_in_repo(repo_root, sym)
        ]
        if existing_syms:
            rejected.append(
                FeatureCandidate(
                    task_id=bp["task_id"],
                    title=bp["title"],
                    subsystem=bp["subsystem"],
                    difficulty=bp["difficulty"],
                    target_files=bp["target_files"],
                    new_public_symbols=bp["new_public_symbols"],
                    variation_dimension=bp["variation_dimension"],
                    summary=bp["summary"],
                    regression_test_files=reg_files,
                    upstream_exists=True,
                    rejected=True,
                    rejection_reason=(
                        f"Upstream non-existence gate failed: symbol(s) {existing_syms} "
                        f"already exist in {profile.repo_name}@{profile.base_commit[:12]}."
                    ),
                    backend_used=active_backend.mode,
                )
            )
            continue

        # Gate 3: Subsystem variation diversity check (prevents reworded/duplicate tasks)
        if bp["subsystem"] in used_subsystems:
            rejected.append(
                FeatureCandidate(
                    task_id=bp["task_id"],
                    title=bp["title"],
                    subsystem=bp["subsystem"],
                    difficulty=bp["difficulty"],
                    target_files=bp["target_files"],
                    new_public_symbols=bp["new_public_symbols"],
                    variation_dimension=bp["variation_dimension"],
                    summary=bp["summary"],
                    regression_test_files=reg_files,
                    upstream_exists=False,
                    rejected=True,
                    rejection_reason=(
                        f"Variation diversity gate failed: subsystem '{bp['subsystem']}' "
                        f"is already covered by an accepted task."
                    ),
                    backend_used=active_backend.mode,
                )
            )
            continue

        if len(accepted) >= max_tasks:
            continue

        used_subsystems.add(bp["subsystem"])
        accepted.append(
            FeatureCandidate(
                task_id=bp["task_id"],
                title=bp["title"],
                subsystem=bp["subsystem"],
                difficulty=bp["difficulty"],
                target_files=bp["target_files"],
                new_public_symbols=bp["new_public_symbols"],
                variation_dimension=bp["variation_dimension"],
                summary=bp["summary"],
                regression_test_files=reg_files,
                upstream_exists=False,
                rejected=False,
                backend_used=active_backend.mode,
            )
        )

    return accepted, rejected
