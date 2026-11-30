# TaskForge AI — Automated Coding Task Factory (Harbor v0.25.x)

**Innodata Frontier AI Hackathon 2026 — Track 1: Coding Task Factory**

[Open the live benchmark dashboard](https://taskforge-benchmark-workbench.vercel.app/) to explore the published Click results and download all six task packages.

> Turn a real production codebase (`pallets/click` @ `8.5.1` / `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`) into **6 hard, realistic, Harbor v0.25.x-certified feature-development benchmarks** with tamper-proof separate verifiers, SWE-bench-style F2P/P2P manifests, Hypothesis property-based tests, and empirical AST mutation kill certificates.

---

## 5-Way Empirical Certification Matrix

All 6 tasks were generated, packaged, linted (`harbor lint`), executed inside isolated Harbor `v0.25.0` Docker containers (`nop` and `oracle`), probed adversarially (**Regression-Sabotage** & **Partial-Credit Fractional Reward**), and attacked by our **100% original Diff-Scoped Python AST Mutation Engine** (zero dependency on SWE-smith or Mutmut):

| # | Task ID | Click Subsystem | Patch | F2P / Full Click Regs | `harbor lint` | `nop` | `oracle` | Sabotage Probe | Partial Probe | AST Mutation Kill |
|---:|---|---|---|---:|:---:|---:|---:|---:|---:|---:|
| 1 | `click-option-mutex-requires` | Parameter Validation & Help | `+127/-0` | `13 / 2,434` | CLEAN | `0.00` | `1.00` | `0.00` (PASS) | `0.462` (6/13) | **100.0%** (12/12) |
| 2 | `click-param-type-duration` | Type System & Completion | `+265/-0` | `12 / 2,434` | CLEAN | `0.00` | `1.00` | `0.00` (PASS) | `0.917` (11/12) | **100.0%** (12/12) |
| 3 | `click-group-command-aliases` | Group Routing & Completion | `+143/-13` | `11 / 2,434` | CLEAN | `0.00` | `1.00` | `0.00` (PASS) | `0.909` (10/11) | **93.8%** (15/16) |
| 4 | `click-config-file-default-map` | Context & Config Precedence | `+177/-0` | `8 / 2,434` | CLEAN | `0.00` | `1.00` | `0.00` (PASS) | `0.875` (7/8) | **100.0%** (15/15) |
| 5 | `click-command-cli-schema-export` | Introspection & JSON Schema | `+252/-0` | `6 / 2,434` | CLEAN | `0.00` | `1.00` | `0.00` (PASS) | `0.833` (5/6) | **100.0%** (15/15) |
| 6 | `click-testing-runner-assertions` | Testing Harness & Assertions | `+160/-0` | `7 / 2,434` | CLEAN | `0.00` | `1.00` | `0.00` (PASS) | `0.714` (5/7) | **100.0%** (16/16) |

- **100% Original Core Engine (Zero External Task-Gen Frameworks):** Built from scratch without SWE-smith or Mutmut — custom Python AST analyzer, closed-loop multi-agent self-repair & mutation-hardening engine with native OpenAI/Anthropic/Gemini/LiteLLM adapters (`src/taskforge/synthesizer/autonomous_engine.py`), deep AST & verbatim-code anti-leakage auditor (`quality_gate.py`), diff-scoped AST mutation engine (`mutation_engine.py`), 5-way adversarial verifier probes (`adversarial_probe.py`), and real-time SSE Engineering Workbench (`taskforge ui`).
- **5-Way Verifier Proof & Full Upstream Regression Coverage:** Every task runs **Click's entire 2,434-test upstream suite** inside Harbor's separate verifier container (**14,604/14,604** regression assertions passing across 6 tasks), proves `harbor lint` = CLEAN, `nop` = `0.00`, `oracle` = `1.00`, **Regression-Sabotage** = `0.00`, **Partial-Credit Fractional Rewards** (`0 < r < 1`), and **85/86 (98.96% mean)** AST Mutation Kill Rate (5 of 6 tasks at **100.0%**).

---

## Live AI Benchmark Engineering Workbench ([Open on Vercel](https://taskforge-benchmark-workbench.vercel.app/))

![TaskForge Benchmark Overview](docs/screenshots/wb_overview.png)

| Task Explorer — GitHub Split Diff & 5-Way Checks | Mutations — Stryker Inline AST Inspector |
|---|---|
| ![Task Explorer Split Diff](docs/screenshots/wb_pr_split.png) | ![Stryker Inline Mutation](docs/screenshots/wb_stryker_inline.png) |

| Pipeline Traces — Real-Timing Span Waterfall | Workspace — Click 8.5.1 AST Dependency Graph |
|---|---|
| ![Langfuse Trace Waterfall](docs/screenshots/wb_traces_waterfall.png) | ![AST Dependency Graph](docs/screenshots/wb_ast_flow.png) |

---

## System Architecture

```mermaid
flowchart TB
    Repo["pallets/click @ cf19179e8e2f"] --> S1["Stage 1: AST & Import-Guard Analyzer"]
    S1 --> S2["Stage 2: Novelty & Subsystem Diversity Discovery"]
    S2 -- "Upstream Exists / Duplicate Subsystem" --> Rej["Rejection Audit Log"]
    S2 -- "6 Novel Candidates" --> S3["Stage 3: Autonomous Self-Repair / Deterministic Spec, Patch & Blind Hypothesis Test Engine"]
    S3 --> S4["Stage 4: Harbor v0.25.x Separate-Verifier Task Packager"]
    S4 --> S5["Stage 5: Harbor Lint + Full-Suite Docker nop/oracle + 5-Way Probes + AST Mutation"]
    S5 --> S6["Stage 6: Certification Bundle + Real-Time SSE Engineering Workbench (taskforge ui)"]
```

### Differentiators
1. **100% Original Closed-Loop Autonomous Engine (`--backend litellm` + `--backend ast-deterministic`):** Live multi-agent protocol (Discovery Agent → Spec Architect → Developer Agent with 3x AST + regression self-repair → Blind Test Agent with `nop`/`oracle` self-repair → Closed-Loop Mutation Hardener) with native zero-dependency OpenAI/Anthropic/Gemini HTTP adapters and wall-clock `SpanRecord` telemetry, paired with an offline deterministic mode for zero-flakiness judge reproduction.
2. **Tamper-Proof Separate Verifier Sandboxes (`verifier.environment_mode = "separate"`):** Only `/app/src` is handed off as an artifact from the agent container to the dedicated verifier container (`tests/Dockerfile`), which executes both `test_feature.py` and the **entire 2,434-test Click regression suite**.
3. **Deep Anti-Leakage & Structural Integrity Auditor:** Scans `instruction.md` for forbidden references and verbatim multi-line solution code leaks, guards `tests/test.sh` against runtime downloads/installs, verifies 1-to-1 AST alignment of `fail_to_pass.json`, and checks `task.toml` schema 1.4 & 40-char SHA invariants.
4. **Diff-Scoped Python AST Mutation Engine:** Injects 7 classes of syntax-valid AST bugs strictly into patched lines — zero Mutmut dependency — achieving **85/86 (98.96% mean)** empirical kill rate (5 of 6 tasks at **100.0%**).
5. **Real-Time SSE AI Benchmark Engineering Workbench (`taskforge ui`):** Unified engineering IDE combining GitHub PR split/unified diffs, Stryker inline source mutation badges, Langfuse real-timing span waterfalls, and an OpenHands real-time SSE streaming console (`lint`, `audit`, `oracle`, `probes`, `mutation`, `docker_oracle`) + interactive Click 8.5.1 AST dependency graph.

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

### Preview the hosted dashboard locally

Build the static dashboard from the pinned public benchmark release and serve it at `http://localhost:8000`:

```bash
python3 scripts/build_public_dashboard.py
python3 -m http.server 8000 --directory dashboard
```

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

# 3. Run 5-way adversarial verifier probes (Regression-Sabotage + Partial-Credit proofs)
taskforge probe --repo /path/to/click --tasks-dir ./generated_tasks --evidence-dir ./validation_evidence

# 4. Launch the live Developer Workbench web app (Code/Diff IDE + Click AST Graph + 86-Mutant Explorer)
taskforge ui --tasks-dir ./generated_tasks --evidence-dir ./validation_evidence --port 8765

# 5. Live Autonomous LLM Synthesis Mode (requires ANTHROPIC_API_KEY / OPENAI_API_KEY + TASKFORGE_LLM_MODEL)
# TASKFORGE_LLM_MODEL=claude-3-5-sonnet-latest taskforge run-all --repo /path/to/click --backend litellm

# 6. Validate any single generated task directly with Harbor v0.25.x CLI
harbor lint generated_tasks/click-option-mutex-requires
harbor run -p generated_tasks/click-option-mutex-requires -a nop -k 1 -o /tmp/out --no-delete -y
harbor run -p generated_tasks/click-option-mutex-requires -a oracle -k 1 -o /tmp/out --no-delete -y

# 7. Run pipeline unit tests
pytest tests/
```

---

## Deliverables Checklist (Track 1)
- **Runnable Source Code:** `src/taskforge/` + `pyproject.toml` + `tests/test_pipeline.py` + `scripts/demo_e2e.sh`
- **Sample Outputs (6 Distinct Tasks):** `generated_tasks/click-*` (pinned to `pallets/click` commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`)
- **Validation Evidence:** `validation_evidence/VALIDATION_REPORT.md`, `validation_evidence/summary.json`, `validation_evidence/dashboard.html`
- **Technical Explanation:** `docs/TECHNICAL_REPORT.md`
- **Walkthrough Demo Script:** `docs/DEMO_SCRIPT.md`
