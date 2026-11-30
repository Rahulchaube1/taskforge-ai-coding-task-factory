const views = [
  {id:"overview", label:"Overview", icon:"layout-dashboard"},
  {id:"pr", label:"Task explorer", icon:"panels-top-left"},
  {id:"stryker", label:"Mutations", icon:"fingerprint"},
  {id:"traces", label:"Traces", icon:"activity"},
  {id:"workspace", label:"Workspace", icon:"square-terminal"}
];
const catalog = {
  "click-option-mutex-requires": ["Option constraints", "Parameter validation", "settings-2"],
  "click-param-type-duration": ["Duration parameter", "Types and shell completion", "timer"],
  "click-group-command-aliases": ["Command aliases", "Group routing", "git-fork"],
  "click-config-file-default-map": ["Configuration defaults", "Context and configuration", "layers"],
  "click-command-cli-schema-export": ["CLI schema export", "Schema and introspection", "braces"],
  "click-testing-runner-assertions": ["Runner assertions", "Testing and streams", "square-terminal"]
};
const names = cert => catalog[cert.task_id] || [cert.title, cert.subsystem, "package"];
const el = id => document.getElementById(id);
const icon = name => `<svg class="icon" aria-hidden="true" focusable="false"><use href="assets/icons.svg#i-${name}"/></svg>`;
const fmt = n => Number(n).toLocaleString("en-US");
const route = (mode, tid = STATE.taskId) => mode === "overview" ? "#overview" : `#${mode}/${encodeURIComponent(tid)}`;
const outcomeCount = key => CERTS.reduce((n,c) => n + (c.oracle_trial?.[key] || 0), 0);

function renderOverview() {
  const m = DATA.summary.metrics;
  const stats = [
    ["Certified tasks", m.tasks_certified, "shield-check", `of ${CERTS.length} generated`],
    ["Feature tests", outcomeCount("feature_passed"), "flask-conical", "passed on reference solutions"],
    ["Regression checks", outcomeCount("regression_passed"), "list-checks", "passed on reference solutions"],
    ["Harbor trials", CERTS.reduce((n,c) => n+Boolean(c.nop_trial)+Boolean(c.oracle_trial),0), "layers", "baseline and reference"]
  ];
  const kpis = stats.map(([label,value,glyph,detail]) => `<div class="kpi"><dt>${icon(glyph)}${label}</dt><dd>${fmt(value)}</dd><small>${detail}</small></div>`).join("");
  const rows = CERTS.map(c => {
    const [title,group,glyph] = names(c);
    return `<tr><th scope="row"><a class="task-link" href="${route("pr",c.task_id)}"><span class="task-glyph">${icon(glyph)}</span><span><b>${esc(title)}</b><small>${esc(group)}</small></span></a></th>
      <td class="test-ct"><span>${c.oracle_trial.feature_passed} / ${c.oracle_trial.feature_total}</span></td>
      <td class="patch-ct"><span>+${c.patch_lines_added}</span><span>−${c.patch_lines_removed}</span></td>
      <td class="open-col"><a href="${route("pr",c.task_id)}" tabindex="-1" aria-label="Explore ${esc(title)}">${icon("arrow-right")}</a></td></tr>`;
  }).join("");
  const killed = m.total_mutants_killed, tested = m.total_mutants_tested;
  const matrix = CERTS.map(c => {
    const report = c.mutation_report;
    const cells = report.outcomes.map(o => `<i class="${o.killed ? "detected" : "survived"}"></i>`).join("");
    const label = `${names(c)[0]}, ${report.killed_mutants} of ${report.total_mutants} detected`;
    return `<a class="matrix-row" href="${route("stryker",c.task_id)}" aria-label="${esc(label)}"><span>${esc(names(c)[0])}</span><span class="matrix-cells" aria-hidden="true">${cells}</span><strong>${report.killed_mutants}/${report.total_mutants}</strong></a>`;
  }).join("");
  const date = new Intl.DateTimeFormat(undefined,{dateStyle:"medium"}).format(new Date(DATA.summary.completed_at));
  const survivor = CERTS.find(c => c.mutation_report.survived_mutants);
  el("overview").innerHTML = `<div class="crumb run-crumb">${icon("git-branch")}<a href="${esc(PROFILE.repo_url)}">${esc(PROFILE.repo_name)}</a><span>/</span><span>Run report</span></div>
    <div class="intro"><div><h1>Benchmark overview</h1><p>Feature benchmarks for Click ${esc(PROFILE.git_tag)}, tested against the upstream suite.</p></div>
      <a class="action report-download" href="report.json" download="taskforge-click-report.json">${icon("download")}Download report</a></div>
    <div class="run-meta"><span class="certified">${icon("circle-check")}Run certified</span><span>${icon("git-commit-horizontal")}<a href="${esc(PROFILE.repo_url)}/commit/${PROFILE.base_commit}"><code>${esc(PROFILE.base_commit.slice(0,8))}</code></a></span><time datetime="${esc(DATA.summary.completed_at)}">${esc(date)}</time></div>
    <dl class="kpi-strip">${kpis}</dl>
    <div class="report-grid">
      <section class="catalog-panel" aria-labelledby="tasks-title"><div class="panel-top"><h2 id="tasks-title">Task catalog</h2><span class="catalog-count">${CERTS.length} tasks</span></div>
        <table class="catalog-table"><thead><tr><th scope="col">Task</th><th scope="col" class="test-ct">Tests passed</th><th scope="col" class="patch-ct">Patch lines</th><th scope="col" class="open-col"><span class="sr-only">Explore</span></th></tr></thead><tbody>${rows}</tbody></table>
      </section>
      <aside class="analysis-panel" aria-labelledby="mutation-title"><div class="analysis-head">${icon("fingerprint")}<h2 id="mutation-title">Mutation analysis</h2></div>
        <div class="mutation-score">${tested ? (100*killed/tested).toFixed(1) : "0"}<span>%</span></div>
        <p class="score-caption">${killed} of ${tested} injected faults detected</p>
        <div class="matrix">${matrix}</div>
        <div class="matrix-legend"><span><i class="detected"></i>Detected</span><span><i class="survived"></i>Survived</span></div>
        ${survivor ? `<button class="survivor-link" type="button" id="survivor-link"><span>Inspect surviving mutation</span>${icon("arrow-up-right")}</button>` : ""}
      </aside>
    </div>`;
  el("overview").querySelectorAll(".matrix-row").forEach(row => row.addEventListener("click", () => {
    STATE.strykerView = "inline"; STATE.strykerFilter = "all"; STATE.strykerMutId = null;
  }));
  if (survivor) el("survivor-link").onclick = () => {
    STATE.strykerView = "table"; STATE.strykerFilter = "survived"; setMode("stryker",survivor.task_id);
  };
}

function renderRail() {
  const c = getCert();
  el("hdr-dl").href = `packages/${encodeURIComponent(c.task_id)}.tar.gz`;
  el("task-select").value = c.task_id;
  el("rail-tasks").innerHTML = CERTS.map(item => `<a href="${route(STATE.mode,item.task_id)}" ${item.task_id===c.task_id?'aria-current="true"':''}>${icon(names(item)[2])}<span>${esc(names(item)[0])}</span></a>`).join("");
  el("rail-files").replaceChildren(...Object.keys(FILES[c.task_id]||{}).map(file => {
    const b=document.createElement("button"); b.type="button"; b.textContent=file;
    b.onclick=()=>openFile(file);
    return b;
  }));
}

function openFile(file) {
  const tabs={"instruction.md":"spec","solution/feature.patch":"diff","tests/test_feature.py":"tests"};
  STATE.prTab=tabs[file]||"bundle";
  STATE.bundleFile=file;
  setMode("pr");
}

function renderViewport() {
  const cert=getCert(), vp=el("viewport");
  if (STATE.mode==="overview") return;
  const render={pr:renderPRWorkspace,stryker:renderStrykerWorkspace,traces:renderTracesWorkspace,workspace:renderWorkspaceMode};
  vp.innerHTML=render[STATE.mode](cert);
  vp.querySelectorAll("tr[onclick], .flow-node[onclick]").forEach(node => {
    node.setAttribute("tabindex","0"); node.setAttribute("role","button");
    node.addEventListener("keydown",event=>{if ([" ","Enter"].includes(event.key)){event.preventDefault();node.click();}});
  });
}

function showRoute() {
  const [requested,tid]=location.hash.slice(1).split("/");
  const mode=views.some(v=>v.id===requested) ? requested : "overview";
  const cert=CERTS.find(c=>encodeURIComponent(c.task_id)===tid)||getCert();
  if(cert.task_id!==STATE.taskId){STATE.strykerMutId=null;STATE.selectedSpanId="root";}
  STATE.taskId=cert.task_id; STATE.mode=mode;
  const overview=mode==="overview";
  document.body.dataset.view=mode;
  el("overview").hidden=!overview;
  el("inspector").hidden=overview;
  const label=views.find(v=>v.id===mode).label;
  document.title=`${overview?"Benchmark overview":label+" · "+names(cert)[0]} · TaskForge`;
  el("main-nav").querySelectorAll("a").forEach(a=>{
    a.href=route(a.dataset.mode);
    if(a.dataset.mode===mode)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");
  });
  el("detail-crumb").textContent=label;
  el("detail-title").textContent=mode==="stryker"?"Mutation report":mode==="traces"?"Pipeline traces":label;
  closeMenu();
  if(!overview){renderRail(); renderViewport();}
}
function setMode(mode,tid=STATE.taskId) {
  const next=route(mode,tid);
  if(location.hash===next)showRoute();else location.hash=next;
}
function selectTask(tid) {setMode(STATE.mode==="overview"?"pr":STATE.mode,tid);}
function closeMenu() {
  el("nav-trigger").setAttribute("aria-expanded","false"); el("nav-trigger").setAttribute("aria-label","Open navigation"); el("nav-trigger").innerHTML=icon("menu");
  el("main-nav").classList.remove("open");
}
function toggleMenu(){
  if(el("main-nav").classList.contains("open")){closeMenu();return;}
  el("main-nav").classList.add("open"); el("nav-trigger").setAttribute("aria-expanded","true");
  el("nav-trigger").setAttribute("aria-label","Close navigation");el("nav-trigger").innerHTML=icon("x");
}
function applyTheme(theme) {
  document.documentElement.dataset.theme=theme;
  const logo = theme === "dark" ? "assets/taskforge-mark-dark.png" : "assets/taskforge-mark.png";
  document.querySelector(".wordmark img").src = logo;
  document.querySelector('link[rel="icon"]').href = logo;
  document.querySelector('meta[name="theme-color"]').content =
    getComputedStyle(document.documentElement).getPropertyValue("--header-surface").trim();
  el("theme-btn").innerHTML=icon(theme==="dark"?"sun":"moon");
  el("theme-btn").setAttribute("aria-label",`Switch to ${theme==="dark"?"light":"dark"} theme`);
}
function toggleTheme(){
  const theme=document.documentElement.dataset.theme==="dark"?"light":"dark";
  applyTheme(theme);try{localStorage.setItem("taskforge-theme",theme);}catch{}
}

function renderResults(){
  const q=el("search-input").value.trim().toLowerCase();
  const items=[
    ...CERTS.map(c=>({label:names(c)[0],sub:c.task_id,icon:names(c)[2],act:()=>setMode("pr",c.task_id)})),
    ...views.map(v=>({label:v.label,sub:"Workbench view",icon:v.icon,act:()=>setMode(v.id)})),
    ...Object.keys(FILES[STATE.taskId]||{}).map(f=>({label:f,sub:names(getCert())[0],icon:"file-text",act:()=>openFile(f)})),
    ...(PROFILE.modules||[]).map(m=>({label:m.module_name,sub:"Dependency graph",icon:"network",act:()=>{STATE.selectedModule=m.module_name;STATE.ohTab="graph";setMode("workspace");}}))
  ];
  const matches=items.filter(x=>(x.label+" "+x.sub).toLowerCase().includes(q));
  const results=el("search-results");
  results.replaceChildren(...matches.map(x=>{
    const b=document.createElement("button");b.type="button";
    b.innerHTML=`${icon(x.icon)}<span><b>${esc(x.label)}</b><small>${esc(x.sub)}</small></span>${icon("arrow-right")}`;
    b.onclick=()=>{el("search-dialog").close();x.act();};return b;
  }));
  if(!matches.length)results.textContent="No matching tasks, views, files, or modules.";
}
function openPalette(){
  closeMenu();if(!el("search-dialog").open)el("search-dialog").showModal();
  el("search-input").value="";renderResults();el("search-input").focus();
}
el("search-trigger").onclick=openPalette;
el("close-search").onclick=()=>el("search-dialog").close();
el("search-input").oninput=renderResults;
el("search-dialog").addEventListener("click",e=>{if(e.target===el("search-dialog")){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();}});
el("search-dialog").addEventListener("keydown",e=>{
  const buttons=[...el("search-results").querySelectorAll("button")],i=buttons.indexOf(document.activeElement);
  if(e.key==="ArrowDown"&&buttons.length){e.preventDefault();buttons[(i+1)%buttons.length].focus();}
  if(e.key==="ArrowUp"&&i>=0){e.preventDefault();if(i===0)el("search-input").focus();else buttons[i-1].focus();}
  if(e.key==="Enter"&&document.activeElement===el("search-input")&&buttons.length){e.preventDefault();buttons[0].click();}
});
el("nav-trigger").onclick=toggleMenu;
el("main-nav").onclick=closeMenu;
el("main-nav").innerHTML=views.map(v=>`<a href="${route(v.id)}" data-mode="${v.id}">${icon(v.icon)}${v.label}</a>`).join("");
el("theme-btn").onclick=toggleTheme;
let theme="light";try{theme=localStorage.getItem("taskforge-theme")==="dark"?"dark":"light";}catch{}
applyTheme(theme);
el("task-select").innerHTML=CERTS.map(c=>`<option value="${esc(c.task_id)}">${esc(names(c)[0])}</option>`).join("");
el("task-select").onchange=e=>selectTask(e.target.value);
el("file-disclosure").open=matchMedia("(min-width:1100px)").matches;
document.addEventListener("keydown",e=>{
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){e.preventDefault();openPalette();return;}
  if(e.key==="Escape"){closeMenu();return;}
  if(e.altKey||e.ctrlKey||e.metaKey||el("search-dialog").open||e.target.closest("input,textarea,select,[contenteditable]"))return;
  if(e.key==="/"){e.preventDefault();openPalette();}
  else if(e.key==="t")toggleTheme();
  else if(["1","2","3","4"].includes(e.key))setMode(views[Number(e.key)].id);
  else if(STATE.mode!=="overview"&&["j","k"].includes(e.key)){
    const idx=CERTS.findIndex(c=>c.task_id===STATE.taskId);selectTask(CERTS[(idx+(e.key==="j"?1:-1)+CERTS.length)%CERTS.length].task_id);
  }
});
window.addEventListener("hashchange",()=>{showRoute();window.scrollTo(0,0);});
initEvents();renderOverview();showRoute();
