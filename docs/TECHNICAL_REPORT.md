# TaskForge AI — Technical Explanation & Engineering Report

> **Innodata Frontier AI Hackathon 2026 — Track 1: Coding Task Factory**  
> **Target Repository:** [`pallets/click`](https://github.com/pallets/click)  
> **Verified Baseline Commit:** `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (release tag `8.5.1`, 2,434 baseline tests passing)  
> **Task Interface:** Harbor `v0.25.0` (`schema_version = "1.4"`, separate tamper-proof verifier sandboxes)

---

## 1. Design Philosophy & Core Architecture

Most existing coding benchmarks (such as SWE-bench) focus ~80% on bug fixes and issue patches. **TaskForge AI** is a reusable, 6-stage autonomous **Coding Task Factory** engineered to turn a real production codebase at a verified baseline commit into **hard, novel, container-verified feature-development tasks** packaged for Harbor v0.25.x.

```mermaid
flowchart LR
    Repo["pallets/click @ cf19179e8e2f"] --> S1["1. AST & Dependency Graph Analyzer"]
    S1 --> S2["2. Novelty & Subsystem Diversity Discovery"]
    S2 -- "Reject Upstream / Duplicate" --> Audit["Rejection Audit Log"]
    S2 -- "6 Distinct Subsystems" --> S3["3. Independent Spec, Patch & Hypothesis Test Synthesizers"]
    S3 --> S4["4. Harbor v0.25.x Separate-Verifier Packager"]
    S4 --> S5["5. Harbor Lint + Docker nop/oracle + Diff-Scoped AST Mutation Engine"]
    S5 --> S6["6. Task Certificates, Validation Report & Interactive HTML Dashboard"]
```

### Key Architectural Decisions

1. **AST-Grounded Discovery & Constraint Extraction (`src/taskforge/analyzer/ast_graph.py`)**
   - Parses all 17 Python modules in `src/click/` (12,706 LOC, 60 internal import edges) via Python's `ast` module.
   - Automatically extracts the exact 40-character `base_commit`, release tag, license, class hierarchies (`ParamType`, `Command`/`Group`/`CommandCollection`, `Parameter`/`Option`/`Argument`, `CliRunner`/`Result`), and 6 distinct architectural extension points.
   - **Codebase-constraint discovery:** Automatically inspects `tests/test_imports.py` to extract `ALLOWED_IMPORTS` (26 stdlib modules), enforcing lazy imports inside synthesized feature code so Click's lightweight import-time invariant (`test_light_imports`) is preserved—and simultaneously making our tasks realistic and challenging for evaluated AI coding systems that carelessly introduce top-level imports.

2. **Automated Novelty & Variation Diversity Gates (`src/taskforge/discovery/catalog.py`)**
   - **Upstream Non-Existence Gate:** Scans every target symbol across the repository's AST via `symbol_exists_in_repo()`. Any candidate whose symbols already exist upstream is automatically rejected (demonstrated by negative-control candidate `click-choice-case-insensitive`, caught because `case_sensitive` already exists in Click 8.5.1).
   - **Subsystem Variation Diversity Gate:** Enforces that every accepted task targets a **distinct architectural subsystem and behavioral contract**—never rewording or parameter renaming (demonstrated by negative-control candidate `click-option-mutex-v2-reworded`, automatically rejected for colliding with the Parameter Validation subsystem).

3. **Strict Information Separation & Anti-Leakage Auditing (`src/taskforge/synthesizer/` + `quality_gate.py`)**
   - `instruction.md` is synthesized as a pure **black-box API & behavior specification** (signatures, edge cases, error semantics, backward-compatibility contracts).
   - `audit_anti_leakage()` verifies that `instruction.md` contains zero references to `diff --git`, `feature.patch`, `solve.sh`, `test_feature.py`, `run_verifier.py`, or `/logs/verifier/reward`, and verifies `environment/Dockerfile` leaks zero feature tests.

4. **Tamper-Proof Separate Verifier Architecture (Harbor v0.25.0)**
   - Every task configures `verifier.environment_mode = "separate"` with `artifacts = ["/app/src"]` and a dedicated `tests/Dockerfile`.
   - **Why this matters:** Evaluated coding agents can ONLY propagate edits inside `/app/src`. They cannot modify, weaken, or delete Click's baseline regression suite in `/app/tests` or inspect hidden feature tests during execution.
   - All verifier dependencies (`pytest==9.2.0`, `hypothesis==6.170.26`, `flit-core==3.12.0`) are pre-baked and pinned in `tests/Dockerfile`—zero runtime installs and zero runtime network calls in `tests/test.sh`.
   - Every generated task passes `harbor lint` with **0 findings** across all Harbor 0.25.0 default lint rules.

5. **Exact Track 1 Reward Semantics (`tests/run_verifier.py`)**
   - Every task bundles SWE-bench-style `tests/fail_to_pass.json` and `tests/pass_to_pass.json`.
   - `run_verifier.py` executes both suites with JUnit XML accounting and computes:
     - `0.0` if **any** existing Click regression test fails (`regression_failed > 0`),
     - `1.0` if all feature tests and all regression tests pass,
     - `passed_feature / total_feature` (partial credit) when all regression tests pass and a strict subset of feature tests pass.
   - Emits scalar reward to `/logs/verifier/reward.txt` and rich structured telemetry to `/logs/verifier/report.json`.

6. **Diff-Scoped AST Mutation Testing Engine (`src/taskforge/verifier/mutation_engine.py`)**
   - Parses `solution/feature.patch` to isolate ONLY the exact lines introduced by the reference solution.
   - Injects syntax-verified semantic AST mutants across 7 operators: `CompareOpFlip`, `BoolOpFlip`, `UnaryNotDrop`, `BinOpFlip`, `BranchDisable`, `BoolReturnFlip`, and `ReturnNone`.
   - Executes the independent `tests/test_feature.py` suite against every mutant in an isolated clone, proving the tests actively catch real implementation defects (not just rubber-stamping the oracle).

---

## 2. Task Variation Strategy (6 Distinct Click Subsystems)

Track 1 requires at least 5 substantively different tasks from a single repository. TaskForge AI produces **6 distinct, hard feature-development tasks** spanning 6 orthogonal subsystems:

| # | Task ID | Subsystem | Modules | Variation Dimension |
|---|---|---|---|---|
| 1 | `click-option-mutex-requires` | Parameter Validation & Help Metadata | `core.py`, `types.py` | Cross-parameter constraint graph, source-aware CLI/envvar/default_map validation, help metadata |
| 2 | `click-param-type-duration` | Type System & Shell Completion | `types.py`, `__init__.py` | Compound unit parser (`1h30m`, `500ms`), `timedelta` bounds/clamping, prefix-aware completion |
| 3 | `click-group-command-aliases` | Group Command Routing & Completion | `core.py` | Alias dispatch, collision guards, `token_normalize_func`, `CommandCollection`, chained groups, fuzzy suggestions |
| 4 | `click-config-file-default-map` | Context Lifecycle & Config Precedence | `core.py`, `decorators.py`, `__init__.py` | Multi-format JSON/TOML/INI loader, dotted section extraction, recursive key normalization, 3 deep-merge strategies |
| 5 | `click-command-cli-schema-export` | CLI Introspection & Schema Serialization | `core.py`, `decorators.py`, `__init__.py` | Recursive command-tree JSON Schema export, cycle protection, `max_depth`, eager `--schema` flag |
| 6 | `click-testing-runner-assertions` | Testing Harness & Stream Assertions | `testing.py` | ANSI-stripped properties, JSON stdout parsing, fluent `assert_ok`/`assert_error`, millisecond timing, `invoke_many` |

---

## 3. Pluggable Model & Tool Declarations

In full compliance with Track 1 disclosure rules:

| Component | Tool / Model | Role |
|---|---|---|
| **Pipeline Language** | Python 3.12 (`pydantic`, `rich`, `tomli-w`, `ast`) | Orchestration, AST analysis, packaging, reporting |
| **Task Interface & Sandbox** | Harbor `0.25.0` (`harbor lint`, `harbor run`) + Docker Engine `29.10.0` | Isolated container build & `nop`/`oracle` verification |
| **Testing & Fuzzing** | `pytest 9.2.0` + `hypothesis 6.170.26` | Unit, integration, regression, and property-based verification |
| **Synthesis Backend** | Default: `ast-deterministic` (offline reproducible); Optional live LLM: LiteLLM (`TASKFORGE_LLM_MODEL` + `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GEMINI_API_KEY`) | Pluggable discovery, implementation, and independent test generation |
| **Adversarial Validation** | Custom Diff-Scoped Python AST Mutation Engine (`mutation_engine.py`) | Empirical test-strength verification |

---

## 4. Documented Iteration & Mutation-Driven Hardening Log

In accordance with the Validation Evidence requirement ("failure cases and documented manual fixes"), below are the real defects caught and resolved during automated pipeline runs:

1. **Harbor 0.25.0 Local Docker Network Policy:** Initial `task.toml` emitted `network_mode = "no-network"`, which Harbor 0.25.0's local Docker provider rejects (`EnvironmentType.DOCKER` requires `network_mode = "public"`). Updated `harbor_builder.py`; `harbor lint` remained 100% CLEAN.
2. **Proxy-Safe Byte-Exact Baseline Build:** In TLS-proxied Docker environments, `git clone https://github.com/pallets/click.git` failed container CA verification. Verified via `diff -rq` that PyPI's `click==8.5.1` sdist is **100% byte-for-byte identical** to commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (`src/` and `tests/`), enabling fast, proxy-resilient Docker builds with `git init` for `git apply`.
3. **Real Bugs & Missing Edge Cases Caught by Our AST Mutation Engine:**
   - On `click-option-mutex-requires` (initial 75.0% -> 91.7% -> **100.0%**): Mutation `BoolOpFlip` survived on `_is_satisfied` until falsy `default_map` tests were added; removing an unreachable dead branch in `_is_explicit` achieved **12/12 (100.0%)**.
   - On `click-group-command-aliases` (initial 87.5% -> **93.8%**): Mutation analysis exposed a substring overlap (`"stat"` inside `"status"`) in the fuzzy-suggestion test and two redundant alias-lookup branches; fixing both boosted kill rate to **15/16 (93.8%)**.
   - On `click-config-file-default-map` (initial 80.0% -> **100.0%**): `BranchDisable` survived on `if value is None or ctx.resilient_parsing:` because tests hadn't invoked a `@click.config_option()` command *without* `--config` or under `resilient_parsing=True`. Added both tests.
   - On `click-command-cli-schema-export` (initial 80.0% -> **100.0%**): `BranchDisable` survived on `Command.to_cli_schema(max_depth=-1)` and `@click.schema_option()` normal non-schema invocation. Added both tests.
   - On `click-testing-runner-assertions` (initial 87.5% -> **100.0%**): `BinOpFlip` (`* 1000.0` -> `/ 1000.0`) survived because tests only checked `duration_ms >= 0.0`. Added a 25ms timed command asserting `duration_ms >= 15.0` to prove millisecond scale.
   - On `click-param-type-duration` (**100.0%**): Live Harbor oracle caught `ShellComplete` treating leading `-30` as a flag prefix (`reward = 0.916667`, demonstrating live fractional reward grading!), and mutation testing flagged two redundant branches. Fixed both to achieve **12/12 (100.0%)**.
4. **Full Click Upstream Regression Coverage Inside Docker (`2,434 / 2,434` per task):** Expanding `run_verifier.py` from per-task test subsets to Click's full `/app/tests` suite immediately exposed 24 failures in `test_echo_via_pager.py` inside `python:3.12.10-slim` because the minimal container lacked the `less` pager binary. Adding `less` to both Dockerfiles resolved all 24 failures, bringing all 6 tasks to **2,434/2,434 passing upstream tests (14,604 total assertions)** inside Docker.
5. **Deep Anti-Leakage Verbatim-Code Scan:** Upgrading `audit_anti_leakage()` to scan for verbatim multi-line solution code blocks in `instruction.md` caught internal `self.name`/`self.epilog` attribute lines in Task 5's JSON example; replacing them with pure black-box JSON placeholders eliminated all leaks across all 6 tasks.

---

## 5. Core Assumptions & Reproducibility

- Target repository baseline is pinned to `pallets/click` tag `8.5.1` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`).
- Every generated task runs solely using Click's own language (Python 3.12), build backend (`flit-core`), and test runner (`pytest`).
- Running `bash scripts/demo_e2e.sh` reproduces all 6 Harbor task packages, Docker `nop`/`oracle` validation matrices, AST mutation reports, and the interactive HTML dashboard deterministically with zero manual intervention.
