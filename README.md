# TaskForge AI — Automated Coding Task Factory (Harbor v0.25.x)

**Innodata Frontier AI Hackathon 2026 — Track 1: Coding Task Factory**

> Turn a real production codebase (`pallets/click` @ `8.5.1` / `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`) into **6 hard, realistic, Harbor v0.25.x-certified feature-development benchmarks** with tamper-proof separate verifiers, SWE-bench-style F2P/P2P manifests, Hypothesis property-based tests, and empirical AST mutation kill certificates.

---

## Certified Track 1 Validation Matrix

All 6 tasks were automatically generated, packaged, linted (`harbor lint`), executed inside isolated Harbor v0.25.0 Docker containers (`nop` and `oracle` passes), and adversarially validated via our diff-scoped Python AST mutation testing engine:

| # | Task ID | Click Subsystem | Difficulty | F2P Tests | P2P Regressions | `harbor lint` | `nop` Reward | `oracle` Reward | AST Mutation Kill Rate | Status |
|---:|---|---|---|---:|---:|:---:|---:|---:|---:|:---:|
| 1 | `click-option-mutex-requires` | Parameter Validation & Help Metadata | Hard | 13 | 907 passed | CLEAN | `0.00` | `1.00` | **91.7%** (11/12) | **CERTIFIED** |
| 2 | `click-param-type-duration` | Type System & Shell Completion | Hard | 12 | 773 passed | CLEAN | `0.00` | `1.00` | **100.0%** (12/12) | **CERTIFIED** |
| 3 | `click-group-command-aliases` | Group Command Routing & Completion | Hard | 11 | 228 passed | CLEAN | `0.00` | `1.00` | **87.5%** (14/16) | **CERTIFIED** |
| 4 | `click-config-file-default-map` | Context Lifecycle & Config Precedence | Hard | 8 | 857 passed | CLEAN | `0.00` | `1.00` | **100.0%** (15/15) | **CERTIFIED** |
| 5 | `click-command-cli-schema-export` | CLI Introspection & Schema Serialization | Hard | 6 | 935 passed | CLEAN | `0.00` | `1.00` | **100.0%** (15/15) | **CERTIFIED** |
| 6 | `click-testing-runner-assertions` | Testing Harness & Stream Assertions | Medium | 7 | 154 passed | CLEAN | `0.00` | `1.00` | **100.0%** (16/16) | **CERTIFIED** |

- **Tasks Certified:** `6 / 6` (exceeds Track 1's 5-task variation requirement across 6 orthogonal subsystems)
- **Harbor v0.25.0 Lint:** `100% CLEAN` (0 errors, 0 warnings across all default Harbor rules)
- **Baseline (`nop`) / Reference (`oracle`) Matrix:** `100%` (`nop = 0.00`, `oracle = 1.00`, `0 / 3,854` regression failures)
- **Empirical Mutation Kill Rate:** **96.5% mean** (`83 / 86` injected AST mutants killed)
- **Auto-Rejected Candidates:** `2` (1 caught by AST upstream non-existence check; 1 caught by subsystem variation diversity gate)

---

## System Architecture

```mermaid
flowchart TB
    Repo["pallets/click @ cf19179e8e2f"] --> S1["Stage 1: AST & Dependency Graph Analyzer"]
    S1 --> S2["Stage 2: Novelty & Subsystem Diversity Discovery"]
    S2 -- "Upstream Exists / Duplicate Subsystem" --> Rej["Rejection Audit Log"]
    S2 -- "6 Novel Candidates" --> S3["Stage 3: Spec, Patch & Independent Hypothesis Test Synthesizers"]
    S3 --> S4["Stage 4: Harbor v0.25.x Separate-Verifier Task Packager"]
    S4 --> S5["Stage 5: Harbor Lint + Docker nop/oracle + Diff-Scoped AST Mutation Engine"]
    S5 --> S6["Stage 6: Certification Bundle + Interactive HTML Dashboard"]
```

### Differentiators
1. **Tamper-Proof Separate Verifier Sandboxes (`verifier.environment_mode = "separate"`):** Only `/app/src` is handed off as an artifact from the agent container to the dedicated verifier container (`tests/Dockerfile`). Evaluated AI agents cannot inspect feature tests or modify Click's regression suite in `/app/tests`.
2. **Codebase-Aware Constraint Enforcement:** Stage 1 statically parses Click's `tests/test_imports.py` (`ALLOWED_IMPORTS`) and `tests/test_info_dict.py` so every generated feature enforces real-world codebase invariants (lazy stdlib imports & exact backward compatibility).
3. **Exact Track 1 Reward Formula:** `tests/run_verifier.py` implements SWE-bench-style `fail_to_pass.json` + `pass_to_pass.json` accounting: `0.0` if any regression test fails, `1.0` if all feature + regression tests pass, or `passed_feature / total_feature` partial credit otherwise.
4. **Diff-Scoped AST Mutation Testing:** Injects syntax-valid AST bugs (`CompareOpFlip`, `BoolOpFlip`, `UnaryNotDrop`, `BinOpFlip`, `BranchDisable`, `BoolReturnFlip`, `ReturnNone`) strictly into patched lines to prove independent tests detect broken implementations.
5. **Deterministic Reproducibility + Pluggable Live LLM Support:** Defaults to `ast-deterministic` for 100% reproducible offline judge execution, while supporting live LLM backends (`--backend litellm` with `TASKFORGE_LLM_MODEL` and `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`).

---

## Repository Layout

```text
├── pyproject.toml                   # Package metadata & `taskforge` CLI entrypoint
├── src/taskforge/
│   ├── cli.py                       # End-to-end 6-stage CLI orchestrator
│   ├── models.py                    # Pydantic v2 schemas for profiles, tasks & certificates
│   ├── analyzer/ast_graph.py        # AST, import-graph, extension-point & import-guard analyzer
│   ├── discovery/                   # Novelty/variation discovery & pluggable LLM backend
│   ├── synthesizer/                 # Black-box spec, isolated git-diff patch & Hypothesis test generators
│   ├── packager/harbor_builder.py   # Harbor v0.25.x separate-verifier task packager
│   ├── verifier/                    # Harbor runner, diff-scoped AST mutation engine & anti-leakage gate
│   └── reporting/dashboard.py       # Markdown validation report & interactive HTML dashboard
├── generated_tasks/                 # 6 certified, ready-to-run Harbor v0.25.x task packages
├── validation_evidence/
│   ├── VALIDATION_REPORT.md         # Complete certification & per-mutant kill report
│   ├── summary.json                 # Machine-readable certificates & metrics
│   └── dashboard.html               # Self-contained interactive HTML analytics dashboard
├── docs/
│   ├── TECHNICAL_REPORT.md          # Detailed engineering report, model declarations & hardening log
│   └── DEMO_SCRIPT.md               # Step-by-step live / video walkthrough script
├── tests/test_pipeline.py           # Pipeline unit & integration test suite
└── scripts/demo_e2e.sh              # One-command reproducible end-to-end demo script
```

---

## Quickstart & Reproduction

### Prerequisites
- Python `>=3.11` (tested on `3.12`)
- Docker Engine running
- Git

### Installation
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### Run the Full Pipeline (One Command)
```bash
bash scripts/demo_e2e.sh
```

### Or Run Individual Commands
```bash
# 1. Inspect AST profile of pallets/click
taskforge analyze --repo /path/to/click

# 2. Run the full 6-stage factory (generates tasks + Harbor Docker nop/oracle + AST mutation)
taskforge run-all --repo /path/to/click --output-dir ./generated_tasks --evidence-dir ./validation_evidence

# 3. Validate any single generated task directly with Harbor v0.25.x CLI
harbor lint generated_tasks/click-option-mutex-requires
harbor run -p generated_tasks/click-option-mutex-requires -a nop -k 1 -o /tmp/out --no-delete -y
harbor run -p generated_tasks/click-option-mutex-requires -a oracle -k 1 -o /tmp/out --no-delete -y

# 4. Run pipeline unit tests
pytest tests/
```

---

## Deliverables Checklist (Track 1)
- **Runnable Source Code:** `src/taskforge/` + `pyproject.toml` + `tests/test_pipeline.py` + `scripts/demo_e2e.sh`
- **Sample Outputs (6 Distinct Tasks):** `generated_tasks/click-*` (pinned to `pallets/click` commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`)
- **Validation Evidence:** `validation_evidence/VALIDATION_REPORT.md`, `validation_evidence/summary.json`, `validation_evidence/dashboard.html`
- **Technical Explanation:** `docs/TECHNICAL_REPORT.md`
- **Walkthrough Demo Script:** `docs/DEMO_SCRIPT.md`
