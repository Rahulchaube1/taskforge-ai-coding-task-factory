"""Generates Markdown validation reports, JSON certificates, and an interactive HTML dashboard."""

from __future__ import annotations

import html
import json
from pathlib import Path

from taskforge.models import PipelineRunSummary


def _build_markdown_report(summary: PipelineRunSummary) -> str:
    p = summary.repo_profile
    m = summary.metrics
    lines: list[str] = [
        "# TaskForge AI — Validation Evidence & Certification Report",
        "",
        f"- **Target Repository:** `{p.repo_name}` ({p.repo_url})",
        f"- **Pinned Base Commit:** `{p.base_commit}`" + (f" (tag `{p.git_tag}`)" if p.git_tag else ""),
        f"- **Repository Footprint:** {len(p.modules)} Python modules, {p.total_loc:,} LOC, {len(p.test_files)} test files, {len(p.dependency_edges)} internal dependency edges",
        f"- **Detected Import Guard (`test_imports.py`):** {len(p.allowed_stdlib_imports)} allowlisted stdlib modules",
        f"- **Generated At (UTC):** {summary.completed_at}",
        "",
        "## Executive Metrics",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Tasks Generated | {m.get('tasks_generated', 0)} |",
        f"| Tasks Certified (All Gates Passed) | {m.get('tasks_certified', 0)} / {m.get('tasks_generated', 0)} |",
        f"| Harbor Lint Pass Rate | {m.get('harbor_lint_pass_rate', 0):.1f}% |",
        f"| Baseline (`nop`) Pass Rate (Reward = 0.0) | {m.get('nop_valid_rate', 0):.1f}% |",
        f"| Reference (`oracle`) Pass Rate (Reward = 1.0) | {m.get('oracle_valid_rate', 0):.1f}% |",
        f"| Mean Mutation Kill Rate | {m.get('mean_mutation_kill_rate', 0):.1f}% ({m.get('total_mutants_killed', 0)}/{m.get('total_mutants_tested', 0)} mutants) |",
        f"| Automatically Rejected Candidates | {len(summary.rejected_candidates)} |",
        "",
        "## Track 1 Harbor v0.25.x Validation Matrix",
        "",
        "| Task ID | Subsystem | Difficulty | F2P Tests | P2P Regressions | `harbor lint` | `nop` Reward | `oracle` Reward | Mutation Kill Rate | Certificate |",
        "|---|---|---|---:|---:|:---:|---:|---:|---:|:---:|",
    ]

    for c in summary.certificates:
        lint_ok = "PASS" if (c.quality_gate and c.quality_gate.harbor_lint_clean) else "FAIL"
        nop_r = f"{c.nop_trial.reward:.2f}" if (c.nop_trial and c.nop_trial.reward is not None) else "N/A"
        ora_r = f"{c.oracle_trial.reward:.2f}" if (c.oracle_trial and c.oracle_trial.reward is not None) else "N/A"
        reg_passed = c.oracle_trial.regression_passed if c.oracle_trial else 0
        mut_str = (
            f"{c.mutation_report.kill_rate:.1f}% ({c.mutation_report.killed_mutants}/{c.mutation_report.total_mutants})"
            if c.mutation_report
            else "N/A"
        )
        status = "CERTIFIED" if (c.quality_gate and c.quality_gate.passed) else "FAILED"
        lines.append(
            f"| `{c.task_id}` | {c.subsystem} | {c.difficulty.value.title()} | "
            f"{c.fail_to_pass_count} | {reg_passed} | {lint_ok} | {nop_r} | {ora_r} | {mut_str} | **{status}** |"
        )

    lines.extend([
        "",
        "## Adversarial Mutation Testing Breakdown",
        "",
    ])
    for c in summary.certificates:
        if not c.mutation_report:
            continue
        mr = c.mutation_report
        lines.append(
            f"### `{c.task_id}` — {mr.killed_mutants}/{mr.total_mutants} Killed ({mr.kill_rate:.1f}%)"
        )
        lines.append("")
        lines.append("| Mutant ID | File:Line | Operator | Status | Killing Test |")
        lines.append("|---|---|---|---|---|")
        for o in mr.outcomes:
            st_lbl = "KILLED" if o.killed else "SURVIVED"
            kt = f"`{o.killing_test}`" if o.killing_test else "-"
            lines.append(
                f"| `{o.mutant_id}` | `{o.file_path}:{o.line_no}` | `{o.operator}` | {st_lbl} | {kt} |"
            )
        lines.append("")

    lines.extend([
        "## Automated Failure & Rejection Audit Log",
        "",
        "The following candidates were automatically rejected by TaskForge AI's discovery & novelty gates before packaging:",
        "",
        "| Candidate ID | Subsystem | Gate Failure Reason |",
        "|---|---|---|",
    ])
    for r in summary.rejected_candidates:
        lines.append(f"| `{r.task_id}` | {r.subsystem} | {r.rejection_reason} |")

    lines.append("")
    return "\n".join(lines)


def _build_interactive_dashboard_html(summary: PipelineRunSummary) -> str:
    p = summary.repo_profile
    m = summary.metrics
    cert_json = json.dumps(summary.model_dump(mode="json"))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>TaskForge AI — Track 1 Validation & Analytics Dashboard</title>
<style>
  :root {{
    --bg: #0b1020;
    --surface: #131a2e;
    --surface-2: #1b2440;
    --border: #283457;
    --text: #e6ecff;
    --muted: #93a3c7;
    --accent: #38bdf8;
    --green: #22c55e;
    --amber: #f59e0b;
    --red: #ef4444;
    --purple: #a78bfa;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    background: radial-gradient(circle at top right, #162244 0%, var(--bg) 55%);
    color: var(--text);
    line-height: 1.5;
  }}
  .container {{ max-width: 1280px; margin: 0 auto; padding: 28px 24px 64px; }}
  header {{
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end;
    gap: 16px; border-bottom: 1px solid var(--border); padding-bottom: 20px; margin-bottom: 24px;
  }}
  .brand h1 {{ margin: 0; font-size: 28px; letter-spacing: -0.02em; }}
  .brand h1 span {{ color: var(--accent); }}
  .brand p {{ margin: 4px 0 0; color: var(--muted); font-size: 14px; }}
  .repo-pill {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 10px 14px; font-size: 12px; color: var(--muted); font-family: ui-monospace, monospace;
  }}
  .repo-pill strong {{ color: var(--text); }}
  .kpi-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 14px; margin-bottom: 28px;
  }}
  .kpi {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    padding: 16px 18px;
  }}
  .kpi .label {{ font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }}
  .kpi .val {{ font-size: 30px; font-weight: 700; margin-top: 6px; }}
  .kpi .sub {{ font-size: 12px; color: var(--muted); margin-top: 2px; }}
  .c-green {{ color: var(--green); }}
  .c-accent {{ color: var(--accent); }}
  .c-purple {{ color: var(--purple); }}
  .c-amber {{ color: var(--amber); }}
  h2 {{ font-size: 18px; margin: 28px 0 12px; display: flex; align-items: center; gap: 10px; }}
  .card {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    padding: 18px; margin-bottom: 20px; overflow-x: auto;
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--border); }}
  th {{ color: var(--muted); font-weight: 600; font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; }}
  tr:hover td {{ background: rgba(56, 189, 248, 0.05); }}
  .badge {{
    display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600;
  }}
  .b-pass {{ background: rgba(34, 197, 94, 0.16); color: #4ade80; border: 1px solid rgba(34, 197, 94, 0.35); }}
  .b-fail {{ background: rgba(239, 68, 68, 0.16); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.35); }}
  .b-hard {{ background: rgba(167, 139, 250, 0.16); color: #c4b5fd; border: 1px solid rgba(167, 139, 250, 0.35); }}
  .b-med {{ background: rgba(245, 158, 11, 0.16); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.35); }}
  .bar-wrap {{ width: 110px; height: 8px; background: var(--surface-2); border-radius: 999px; overflow: hidden; display: inline-block; vertical-align: middle; margin-right: 8px; }}
  .bar-fill {{ height: 100%; background: linear-gradient(90deg, var(--accent), var(--green)); }}
  .tabs {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }}
  .tab-btn {{
    background: var(--surface-2); color: var(--muted); border: 1px solid var(--border);
    border-radius: 8px; padding: 7px 12px; cursor: pointer; font-size: 12px; font-weight: 600;
  }}
  .tab-btn.active {{ background: rgba(56, 189, 248, 0.18); color: var(--accent); border-color: var(--accent); }}
  code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; color: #cbd5f5; }}
  .mono-box {{
    background: #090d1a; border: 1px solid var(--border); border-radius: 10px;
    padding: 12px; font-family: ui-monospace, monospace; font-size: 12px;
    white-space: pre-wrap; max-height: 220px; overflow-y: auto; color: #cbd5e1;
  }}
  .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 16px; }}
  .mut-row-killed {{ color: #4ade80; }}
  .mut-row-survived {{ color: #fbbf24; }}
</style>
</head>
<body>
<div class="container">
  <header>
    <div class="brand">
      <h1>TaskForge <span>AI</span> — Coding Task Factory</h1>
      <p>Innodata Frontier AI Hackathon 2026 &middot; Track 1 &middot; Harbor v0.25.x Certification Dashboard</p>
    </div>
    <div class="repo-pill">
      <div>Repo: <strong>{html.escape(p.repo_name)}</strong> ({html.escape(p.git_tag or "HEAD")})</div>
      <div>Commit: <strong>{html.escape(p.base_commit)}</strong></div>
      <div>AST: {len(p.modules)} modules &middot; {p.total_loc:,} LOC &middot; {len(p.dependency_edges)} dep edges</div>
    </div>
  </header>

  <section class="kpi-grid">
    <div class="kpi">
      <div class="label">Certified Tasks</div>
      <div class="val c-green">{m.get("tasks_certified", 0)} / {m.get("tasks_generated", 0)}</div>
      <div class="sub">Distinct subsystems &amp; behaviors</div>
    </div>
    <div class="kpi">
      <div class="label">Oracle Pass Rate</div>
      <div class="val c-green">{m.get("oracle_valid_rate", 0):.0f}%</div>
      <div class="sub">Harbor Docker reward = 1.0</div>
    </div>
    <div class="kpi">
      <div class="label">Baseline (nop) Rate</div>
      <div class="val c-accent">{m.get("nop_valid_rate", 0):.0f}%</div>
      <div class="sub">Harbor Docker reward = 0.0</div>
    </div>
    <div class="kpi">
      <div class="label">Mutation Kill Rate</div>
      <div class="val c-purple">{m.get("mean_mutation_kill_rate", 0):.1f}%</div>
      <div class="sub">{m.get("total_mutants_killed", 0)} / {m.get("total_mutants_tested", 0)} AST mutants killed</div>
    </div>
    <div class="kpi">
      <div class="label">Harbor v0.25 Lint</div>
      <div class="val c-green">{m.get("harbor_lint_pass_rate", 0):.0f}%</div>
      <div class="sub">0 warnings &middot; separate verifier</div>
    </div>
    <div class="kpi">
      <div class="label">Auto-Rejected</div>
      <div class="val c-amber">{len(summary.rejected_candidates)}</div>
      <div class="sub">Caught by novelty/diversity gates</div>
    </div>
  </section>

  <h2>Harbor v0.25.x Validation Matrix</h2>
  <div class="card">
    <table id="matrix-table">
      <thead>
        <tr>
          <th>Task ID</th>
          <th>Subsystem</th>
          <th>Diff</th>
          <th>F2P</th>
          <th>P2P Regressions</th>
          <th>Lint</th>
          <th>nop</th>
          <th>oracle</th>
          <th>Mutation Kill Rate</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody></tbody>
    </table>
  </div>

  <h2>Interactive Task &amp; Mutation Matrix Inspector</h2>
  <div class="card">
    <div class="tabs" id="task-tabs"></div>
    <div id="task-detail"></div>
  </div>

  <h2>Automated Discovery Rejection &amp; Failure Audit</h2>
  <div class="card">
    <table id="rejected-table">
      <thead>
        <tr>
          <th>Candidate ID</th>
          <th>Subsystem</th>
          <th>Variation Dimension</th>
          <th>Rejection Reason</th>
        </tr>
      </thead>
      <tbody></tbody>
    </table>
  </div>
</div>

<script>
const DATA = {cert_json};

function esc(s) {{
  return String(s ?? "").replace(/[&<>"]/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}}[c]));
}}

const tbody = document.querySelector("#matrix-table tbody");
DATA.certificates.forEach((c, idx) => {{
  const tr = document.createElement("tr");
  tr.style.cursor = "pointer";
  tr.onclick = () => selectTask(idx);
  const mr = c.mutation_report || {{ kill_rate: 0, killed_mutants: 0, total_mutants: 0 }};
  const qg = c.quality_gate || {{}};
  const nopR = c.nop_trial && c.nop_trial.reward !== null ? c.nop_trial.reward.toFixed(2) : "N/A";
  const oraR = c.oracle_trial && c.oracle_trial.reward !== null ? c.oracle_trial.reward.toFixed(2) : "N/A";
  const regP = c.oracle_trial ? c.oracle_trial.regression_passed : 0;
  const diffBadge = c.difficulty === "hard" ? "b-hard" : "b-med";
  tr.innerHTML = `
    <td><code>${{esc(c.task_id)}}</code></td>
    <td>${{esc(c.subsystem)}}</td>
    <td><span class="badge ${{diffBadge}}">${{esc(c.difficulty.toUpperCase())}}</span></td>
    <td>${{c.fail_to_pass_count}}</td>
    <td>${{regP}} passed</td>
    <td><span class="badge ${{qg.harbor_lint_clean ? 'b-pass' : 'b-fail'}}">${{qg.harbor_lint_clean ? 'CLEAN' : 'ERR'}}</span></td>
    <td><code>${{nopR}}</code></td>
    <td><code>${{oraR}}</code></td>
    <td>
      <span class="bar-wrap"><span class="bar-fill" style="width:${{mr.kill_rate}}%"></span></span>
      <strong>${{mr.kill_rate.toFixed(1)}}%</strong> (${{mr.killed_mutants}}/${{mr.total_mutants}})
    </td>
    <td><span class="badge ${{qg.passed ? 'b-pass' : 'b-fail'}}">${{qg.passed ? 'CERTIFIED' : 'FAILED'}}</span></td>
  `;
  tbody.appendChild(tr);
}});

const rejBody = document.querySelector("#rejected-table tbody");
DATA.rejected_candidates.forEach(r => {{
  const tr = document.createElement("tr");
  tr.innerHTML = `
    <td><code>${{esc(r.task_id)}}</code></td>
    <td>${{esc(r.subsystem)}}</td>
    <td>${{esc(r.variation_dimension)}}</td>
    <td><span class="badge b-fail">REJECTED</span> ${{esc(r.rejection_reason)}}</td>
  `;
  rejBody.appendChild(tr);
}});

const tabsEl = document.getElementById("task-tabs");
const detailEl = document.getElementById("task-detail");

function selectTask(idx) {{
  tabsEl.innerHTML = "";
  DATA.certificates.forEach((c, i) => {{
    const btn = document.createElement("button");
    btn.className = "tab-btn" + (i === idx ? " active" : "");
    btn.textContent = c.task_id;
    btn.onclick = () => selectTask(i);
    tabsEl.appendChild(btn);
  }});
  const c = DATA.certificates[idx];
  if (!c) return;
  const mr = c.mutation_report || {{ outcomes: [], kill_rate: 0, killed_mutants: 0, total_mutants: 0 }};
  const mutRows = mr.outcomes.map(o => `
    <tr>
      <td><code>${{esc(o.mutant_id)}}</code></td>
      <td><code>${{esc(o.file_path)}}:${{o.line_no}}</code></td>
      <td><code>${{esc(o.operator)}}</code></td>
      <td><code>${{esc(o.original_snippet)}}</code> &rarr; <code>${{esc(o.mutated_snippet)}}</code></td>
      <td class="${{o.killed ? 'mut-row-killed' : 'mut-row-survived'}}"><strong>${{o.killed ? 'KILLED' : 'SURVIVED'}}</strong></td>
      <td><code>${{esc(o.killing_test || '-')}}</code></td>
    </tr>
  `).join("");

  detailEl.innerHTML = `
    <div style="margin-bottom:14px">
      <div style="font-size:16px;font-weight:700">${{esc(c.title)}}</div>
      <div style="color:var(--muted);font-size:13px;margin-top:3px">
        Variation: ${{esc(c.variation_dimension)}} &middot; Patch: +${{c.patch_lines_added}} / -${{c.patch_lines_removed}} lines
      </div>
    </div>
    <div class="grid-2" style="margin-bottom:16px">
      <div>
        <div style="font-size:12px;color:var(--muted);margin-bottom:6px">Baseline (nop) Harbor Command &amp; Result</div>
        <div class="mono-box">$ ${{esc(c.nop_trial?.command || 'N/A')}}\\nReward: ${{c.nop_trial?.reward}} | Feature: ${{c.nop_trial?.feature_passed}}/${{c.nop_trial?.feature_total}} | Regression: ${{c.nop_trial?.regression_passed}} passed, ${{c.nop_trial?.regression_failed}} failed | Duration: ${{c.nop_trial?.duration_sec}}s</div>
      </div>
      <div>
        <div style="font-size:12px;color:var(--muted);margin-bottom:6px">Reference (oracle) Harbor Command &amp; Result</div>
        <div class="mono-box">$ ${{esc(c.oracle_trial?.command || 'N/A')}}\\nReward: ${{c.oracle_trial?.reward}} | Feature: ${{c.oracle_trial?.feature_passed}}/${{c.oracle_trial?.feature_total}} | Regression: ${{c.oracle_trial?.regression_passed}} passed, ${{c.oracle_trial?.regression_failed}} failed | Duration: ${{c.oracle_trial?.duration_sec}}s</div>
      </div>
    </div>
    <div style="font-size:13px;font-weight:600;margin-bottom:8px">Diff-Scoped AST Mutation Matrix (${{mr.killed_mutants}}/${{mr.total_mutants}} killed &mdash; ${{mr.kill_rate.toFixed(1)}}%)</div>
    <table>
      <thead><tr><th>Mutant</th><th>Location</th><th>Operator</th><th>Transformation</th><th>Outcome</th><th>Killing Test</th></tr></thead>
      <tbody>${{mutRows}}</tbody>
    </table>
  `;
}}

if (DATA.certificates.length > 0) selectTask(0);
</script>
</body>
</html>
"""


def write_evidence_bundle(
    summary: PipelineRunSummary,
    evidence_dir: str | Path,
) -> dict[str, Path]:
    """Write summary.json, VALIDATION_REPORT.md, and interactive dashboard.html."""
    out = Path(evidence_dir)
    out.mkdir(parents=True, exist_ok=True)

    summary_path = out / "summary.json"
    summary_path.write_text(
        summary.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )

    report_path = out / "VALIDATION_REPORT.md"
    report_path.write_text(_build_markdown_report(summary), encoding="utf-8")

    dashboard_path = out / "dashboard.html"
    dashboard_path.write_text(
        _build_interactive_dashboard_html(summary), encoding="utf-8"
    )

    return {
        "summary_json": summary_path,
        "validation_report": report_path,
        "dashboard_html": dashboard_path,
    }
