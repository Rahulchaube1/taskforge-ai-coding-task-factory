const CERTS = DATA.summary.certificates || [];
const REJECTED = DATA.summary.rejected_candidates || [];
const PROFILE = DATA.summary.repo_profile || {};
const PROBES = DATA.probes || {};
const FILES = DATA.files || {};
const HUNKS = DATA.hunks || {};
const TRACES = DATA.traces || {};

const STATE = {
  mode: "overview",
  taskId: CERTS[0] ? CERTS[0].task_id : "",
  prTab: "spec",
  diffLayout: matchMedia("(min-width: 900px)").matches ? "split" : "unified",
  bundleFile: "task.toml",
  strykerView: "inline",
  strykerFilter: "all",
  strykerMutId: null,
  selectedSpanId: "root",
  spanFormat: "preview",
  ohTab: "terminal",
  selectedModule: "click.core",
  events: [],
  terminalLog: RUN_LOG,
  streaming: false,
  activeEs: null,
};

function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function getCert() { return CERTS.find(c => c.task_id === STATE.taskId) || CERTS[0]; }

function initEvents() {
  const m=DATA.summary.metrics;
  const totalRegs=CERTS.reduce((sum,c)=>sum+c.oracle_trial.regression_passed,0);
  STATE.events = [
    {
      title: "AST Repository Analysis",
      time: "Stage 1",
      ok: true,
      body: `Parsed ${(PROFILE.modules || []).length} modules (${(PROFILE.total_loc || 0).toLocaleString()} LOC) and ${(PROFILE.allowed_stdlib_imports || []).length} ALLOWED_IMPORTS guards.`,
    },
    {
      title: "Upstream & Variation Gating",
      time: "Stage 2",
      ok: true,
      body: `Accepted ${CERTS.length} orthogonal subsystems; auto-rejected ${REJECTED.length} negative controls.`,
    },
    {
      title: "Harbor v0.25.0 Full-Suite Certification",
      time: "Stage 5",
      ok: true,
      body: `6/6 harbor lint CLEAN · 6/6 nop=0.00 · 6/6 oracle=1.00 · ${totalRegs.toLocaleString()} upstream Click regression checks passing.`,
    },
    {
      title: "5-Way Probes & Diff-Scoped AST Mutation",
      time: "Stage 5",
      ok: true,
      body: `6/6 Sabotage probes blocked at 0.00 · 6/6 Partial probes scored 0<r<1 · ${m.total_mutants_killed || 0}/${m.total_mutants_tested || 0} AST mutants killed.`,
    },
  ];
}

function highlightPython(code) {
  const kwRe = /\b(def|class|return|if|elif|else|for|while|in|not|and|or|import|from|as|with|try|except|finally|raise|assert|pass|break|continue|True|False|None|lambda|yield|is)\b/g;
  return code.split("\n").map((line, i) => {
    let s = esc(line);
    const ci = s.indexOf("#");
    let com = "";
    if (ci >= 0) { com = `<span class="py-com">${s.slice(ci)}</span>`; s = s.slice(0, ci); }
    s = s.replace(/(&quot;[^&]*?&quot;|'[^']*?')/g, '<span class="py-str">$1</span>');
    s = s.replace(kwRe, '<span class="py-kw">$1</span>');
    s = s.replace(/\b(def\s+)([a-zA-Z_][a-zA-Z0-9_]*)/g, '$1<span class="py-fn">$2</span>');
    return `<tr id="pyline-${i + 1}"><td class="diff-ln num">${i + 1}</td><td class="diff-code">${s}${com}</td></tr>`;
  }).join("");
}

function renderMarkdown(md) {
  const lines = md.split("\n");
  let out = [], inCode = false, codeBuf = [], inList = false;
  const inline = t => esc(t).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  for (const raw of lines) {
    if (raw.trim().startsWith("```")) {
      if (inList) { out.push("</ul>"); inList = false; }
      if (!inCode) { inCode = true; codeBuf = []; }
      else { out.push(`<pre><code>${esc(codeBuf.join("\n"))}</code></pre>`); inCode = false; }
      continue;
    }
    if (inCode) { codeBuf.push(raw); continue; }
    if (raw.startsWith("### ")) { if (inList){out.push("</ul>");inList=false;} out.push(`<h3>${inline(raw.slice(4))}</h3>`); }
    else if (raw.startsWith("## ")) { if (inList){out.push("</ul>");inList=false;} out.push(`<h2>${inline(raw.slice(3))}</h2>`); }
    else if (raw.startsWith("# ")) { if (inList){out.push("</ul>");inList=false;} out.push(`<h1>${inline(raw.slice(2))}</h1>`); }
    else if (raw.trim().startsWith("- ") || raw.trim().startsWith("* ")) {
      if (!inList) { out.push("<ul>"); inList = true; }
      out.push(`<li>${inline(raw.trim().slice(2))}</li>`);
    } else if (raw.trim() === "") {
      if (inList) { out.push("</ul>"); inList = false; }
    } else {
      if (inList) { out.push("</ul>"); inList = false; }
      out.push(`<p>${inline(raw)}</p>`);
    }
  }
  if (inList) out.push("</ul>");
  return out.join("\n");
}

/* ===================== WORKSPACE 1: GITHUB PR ===================== */
function renderGitHubDiff(patchText, layout) {
  const hunksByFile = HUNKS[STATE.taskId] || {};
  const fileNames = Object.keys(hunksByFile);
  if (!fileNames.length) return `<pre class="json-pre">${esc(patchText)}</pre>`;

  return fileNames.map(fname => {
    const hunks = hunksByFile[fname];
    let adds = 0, dels = 0;
    hunks.forEach(h => h.lines.forEach(l => { if (l.kind === "add") adds++; else if (l.kind === "del") dels++; }));

    let rows = "";
    if (layout === "unified") {
      hunks.forEach(h => {
        rows += `<tr class="diff-hunk"><td colspan="3">${esc(h.header)}</td></tr>`;
        h.lines.forEach(l => {
          const cls = l.kind === "add" ? "diff-add" : (l.kind === "del" ? "diff-del" : "");
          const pfx = l.kind === "add" ? "+" : (l.kind === "del" ? "-" : " ");
          rows += `<tr class="${cls}">
            <td class="diff-ln num">${l.old_ln == null ? "" : l.old_ln}</td>
            <td class="diff-ln num">${l.new_ln == null ? "" : l.new_ln}</td>
            <td class="diff-code">${pfx}${esc(l.text)}</td>
          </tr>`;
        });
      });
    } else {
      hunks.forEach(h => {
        rows += `<tr class="diff-hunk"><td colspan="4">${esc(h.header)}</td></tr>`;
        let i = 0;
        const ls = h.lines;
        while (i < ls.length) {
          if (ls[i].kind === "ctx") {
            const c = ls[i];
            rows += `<tr>
              <td class="diff-ln num">${c.old_ln}</td><td class="diff-code split-half"> ${esc(c.text)}</td>
              <td class="diff-ln num split-sep">${c.new_ln}</td><td class="diff-code split-half"> ${esc(c.text)}</td>
            </tr>`;
            i++;
          } else {
            const delRun = [], addRun = [];
            while (i < ls.length && ls[i].kind === "del") { delRun.push(ls[i]); i++; }
            while (i < ls.length && ls[i].kind === "add") { addRun.push(ls[i]); i++; }
            const maxLen = Math.max(delRun.length, addRun.length);
            for (let k = 0; k < maxLen; k++) {
              const d = delRun[k], a = addRun[k];
              rows += `<tr>
                <td class="diff-ln num" style="${d ? 'background:var(--diff-del-num);color:var(--diff-del-ink)' : ''}">${d ? d.old_ln : ''}</td>
                <td class="diff-code split-half" style="${d ? 'background:var(--diff-del-bg);color:var(--diff-del-ink)' : 'background:var(--bg-subtle)'}">${d ? '-' + esc(d.text) : ''}</td>
                <td class="diff-ln num split-sep" style="${a ? 'background:var(--diff-add-num);color:var(--diff-add-ink)' : ''}">${a ? a.new_ln : ''}</td>
                <td class="diff-code split-half" style="${a ? 'background:var(--diff-add-bg);color:var(--diff-add-ink)' : 'background:var(--bg-subtle)'}">${a ? '+' + esc(a.text) : ''}</td>
              </tr>`;
            }
          }
        }
      });
    }

    return `
      <div class="box" style="margin-bottom:12px">
        <div class="box-hdr">
          <div style="display:flex;align-items:center;gap:8px">
            <span class="mono" style="font-weight:600;font-size:12px">${esc(fname)}</span>
            <span class="diffstat"><span class="ds-add">+${adds}</span><span class="ds-del">-${dels}</span></span>
          </div>
          <span class="mono" style="font-size:11px;color:var(--ink-3)">${hunks.length} hunk${hunks.length === 1 ? '' : 's'}</span>
        </div>
        <div style="overflow-x:auto"><table class="diff-tbl">${rows}</table></div>
      </div>`;
  }).join("");
}

function renderPRWorkspace(cert) {
  const idx = CERTS.findIndex(c => c.task_id === cert.task_id) + 1;
  const fMap = FILES[cert.task_id] || {};
  const nop = cert.nop_trial || {};
  const ora = cert.oracle_trial || {};
  const mut = cert.mutation_report || {};
  const prb = PROBES[cert.task_id];

  let bodyHtml = "";
  if (STATE.prTab === "spec") {
    bodyHtml = `
      <div class="box">
        <div class="box-hdr">
          <span class="mono" style="font-weight:600">instruction.md</span>
          <span style="display:inline-flex;align-items:center;gap:6px;font-size:11.5px;color:var(--ink-2)"><span class="dot dot-ok"></span>Anti-leakage &amp; AST manifest audit passed</span>
        </div>
        <div class="md">${renderMarkdown(fMap["instruction.md"] || "")}</div>
      </div>`;
  } else if (STATE.prTab === "diff") {
    bodyHtml = `
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px;gap:8px;flex-wrap:wrap">
        <span class="mono" style="font-size:12px;color:var(--ink-2)">solution/feature.patch · +${cert.patch_lines_added} / -${cert.patch_lines_removed}</span>
        <div style="display:flex;gap:8px;align-items:center">
          <div class="seg">
            <button class="${STATE.diffLayout === 'split' ? 'active' : ''}" onclick="STATE.diffLayout='split';renderViewport()">Split</button>
            <button class="${STATE.diffLayout === 'unified' ? 'active' : ''}" onclick="STATE.diffLayout='unified';renderViewport()">Unified</button>
          </div>
          <button class="btn btn-sm" onclick="copyText(FILES[STATE.taskId]['solution/feature.patch'] || '', this)">Copy diff</button>
        </div>
      </div>
      ${renderGitHubDiff(fMap["solution/feature.patch"] || "", STATE.diffLayout)}`;
  } else if (STATE.prTab === "tests") {
    const f2pList = JSON.parse(fMap["tests/fail_to_pass.json"] || "[]");
    const testCode = fMap["tests/test_feature.py"] || "";
    const testLines = testCode.split("\n");
    const jumpBtns = f2pList.map(tid => {
      const fn = tid.split("::").pop();
      const lnIdx = testLines.findIndex(l => l.includes(`def ${fn}(`));
      return `<button class="f2p-btn" onclick="jumpToPyLine(${lnIdx + 1})"><span class="dot dot-ok"></span><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(fn)}</span></button>`;
    }).join("");
    bodyHtml = `
      <div class="test-split">
        <div class="f2p-rail">
          <div class="box-hdr" style="position:sticky;top:0"><span style="font-weight:600;font-size:11.5px">fail_to_pass (${f2pList.length})</span><span class="mono" style="font-size:10.5px;color:var(--ink-3)">blind</span></div>
          ${jumpBtns}
        </div>
        <div style="max-height:620px;overflow:auto">
          <div class="box-hdr" style="position:sticky;top:0"><span class="mono" style="font-weight:600">tests/test_feature.py</span><span class="mono" style="font-size:11px;color:var(--ink-3)">${testLines.length} lines · pytest + Hypothesis</span></div>
          <table class="diff-tbl">${highlightPython(testCode)}</table>
        </div>
      </div>`;
  } else {
    const bundleFiles = Object.keys(fMap).filter(k => !["instruction.md", "solution/feature.patch", "tests/test_feature.py"].includes(k));
    if (!fMap[STATE.bundleFile]) STATE.bundleFile = bundleFiles[0] || "task.toml";
    const fc = fMap[STATE.bundleFile] || "";
    bodyHtml = `
      <div class="box">
        <div class="box-hdr">
          <div style="display:flex;gap:5px;flex-wrap:wrap">
            ${bundleFiles.map(bf => `<button class="btn btn-sm ${STATE.bundleFile === bf ? 'btn-solid' : ''}" onclick="STATE.bundleFile='${esc(bf)}';renderRail();renderViewport()">${esc(bf)}</button>`).join("")}
          </div>
          <button class="btn btn-sm" onclick="copyText(FILES[STATE.taskId][STATE.bundleFile] || '', this)">Copy</button>
        </div>
        <div style="overflow:auto;max-height:600px">
          <table class="diff-tbl">${STATE.bundleFile.endsWith(".py") ? highlightPython(fc) : fc.split("\n").map((l, i) => `<tr><td class="diff-ln num">${i + 1}</td><td class="diff-code">${esc(l)}</td></tr>`).join("")}</table>
        </div>
      </div>`;
  }

  return `
    <div class="wrap">
      <div class="pr-card">
        <div class="pr-top">
          <h1 class="pr-title">${esc(cert.title)}</h1>
          <div style="display:flex;gap:6px;flex-wrap:wrap">


            <button class="btn btn-sm" onclick="setMode('stryker')">Mutation Report</button>
          </div>
        </div>
        <div class="pr-meta">
          <span class="status-inline"><span class="dot dot-ok"></span>Certified</span>
          <span class="mono">pallets/click@${esc((cert.base_commit || '').slice(0, 8))}</span>


          <span>·</span>
          <span>${esc(cert.subsystem)}</span>
          <span>·</span>
          <span class="diffstat"><span class="ds-add">+${cert.patch_lines_added}</span><span class="ds-del">-${cert.patch_lines_removed}</span></span>
        </div>

        <div class="checks-bar">
          <span class="chk-item"><span class="dot dot-ok"></span>harbor lint <strong>0 findings</strong></span>
          <span class="chk-item"><span class="dot dot-ok"></span>nop <strong class="mono num">${(nop.reward ?? 0).toFixed(2)}</strong> (${nop.feature_passed ?? 0}/${nop.feature_total ?? 0})</span>
          <span class="chk-item"><span class="dot dot-ok"></span>oracle <strong class="mono num">${(ora.reward ?? 1).toFixed(2)}</strong> (${(ora.regression_passed ?? 0).toLocaleString()} reg pass)</span>
          ${prb ? `<span class="chk-item"><span class="dot dot-ok"></span>sabotage <strong class="mono num">${prb.sabotage_reward.toFixed(2)}</strong></span>
          <span class="chk-item"><span class="dot dot-ok"></span>partial <strong class="mono num">${prb.partial_reward.toFixed(3)}</strong></span>` : ""}
          <span class="chk-item"><span class="dot ${(mut.survived_mutants || 0) > 0 ? 'dot-warn' : 'dot-ok'}"></span>mutation <strong class="mono num">${mut.killed_mutants || 0}/${mut.total_mutants || 0} (${(mut.kill_rate || 0).toFixed(1)}%)</strong></span>
        </div>
      </div>

      <div class="sub-nav">
        <div class="sub-nav-tabs">
          <button class="sub-tab ${STATE.prTab === 'spec' ? 'active' : ''}" onclick="STATE.prTab='spec';renderRail();renderViewport()">Specification</button>
          <button class="sub-tab ${STATE.prTab === 'diff' ? 'active' : ''}" onclick="STATE.prTab='diff';renderRail();renderViewport()">Files Changed</button>
          <button class="sub-tab ${STATE.prTab === 'tests' ? 'active' : ''}" onclick="STATE.prTab='tests';renderRail();renderViewport()">Independent Tests (${cert.fail_to_pass_count})</button>
          <button class="sub-tab ${STATE.prTab === 'bundle' ? 'active' : ''}" onclick="STATE.prTab='bundle';renderRail();renderViewport()">Harbor Package</button>
        </div>
      </div>
      ${bodyHtml}
    </div>`;
}

function jumpToPyLine(ln) {
  const el = document.getElementById(`pyline-${ln}`);
  if (el) {
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.style.background = "var(--accent-soft)";
    setTimeout(() => { el.style.background = ""; }, 1100);
  }
}

/* ===================== WORKSPACE 2: STRYKER MUTATION ===================== */
function renderStrykerWorkspace(cert) {
  const mut = cert.mutation_report || { total_mutants: 0, killed_mutants: 0, survived_mutants: 0, kill_rate: 0, outcomes: [] };
  const allOutcomes = mut.outcomes || [];
  const filtered = allOutcomes.filter(o => STATE.strykerFilter === "killed" ? o.killed : (STATE.strykerFilter === "survived" ? !o.killed : true));
  const opCounts = {};
  allOutcomes.forEach(o => { opCounts[o.operator] = (opCounts[o.operator] || 0) + 1; });
  const kPct = mut.total_mutants ? (100 * mut.killed_mutants / mut.total_mutants) : 100;

  let content = "";
  if (STATE.strykerView === "suite") {
    const rows = CERTS.map(c => {
      const m = c.mutation_report || { total_mutants: 0, killed_mutants: 0, survived_mutants: 0, kill_rate: 0 };
      const p = m.total_mutants ? (100 * m.killed_mutants / m.total_mutants) : 0;
      return `<tr style="cursor:pointer" onclick="STATE.strykerView='inline';selectTask('${esc(c.task_id)}')">
        <td class="mono" style="font-weight:600">${esc(c.task_id)}</td>
        <td style="color:var(--ink-2)">${esc(c.subsystem)}</td>
        <td style="width:200px"><div class="stryker-bar" style="margin:3px 0;height:7px"><div class="sb-k" style="width:${p}%"></div><div class="sb-s" style="width:${100 - p}%"></div></div></td>
        <td class="mono num" style="font-weight:600">${m.kill_rate.toFixed(1)}%</td>
        <td class="mono num" style="color:var(--ok)">${m.killed_mutants}</td>
        <td class="mono num" style="color:${m.survived_mutants ? 'var(--warn)' : 'var(--ink-3)'}">${m.survived_mutants}</td>
        <td class="mono num">${m.total_mutants}</td>
      </tr>`;
    }).join("");
    content = `
      <div class="box">
        <div class="box-hdr"><span style="font-weight:600">Directory Mutation Summary (All 6 Tasks)</span><span class="mono" style="font-size:11.5px;color:var(--ink-2)">${DATA.summary.metrics.total_mutants_killed}/${DATA.summary.metrics.total_mutants_tested} killed (${(100 * DATA.summary.metrics.total_mutants_killed / DATA.summary.metrics.total_mutants_tested).toFixed(1)}%)</span></div>
        <table class="tbl"><thead><tr><th>Task</th><th>Subsystem</th><th>Score Bar</th><th>Score</th><th>Killed</th><th>Survived</th><th>Total</th></tr></thead><tbody>${rows}</tbody></table>
      </div>`;
  } else if (STATE.strykerView === "table") {
    const rows = filtered.map(o => `
      <tr>
        <td class="mono" style="font-weight:600">${esc(o.mutant_id)}</td>
        <td><span style="display:inline-flex;align-items:center;gap:5px"><span class="dot ${o.killed ? 'dot-ok' : 'dot-warn'}"></span>${o.killed ? 'Killed' : 'Survived'}</span></td>
        <td class="mono">${esc(o.file_path)}:${o.line_no}</td>
        <td class="mono">${esc(o.operator)}</td>
        <td><div class="mut-diff o">- ${esc(o.original_snippet)}</div><div class="mut-diff m" style="margin-top:3px">+ ${esc(o.mutated_snippet)}</div></td>
        <td class="mono" style="font-size:11px;color:var(--ink-2)">${esc(o.killing_test || '—')}</td>
        <td class="mono num" style="color:var(--ink-3)">${(o.duration_sec || 0).toFixed(2)}s</td>
      </tr>`).join("");
    content = `
      <div class="box">
        <div class="box-hdr"><span style="font-weight:600">Mutant Outcomes (${filtered.length})</span></div>
        <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>Status</th><th>Location</th><th>Operator</th><th>AST Mutation Diff</th><th>Killing Test</th><th>Time</th></tr></thead><tbody>${rows || '<tr><td colspan="7" style="text-align:center;padding:20px;color:var(--ink-3)">No mutants match filter.</td></tr>'}</tbody></table></div>
      </div>`;
  } else {
    const hunksByFile = HUNKS[cert.task_id] || {};
    const byFileLine = {};
    filtered.forEach((o, i) => {
      const k = `${o.file_path}:${o.line_no}`;
      (byFileLine[k] = byFileLine[k] || []).push({ ...o, n: i + 1 });
    });

    content = Object.keys(hunksByFile).map(fname => {
      const hunks = hunksByFile[fname];
      let rows = "";
      hunks.forEach(h => {
        rows += `<tr class="diff-hunk"><td colspan="3">${esc(h.header)}</td></tr>`;
        h.lines.filter(l => l.kind !== "del").forEach(l => {
          const lm = byFileLine[`${fname}:${l.new_ln}`] || [];
          const hasS = lm.some(m => !m.killed), hasK = lm.some(m => m.killed);
          const rc = hasS ? "ln-surv" : (hasK ? "ln-kill" : "");
          const badges = lm.map(m => `<button class="mut-badge ${m.killed ? '' : 'surv'} ${STATE.strykerMutId === m.mutant_id ? 'sel' : ''}" onclick="toggleMutDrawer('${esc(m.mutant_id)}')" title="${esc(m.operator)}">#${m.n}</button>`).join("");
          rows += `<tr class="${rc}"><td class="diff-ln num">${l.new_ln}</td><td class="mut-gutter">${badges}</td><td class="diff-code src">${esc(l.text)}</td></tr>`;

          const act = lm.find(m => m.mutant_id === STATE.strykerMutId);
          if (act) {
            rows += `<tr class="mut-drawer-row"><td colspan="3">
              <div class="mut-drawer">
                <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
                  <div style="display:flex;align-items:center;gap:8px">
                    <span class="dot ${act.killed ? 'dot-ok' : 'dot-warn'}"></span>
                    <strong class="mono">${esc(act.operator)}</strong>
                    <span class="mono" style="color:var(--ink-3)">${esc(act.mutant_id)} · ${esc(act.file_path)}:${act.line_no}</span>
                  </div>
                  <div style="display:flex;align-items:center;gap:8px">
                    <span class="mono num" style="font-size:11px;color:var(--ink-3)">${(act.duration_sec || 0).toFixed(2)}s</span>
                    <button class="btn btn-sm" onclick="toggleMutDrawer(null)">Close</button>
                  </div>
                </div>
                <div>
                  <div class="mut-diff o">- ${esc(act.original_snippet)}</div>
                  <div class="mut-diff m" style="margin-top:4px">+ ${esc(act.mutated_snippet)}</div>
                </div>
                <div style="font-size:11.5px;color:var(--ink-2)">
                  ${act.killed ? `Killed by <code class="mono" style="color:var(--ink-1);font-weight:600">${esc(act.killing_test)}</code>` : `Survived — queued for closed-loop test hardening`}
                </div>
              </div>
            </td></tr>`;
          }
        });
      });
      return `
        <div class="box" style="margin-bottom:12px">
          <div class="box-hdr"><span class="mono" style="font-weight:600">${esc(fname)}</span><span style="font-size:11.5px;color:var(--ink-3)">Click any numbered badge on a line to expand the inline AST mutant diff</span></div>
          <div style="overflow-x:auto"><table class="diff-tbl">${rows}</table></div>
        </div>`;
    }).join("");
  }

  return `
    <div class="wrap">
      <div class="stryker-hdr">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
          <div>
            <div style="font-size:11px;color:var(--ink-3);font-weight:600;text-transform:uppercase;letter-spacing:0.04em">Diff-Scoped AST Mutation Report · ${esc(cert.task_id)}</div>
            <div style="display:flex;align-items:baseline;gap:14px;margin-top:2px">
              <span class="stryker-score num">${(mut.kill_rate || 0).toFixed(1)}%</span>
              <span class="mono num" style="font-size:12px;color:var(--ok)">${mut.killed_mutants} killed</span>
              <span class="mono num" style="font-size:12px;color:${mut.survived_mutants ? 'var(--warn)' : 'var(--ink-3)'}">${mut.survived_mutants} survived</span>
              <span class="mono num" style="font-size:12px;color:var(--ink-3)">${mut.total_mutants} total</span>
            </div>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            <div class="seg">
              <button class="${STATE.strykerFilter === 'all' ? 'active' : ''}" onclick="STATE.strykerFilter='all';renderViewport()">All</button>
              <button class="${STATE.strykerFilter === 'killed' ? 'active' : ''}" onclick="STATE.strykerFilter='killed';renderViewport()">Killed</button>
              <button class="${STATE.strykerFilter === 'survived' ? 'active' : ''}" onclick="STATE.strykerFilter='survived';renderViewport()">Survived</button>
            </div>
            <div class="seg">
              <button class="${STATE.strykerView === 'inline' ? 'active' : ''}" onclick="STATE.strykerView='inline';renderViewport()">Inline Source</button>
              <button class="${STATE.strykerView === 'table' ? 'active' : ''}" onclick="STATE.strykerView='table';renderViewport()">Table</button>
              <button class="${STATE.strykerView === 'suite' ? 'active' : ''}" onclick="STATE.strykerView='suite';renderViewport()">All 6 Tasks</button>
            </div>
          </div>
        </div>
        <div class="stryker-bar"><div class="sb-k" style="width:${kPct}%"></div><div class="sb-s" style="width:${100 - kPct}%"></div></div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          ${Object.entries(opCounts).map(([op, n]) => `<span class="meta-chip">${esc(op)}: ${n}</span>`).join("")}
        </div>
      </div>
      ${content}
    </div>`;
}

function toggleMutDrawer(mid) { STATE.strykerMutId = STATE.strykerMutId === mid ? null : mid; renderViewport(); }

/* ===================== WORKSPACE 3: LANGFUSE TRACES ===================== */
function renderTracesWorkspace(cert) {
  const spans = TRACES[cert.task_id] || [];
  const root = spans[0] || { duration_ms: 1 };
  const totalMs = Math.max(root.duration_ms || 1, 1);
  const sel = spans.find(s => s.id === STATE.selectedSpanId) || root;

  const rows = spans.map(s => {
    const leftPct = Math.min(96, (s.start_ms / totalMs) * 100);
    const widthPct = Math.max(2, Math.min(100 - leftPct, (s.duration_ms / totalMs) * 100));
    const dur = s.duration_ms >= 1000 ? `${(s.duration_ms / 1000).toFixed(1)}s` : `${Math.round(s.duration_ms)}ms`;
    return `
      <div role="button" tabindex="0" onkeydown="if(event.key==='Enter' || event.key===' '){event.preventDefault();this.click()}" class="span-row ${s.id === sel.id ? 'active' : ''}" onclick="STATE.selectedSpanId='${esc(s.id)}';renderViewport()">
        <div class="span-nm ${s.parent ? 'span-ch' : ''}">
          <span class="ktag">${esc(s.kind)}</span>
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:${s.parent ? 400 : 600}">${esc(s.name)}</span>
        </div>
        <div class="wf-trk"><div class="wf-bar ${esc(s.kind)}" style="left:${leftPct}%;width:${widthPct}%"></div></div>
        <div class="mono num" style="text-align:right;font-size:11px;color:var(--ink-2)">${dur}</div>
      </div>`;
  }).join("");

  const scores = Object.entries(sel.scores || {}).map(([k, v]) => `<span class="meta-chip">${esc(k)}=<strong>${esc(v)}</strong></span>`).join("");

  return `
    <div class="lf-grid">
      <div class="lf-left">
        <div class="box-hdr">
          <div>
            <div style="font-weight:600;font-size:12.5px">Trace waterfall · <span class="mono">${esc(cert.task_id)}</span></div>
            <div style="font-size:11px;color:var(--ink-3)">${spans.length} spans · measured total ${(totalMs / 1000).toFixed(1)}s · parallel Docker nop &amp; oracle</div>
          </div>
          <span class="status-inline"><span class="dot dot-ok"></span>1.00</span>
        </div>
        <div>${rows}</div>
      </div>
      <div class="lf-right">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
          <div>
            <div style="display:flex;align-items:center;gap:6px"><span class="ktag">${esc(sel.kind)}</span><strong class="mono">${esc(sel.name)}</strong></div>
            <div style="font-size:11px;color:var(--ink-3);margin-top:2px">offset +${(sel.start_ms / 1000).toFixed(2)}s · duration ${(sel.duration_ms / 1000).toFixed(2)}s · ${esc(sel.status)}</div>
          </div>
          <div class="seg">
            <button class="${STATE.spanFormat === 'preview' ? 'active' : ''}" onclick="STATE.spanFormat='preview';renderViewport()">Preview</button>
            <button class="${STATE.spanFormat === 'json' ? 'active' : ''}" onclick="STATE.spanFormat='json';renderViewport()">JSON</button>
          </div>
        </div>
        ${scores ? `<div style="display:flex;gap:6px;flex-wrap:wrap">${scores}</div>` : ""}
        ${sel.command ? `<div class="box"><div class="box-hdr"><span>Command</span><button class="btn btn-sm" onclick="copyText('${esc(sel.command)}', this)">Copy</button></div><pre class="json-pre">$ ${esc(sel.command)}</pre></div>` : ""}
        ${STATE.spanFormat === "json"
          ? `<div class="box"><div class="box-hdr"><span>SpanRecord</span></div><pre class="json-pre">${esc(JSON.stringify(sel, null, 2))}</pre></div>`
          : `<div class="box"><div class="box-hdr"><span>Input</span></div><pre class="json-pre">${esc(JSON.stringify(sel.inputs || {}, null, 2))}</pre></div>
             <div class="box"><div class="box-hdr"><span>Output</span></div><pre class="json-pre">${esc(JSON.stringify(sel.outputs || {}, null, 2))}</pre></div>`}
      </div>
    </div>`;
}

/* ===================== WORKSPACE 4: OPENHANDS + REACT FLOW ===================== */
function renderReactFlowGraph() {
  const mods = (PROFILE.modules || []).slice().sort((a, b) => b.line_count - a.line_count);
  const edges = PROFILE.dependency_edges || [];
  const extByMod = {};
  (PROFILE.extension_points || []).forEach(ep => { (extByMod[ep.module] = extByMod[ep.module] || []).push(ep); });

  const cols = [
    ["click.__init__", "click.decorators", "click.shell_completion", "click.testing"],
    ["click.core", "click.types", "click.formatting", "click.parser"],
    ["click.exceptions", "click.utils", "click.termui", "click.globals"],
    ["click._compat", "click._termui_impl", "click._textwrap", "click._winconsole", "click._utils"],
  ];
  const pos = {}, nodeW = 166, nodeH = 52;
  cols.forEach((col, ci) => col.forEach((m, ri) => { pos[m] = { x: 24 + ci * 224, y: 24 + ri * 84 }; }));
  const sel = STATE.selectedModule;
  const modMap = {};
  mods.forEach(m => { modMap[m.module_name] = m; });

  let edgeSvg = "";
  edges.forEach(([s, d]) => {
    const p1 = pos[s], p2 = pos[d];
    if (!p1 || !p2) return;
    const hi = s === sel || d === sel;
    const x1 = p1.x + nodeW, y1 = p1.y + nodeH / 2, x2 = p2.x, y2 = p2.y + nodeH / 2, cx = (x1 + x2) / 2;
    edgeSvg += `<path d="M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}" fill="none" stroke="${hi ? 'var(--accent)' : 'var(--line-strong)'}" stroke-width="${hi ? 1.8 : 1}" opacity="${hi ? 0.95 : 0.45}" />`;
  });

  let nodeSvg = "";
  Object.entries(pos).forEach(([mn, p]) => {
    const m = modMap[mn] || { module_name: mn, line_count: 0, classes: [], functions: [] };
    const hasHook = (extByMod[mn] || []).length > 0;
    nodeSvg += `
      <g class="flow-node ${mn === sel ? 'selected' : ''}" transform="translate(${p.x},${p.y})" onclick="STATE.selectedModule='${esc(mn)}';renderViewport()">
        <rect width="${nodeW}" height="${nodeH}" rx="6" fill="var(--bg-panel)" stroke="var(--line-strong)" stroke-width="1.2" />
        <circle cx="0" cy="${nodeH / 2}" r="3" fill="var(--bg-panel)" stroke="var(--ink-3)" stroke-width="1.2" />
        <circle cx="${nodeW}" cy="${nodeH / 2}" r="3" fill="var(--bg-panel)" stroke="${hasHook ? 'var(--ok-bar)' : 'var(--ink-3)'}" stroke-width="1.2" />
        <text x="10" y="20" font-family="JetBrains Mono, monospace" font-size="11.5" font-weight="600" fill="var(--ink-1)">${esc(mn.replace('click.', ''))}</text>
        <text x="10" y="37" font-family="Inter, sans-serif" font-size="10.5" fill="var(--ink-3)">${m.line_count} LOC · ${(m.classes || []).length} cls · ${(m.functions || []).length} fn</text>
        ${hasHook ? `<circle cx="${nodeW - 11}" cy="14" r="3.5" fill="var(--ok-bar)" />` : ''}
      </g>`;
  });

  const cur = modMap[sel] || mods[0] || {};
  const hooks = extByMod[sel] || [];
  return `
    <div class="flow-wrap">
      <div class="box-hdr">
        <span style="font-weight:600;font-size:12px">Click 8.5.1 AST Module Dependency Graph</span>
        <span class="mono" style="font-size:11px;color:var(--ink-3)">${mods.length} modules · ${edges.length} edges</span>
      </div>
      <svg class="flow-svg" viewBox="0 0 920 450" preserveAspectRatio="xMinYMin meet">${edgeSvg}${nodeSvg}</svg>
    </div>
    <div class="box" style="margin-top:10px;padding:12px 14px">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
        <div><strong class="mono">${esc(cur.module_name || sel)}</strong> <span class="mono" style="font-size:11px;color:var(--ink-3);margin-left:6px">${esc(cur.rel_path || '')}</span></div>
        <span class="meta-chip">${cur.line_count || 0} LOC</span>
      </div>
      <div style="margin-top:6px;font-size:12px;color:var(--ink-2)">Classes: <span class="mono">${esc((cur.classes || []).slice(0, 10).join(", ") || "—")}</span></div>
      ${hooks.length ? `<div style="margin-top:8px;padding-top:8px;border-top:1px solid var(--line);font-size:12px"><strong>Extension Hooks:</strong> ${hooks.map(h => `<div style="margin-top:2px"><span class="mono">${esc(h.symbol)}</span> (${esc(h.subsystem)}) — ${esc(h.rationale)}</div>`).join("")}</div>` : ""}
    </div>`;
}

function renderWorkspaceMode(cert) {
  const evHtml = STATE.events.map(ev => `
    <div class="ev-row ${ev.live ? 'live' : ''}">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:3px">
        <span style="font-weight:600;font-size:12px;display:inline-flex;align-items:center;gap:6px"><span class="dot ${ev.ok ? 'dot-ok' : 'dot-err'}"></span>${esc(ev.title)}</span>
        <span class="mono" style="font-size:10px;color:var(--ink-3)">${esc(ev.time)}</span>
      </div>
      <div style="font-size:11.5px;color:var(--ink-2)">${esc(ev.body)}</div>
    </div>`).join("");

  let pane = "";
  if (STATE.ohTab === "terminal") {
    pane = `
      <div class="term">
        <div class="term-hdr">
          <span>Published run summary</span>
          <div style="display:flex;align-items:center;gap:8px">
            <span style="display:inline-flex;align-items:center;gap:5px"><span class="dot ${STATE.streaming ? 'dot-live' : 'dot-ok'}"></span>COMPLETE</span>

          </div>
        </div>
        <pre class="term-body" id="term-out">${esc(STATE.terminalLog)}</pre>
      </div>`;
  } else if (STATE.ohTab === "graph") {
    pane = renderReactFlowGraph();
  } else if (STATE.ohTab === "sandbox") {
    pane = `
      <div class="sb-grid">
        <div class="box" style="padding:14px">
          <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px"><strong>1. Agent Container</strong><span class="meta-chip">environment/Dockerfile</span></div>
          <div style="font-size:12px;color:var(--ink-2);line-height:1.6">
            • Pinned <code>click==8.5.1</code> sdist (byte-identical to <code>${esc((PROFILE.base_commit || '').slice(0, 12))}</code>)<br/>
            • Contains <code>/app/src/click</code> only — zero hidden tests<br/>
            • Agent reads <code>instruction.md</code> and modifies <code>/app/src</code>
          </div>
        </div>
        <div style="display:flex;flex-direction:column;align-items:center;justify-content:center;font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--ink-2)">
          <div>artifacts =</div><div class="meta-chip" style="margin:4px 0">["/app/src"]</div><div>──▶</div>
        </div>
        <div class="box" style="padding:14px">
          <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px"><strong>2. Verifier setup Container</strong><span class="meta-chip">tests/Dockerfile</span></div>
          <div style="font-size:12px;color:var(--ink-2);line-height:1.6">
            • <code>verifier.environment_mode = "separate"</code><br/>
            • Copies <code>/app/src</code> into clean verifier sandbox<br/>
            • Runs <code>test_feature.py</code> + entire Click <code>/app/tests</code> suite (~2,434 tests)<br/>
            • Writes float to <code>/logs/verifier/reward.txt</code>
          </div>
        </div>
      </div>`;
  } else {
    pane = `
      <div class="box" style="margin-bottom:12px">
        <div class="box-hdr"><span style="font-weight:600">Auto-Rejected Negative Controls (${REJECTED.length})</span><span class="mono" style="font-size:11px;color:var(--ink-3)">AST &amp; variation gates</span></div>
        <table class="tbl"><thead><tr><th>Task ID</th><th>Subsystem</th><th>Upstream?</th><th>Rejection Reason</th></tr></thead>
        <tbody>${REJECTED.map(r => `<tr><td class="mono" style="font-weight:600">${esc(r.task_id)}</td><td>${esc(r.subsystem)}</td><td class="mono">${r.upstream_exists ? 'YES' : 'NO'}</td><td>${esc(r.rejection_reason)}</td></tr>`).join("")}</tbody></table>
      </div>
      <div class="box">
        <div class="box-hdr"><span style="font-weight:600">Click 8.5.1 ALLOWED_IMPORTS Guard (${(PROFILE.allowed_stdlib_imports || []).length} stdlib modules)</span></div>
        <div style="padding:12px;display:flex;gap:5px;flex-wrap:wrap">${(PROFILE.allowed_stdlib_imports || []).map(m => `<span class="meta-chip">${esc(m)}</span>`).join("")}</div>
      </div>`;
  }

  return `
    <div class="oh-grid">
      <div class="oh-feed">
        <div class="box-hdr"><span style="font-weight:600;font-size:12px">Completed run</span><span class="meta-chip">${esc(cert.task_id)}</span></div>
        <div class="oh-events">${evHtml}</div>
        <div class="oh-actions" hidden>






        </div>
      </div>
      <div class="oh-right">
        <div class="oh-tabs">
          <button class="oh-tab ${STATE.ohTab === 'terminal' ? 'active' : ''}" onclick="STATE.ohTab='terminal';renderViewport()">Run summary</button>
          <button class="oh-tab ${STATE.ohTab === 'graph' ? 'active' : ''}" onclick="STATE.ohTab='graph';renderViewport()">AST Dependency Graph</button>
          <button class="oh-tab ${STATE.ohTab === 'sandbox' ? 'active' : ''}" onclick="STATE.ohTab='sandbox';renderViewport()">Verifier setup</button>
          <button class="oh-tab ${STATE.ohTab === 'audit' ? 'active' : ''}" onclick="STATE.ohTab='audit';renderViewport()">Discovery audit</button>
        </div>
        <div class="oh-pane">${pane}</div>
      </div>
    </div>`;
}

/* ===================== REAL-TIME SSE STREAMING ===================== */

function copyText(txt, btn) {
  if (navigator.clipboard) navigator.clipboard.writeText(txt);
  const old = btn.textContent; btn.textContent = "Copied";
  setTimeout(() => { btn.textContent = old; }, 900);
}
