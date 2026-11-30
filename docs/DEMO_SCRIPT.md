# TaskForge AI — Live Walkthrough & Video Demo Script (Track 1)

Use this 4-minute structured walkthrough to record your submission video or present live to judges on December 20.

## Scene 1 — Problem & Architecture (0:00–0:45)
- **Talking point:** Existing coding benchmarks focus ~80% on bug fixes. Real engineering requires adding cross-cutting features while preserving strict repository invariants (such as Click's `test_light_imports` stdlib guard and exact `to_info_dict` backward compatibility).
- **Show:** `README.md` architecture diagram showing all 6 autonomous stages:
  1. AST & Dependency Graph Analyzer
  2. Novelty & Subsystem-Variation Discovery Engine
  3. Independent Spec, Patch & Hypothesis Test Synthesizers
  4. Harbor v0.25.x Separate-Verifier Task Packager
  5. Docker `nop`/`oracle` Validation Matrix + Diff-Scoped AST Mutation Engine
  6. Certification Bundle & Interactive Analytics Dashboard

## Scene 2 — Live Repository AST Analysis & Automated Rejection Gate (0:45–1:30)
Run:
```bash
taskforge analyze --repo /path/to/click
```
- **Highlight:** Extracts exact 40-char `base_commit` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`), maps 17 modules (12,706 LOC, 60 dependency edges), discovers 6 architectural extension points, and automatically detects `ALLOWED_IMPORTS` from `tests/test_imports.py`.
- **Highlight the automated rejection gate:** Show how `click-choice-case-insensitive` is automatically rejected because `case_sensitive` already exists in Click's AST, and how `click-option-mutex-v2-reworded` is rejected by the Variation Diversity Gate.

## Scene 3 — End-to-End Task Generation & Harbor v0.25.x Validation Matrix (1:30–2:45)
Run:
```bash
taskforge run-all --repo /path/to/click --only click-option-mutex-requires
```
- **Show generated task structure:**
  - `instruction.md` (clean black-box specification; audited for zero leakage)
  - `task.toml` (`schema_version = "1.4"`, `base_commit`, `verifier.environment_mode = "separate"`, `artifacts = ["/app/src"]` for tamper-proof grading)
  - `environment/Dockerfile` & `tests/Dockerfile` (zero runtime downloads, pinned deps)
  - `solution/solve.sh` + `solution/feature.patch`
  - `tests/test_feature.py` (unit + Hypothesis property-based tests), `fail_to_pass.json`, `pass_to_pass.json`, `run_verifier.py`
- **Show exact Track 1 validation passes:**
  - `harbor lint` -> **CLEAN (0 findings)**
  - `harbor run -p generated_tasks/<task> -a nop -k 1 -o <out> --no-delete -y` -> **reward = 0.0** (feature tests fail, all Click regression tests pass)
  - `harbor run -p generated_tasks/<task> -a oracle -k 1 -o <out> --no-delete -y` -> **reward = 1.0** (100% feature + regression tests pass)

## Scene 4 — Adversarial AST Mutation Testing & Interactive Dashboard (2:45–4:00)
- Open `validation_evidence/dashboard.html` in a browser.
- Walk through the **6 Certified Tasks across 6 Distinct Subsystems**:
  1. `click-option-mutex-requires` (Parameter Validation & Help Metadata)
  2. `click-param-type-duration` (Type System & Shell Completion)
  3. `click-group-command-aliases` (Group Command Routing & Completion)
  4. `click-config-file-default-map` (Context Lifecycle & Config Precedence)
  5. `click-command-cli-schema-export` (CLI Introspection & Schema Serialization)
  6. `click-testing-runner-assertions` (Testing Harness & Stream Assertions)
- Click into the **Interactive Mutation Matrix** for any task to prove every test suite catches real injected AST bugs (`CompareOpFlip`, `BoolOpFlip`, `UnaryNotDrop`, `BranchDisable`, `BoolReturnFlip`, `ReturnNone`) with high kill rates.
- Close on reproducibility: `bash scripts/demo_e2e.sh` reproduces all 6 Harbor packages and certificates deterministically from scratch in Docker.
