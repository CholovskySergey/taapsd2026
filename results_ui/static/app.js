const CRITS = ["typography", "color", "spatial"];
const CRIT_NAME = { typography: "Typography", color: "Color accuracy", spatial: "Spatial accuracy" };
const JUDGE_ORDER = ["jev", "typesafe", "qjudger", "unigen"];
const JUDGE_NAME = { jev: "JEV-27B-VL", typesafe: "TypeSafe Jev 1.14", qjudger: "Q-Judger", unigen: "UniGen offline (Qwen3-VL-32B)" };
const WORDING_ORDER = ["unigen", "qib_original", "original", "qib_mine", "mine"];
const WORDING_NAME = { unigen: "UniGen wording", qib_original: "QIB original", original: "QIB original", qib_mine: "QIB yours", mine: "QIB yours" };
const SIZE_ORDER = ["orig", "ts", "1024", "448"];
const SIZE_NAME = { orig: "original size", ts: "≤1568 px", "1024": "1024 px", "448": "448 px" };

const S = { tab: "summary", crit: "typography", runs: "all", judge: "", group: null };
let D = null;
const $ = (q) => document.querySelector(q);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (v, d = 2) => (v == null || Number.isNaN(v) ? "–" : Number(v).toFixed(d));
const pct = (v) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const split = (c) => { const [j, w, s] = c.split("|"); return { j, w, s }; };
const cfgLabel = (c) => { const { w, s } = split(c); return `${WORDING_NAME[w] || w} · ${SIZE_NAME[s] || s}`; };
const cfgFull = (c) => `${JUDGE_NAME[split(c).j]} · ${cfgLabel(c)}`;
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

function sortCfgs(cs) {
  const k = (c) => { const { j, w, s } = split(c); return [JUDGE_ORDER.indexOf(j), WORDING_ORDER.indexOf(w), SIZE_ORDER.indexOf(s)]; };
  return [...cs].sort((a, b) => { const x = k(a), y = k(b); for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] - y[i]; return 0; });
}
function configs() {
  return sortCfgs(Object.keys(D.marks)).filter((c) => !S.judge || split(c).j === S.judge);
}

// ---- colour helpers (sequential one hue, diverging two poles + neutral midpoint)
function hex2rgb(h) { const n = parseInt(h.replace("#", ""), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
function mix(a, b, t) {
  const A = hex2rgb(a), B = hex2rgb(b);
  return `rgb(${A.map((v, i) => Math.round(v + (B[i] - v) * t)).join(",")})`;
}
const seq = (t) => mix(css("--seq-0"), css("--seq-1"), Math.max(0, Math.min(1, t)) * 0.85);
const div = (v) => (v == null ? "transparent" : v >= 0 ? mix(css("--div-mid"), css("--series-1"), Math.min(1, v))
  : mix(css("--div-mid"), css("--div-neg"), Math.min(1, -v)));
const inkOn = (v) => (v != null && Math.abs(v) > 0.55 ? "#ffffff" : "var(--text-primary)");

// ---- tooltip
function tip(e, html) { const t = $("#tip"); t.innerHTML = html; t.hidden = false; t.style.left = Math.min(e.clientX + 14, innerWidth - 340) + "px"; t.style.top = e.clientY + 14 + "px"; }
function untip() { $("#tip").hidden = true; }

async function load() {
  $("#status").textContent = "loading…";
  D = await (await fetch("/api/all")).json();
  const n = Object.keys(D.marks).length;
  $("#status").textContent = n ? `${n} judge setups · ${D.meta.items.length} images` : "no marks yet — run postprocess.py";
  if (!S.group) S.group = D.meta.items[0]?.group;
  render();
}

function setTab(tab) {
  S.tab = tab;
  document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("on", x.dataset.tab === tab));
}

function bind() {
  const fromHash = location.hash.slice(1);
  if (["summary", "matrix", "images", "timing"].includes(fromHash)) setTab(fromHash);
  document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => {
    setTab(b.dataset.tab);
    history.replaceState(null, "", "#" + b.dataset.tab);
    render();
  }));
  $("#crit").addEventListener("change", (e) => { S.crit = e.target.value; render(); });
  $("#runs").addEventListener("change", (e) => { S.runs = e.target.value; render(); });
  $("#judge").addEventListener("change", (e) => { S.judge = e.target.value; render(); });
  $("#reload").addEventListener("click", async () => { await fetch("/api/reload"); load(); });
  $("#drawer-close").addEventListener("click", () => ($("#drawer").hidden = true));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("#drawer").hidden = true; });
}

function render() {
  for (const t of ["summary", "matrix", "images", "timing"]) $(`#tab-${t}`).hidden = S.tab !== t;
  ({ summary: renderSummary, matrix: renderMatrix, images: renderImages, timing: renderTiming })[S.tab]();
}

// ================================================================ Summary
function timePerRun(c) {
  const { j, s } = split(c);
  const size = j === "qjudger" || j === "unigen" ? "orig" : s;
  const rows = D.timing.filter((t) => t.judge === j && t.size === size);
  if (!rows.length) return null;
  const runs = rows.reduce((n, t) => n + (t.runs ? t.runs.length : 1), 0);
  return rows.reduce((n, t) => n + t.wall_s, 0) / runs;
}

function renderSummary() {
  const el = $("#tab-summary");
  const pc = D.analysis.per_config || {};
  const cs = configs().filter((c) => pc[c]);
  if (!cs.length) { el.innerHTML = `<div class="card"><p class="lead">No analysis yet. Run <code>python postprocess.py</code> in <code>experiment/</code>, then Reload.</p></div>`; return; }
  const sfx = S.runs === "run0" ? "_run0" : "";
  const nsub = (t) => ` <span class="nsub">${t}</span>`;
  const tauCol = (key, name, tip, how) => ({
    key, name, tip, f: (v) => fmt(v), best: "max",
    title: (st) => `averaged over ${st[key + "_n"]} of 25 prompts; ${how}`,
    note: (st) => (st[key + "_n"] != null && st[key + "_n"] < 25 ? nsub(st[key + "_n"]) : ""),
  });
  const pairShade = (v) => (v - 0.5) / 0.5;

  const strictCols = [
    { key: "human_pair_acc" + sfx, name: "Designer pairs", f: pct, shade: pairShade, best: "max",
      tip: "Share of image pairs (same prompt) where the judge prefers the image the designers' majority prefers. 50% = chance. A judge tie counts as half.",
      title: (st) => `${st.human_pairs} pairs with a designer majority; the judge tied ${pct(st["human_pair_ties" + sfx])} of them (a tie counts as half a hit)`,
      note: (st) => (st["human_pair_ties" + sfx] >= 0.2 ? nsub(pct(st["human_pair_ties" + sfx]) + " tied") : "") },
    tauCol("human_tau" + sfx, "τ designers", "Kendall τ-b between the judge's and the designers' ranking of a prompt's 4 images, averaged over prompts.",
      "prompts where the judge gives all 4 images one mark drop out"),
    { key: "identical_share", name: "Identical runs", f: pct, shade: (v) => v, best: "max", tip: "Share of images whose mark varies by at most 0.05 across all runs (max − min, mark scale 0–1)." },
    { key: "run_std", name: "Run SD", f: (v) => fmt(v, 3), best: "min", tip: "Mean standard deviation of an image's mark across runs (mark scale 0–1)." },
  ];
  const softCols = [
    { key: "human_pair_acc_soft" + sfx, name: "Designer pairs ≥", f: pct, shade: pairShade, best: "max",
      tip: "Share of designer-majority pairs where the judge gives the designer-preferred image a mark ≥ the other image's. A judge tie counts as agreement.",
      title: (st) => `${st.human_pairs} pairs with a designer majority; ${pct(st["human_pair_ties" + sfx])} are judge ties and count as hits` },
    tauCol("human_tau_soft" + sfx, "τ≥ designers", "(agreeing − opposing pairs) / pairs, over the pairs the designers' mean rank orders; a judge tie counts as agreeing. Averaged over prompts.",
      "a judge tie counts as agreement"),
    { key: "human_pair_ties" + sfx, name: "Judge ties", f: pct,
      tip: "Share of designer-majority pairs the judge scored equal: the pairs that move between the strict and the soft table." },
  ];

  el.innerHTML = `<div class="card">
    <h2 style="margin-top:0">Strict inequality (&gt;)</h2>
    <p class="lead">Each row is one judge setup. <b>Designer pairs</b> and <b>τ</b> compare the judge with the 5 TASTE designers within each prompt (marks ${S.runs === "run0" ? "from run 0 only" : "averaged over all runs"}). <b>Identical runs</b> and <b>Run SD</b> measure how much the judge's own marks move between runs; run 0 is each benchmark's default decoding; Q-Judger and UniGen runs 1–9 sample at temperature 0.3, while JEV-27B-VL and TypeSafe Jev have no sampling settings, so their runs repeat the identical request and any spread is the judge's own nondeterminism. A small grey number after τ = prompts it is averaged over (when fewer than 25); “tied” = share of designer-decided pairs the judge scored equal. Bold = best in column (τ only when it covers at least 20 prompts). Hover a column name or cell for details.</p>
    <div class="legend">Shading: <span class="ramp" style="background:linear-gradient(90deg, ${seq(0)}, ${seq(1)})"></span> chance (50%) / none → 100%</div>
    ${summaryTable(cs, pc, strictCols, true)}</div>
    <div class="card">
    <h2 style="margin-top:0">Soft inequality (≥)</h2>
    <p class="lead">Same comparisons with the designers, but the judge counts as agreeing when it gives the designer-preferred image a mark <b>≥</b> the other's, so a judge tie is agreement (strict table: half a hit in Designer pairs, left out of τ). <b>Designer pairs ≥</b> = strict value + half the <b>Judge ties</b> share. <b>τ≥</b> = (agreeing − opposing pairs) / pairs the designers' mean rank orders, per prompt, averaged over prompts. A judge that gives every image the same mark scores 100% and 1.00 here, so read these next to Judge ties. Run stability does not depend on the comparison; it is in the table above.</p>
    ${summaryTable(cs, pc, softCols, false)}</div>`;
}

function summaryTable(cs, pc, cols, withTime) {
  // a τ averaged over few prompts (judge ties the rest) is not eligible for "best"
  const eligible = (c, crit, key) => !key.startsWith("human_tau") || (pc[c][crit]?.[key + "_n"] ?? 25) >= 20;
  const bestOf = {};
  for (const crit of CRITS) for (const col of cols) {
    if (!col.best) continue;
    const vals = cs.filter((c) => eligible(c, crit, col.key)).map((c) => pc[c][crit]?.[col.key]).filter((v) => v != null);
    bestOf[crit + col.key] = vals.length ? (col.best === "max" ? Math.max(...vals) : Math.min(...vals)) : null;
  }
  let prevJudge = null;
  const rows = cs.map((c) => {
    const { j } = split(c);
    const first = j !== prevJudge; prevJudge = j;
    const cells = CRITS.flatMap((crit) => cols.map((col) => {
      const st = pc[c][crit] || {};
      const v = st[col.key];
      const bg = col.shade && v != null ? `background:${seq(col.shade(v))};color:${col.shade(v) > 0.6 ? "#fff" : "inherit"}` : "";
      const best = col.best && v != null && v === bestOf[crit + col.key] && eligible(c, crit, col.key) ? "best" : "";
      const title = col.title ? col.title(st) : "", note = col.note ? col.note(st) : "";
      return `<td class="${v == null ? "na" : ""} ${best}" style="${bg}" title="${esc(title)}">${col.f(v)}${note}</td>`;
    }));
    const t = withTime ? timePerRun(c) : null;
    const timeCell = withTime ? `<td>${t == null ? "–" : t.toFixed(0) + " s"}</td>` : "";
    return `<tr class="${first ? "judge-first" : ""}"><td class="l">${first ? `<b>${JUDGE_NAME[j]}</b>` : ""}</td><td class="l">${cfgLabel(c)}</td>${cells.join("")}${timeCell}</tr>`;
  });
  const head1 = `<tr><th></th><th></th>${CRITS.map((c) => `<th class="grp" colspan="${cols.length}">${CRIT_NAME[c]}</th>`).join("")}${withTime ? "<th></th>" : ""}</tr>`;
  const head2 = `<tr><th class="l">Judge</th><th class="l">Wording · image size</th>${CRITS.map(() => cols.map((c) => `<th title="${esc(c.tip)}">${c.name}</th>`).join("")).join("")}${withTime ? `<th title="Wall time of one run of this judge and image size (all wordings together)">Time / run</th>` : ""}</tr>`;
  return `<table class="t">${head1}${head2}${rows.join("")}</table>`;
}

// ================================================================ Judge vs judge
function renderMatrix() {
  const el = $("#tab-matrix");
  const pc = D.analysis.per_config || {}, pw = D.analysis.pairwise || {};
  const cs = configs().filter((c) => pc[c]);
  if (!cs.length) { el.innerHTML = `<div class="card"><p class="lead">No analysis yet.</p></div>`; return; }
  const names = ["Designers", ...cs];
  const val = (a, b) => {
    if (a === b) return null;
    if (a === "Designers" || b === "Designers") { const c = a === "Designers" ? b : a; return pc[c][S.crit]?.[S.runs === "run0" ? "human_tau_run0" : "human_tau"]; }
    const r = pw[`${a}||${b}`] || pw[`${b}||${a}`];
    return r?.[S.crit]?.within_prompt_tau;
  };
  const cell = 34, labW = 330, top = 24;
  const n = names.length, W = labW + n * cell + 10, H = top + n * cell + 10;
  let svg = `<svg width="${W}" height="${H}" role="img" aria-label="Agreement matrix">`;
  names.forEach((a, i) => {
    const lab = a === "Designers" ? "Designers (5, TASTE)" : `${JUDGE_NAME[split(a).j].split(" (")[0]} · ${cfgLabel(a)}`;
    svg += `<text x="${labW - 8}" y="${top + i * cell + cell / 2 + 4}" text-anchor="end" font-size="12" fill="var(--text-secondary)">${esc(lab)}  ${i + 1}</text>`;
    svg += `<text x="${labW + i * cell + cell / 2}" y="${top - 8}" text-anchor="middle" font-size="11" fill="var(--muted)">${i + 1}</text>`;
    names.forEach((b, k) => {
      const v = val(a, b);
      const x = labW + k * cell, y = top + i * cell;
      svg += `<rect class="mcell" data-a="${i}" data-b="${k}" x="${x + 1}" y="${y + 1}" width="${cell - 2}" height="${cell - 2}" rx="3" fill="${a === b ? "var(--grid)" : div(v)}"/>`;
      if (v != null) svg += `<text x="${x + cell / 2}" y="${y + cell / 2 + 4}" text-anchor="middle" font-size="10.5" pointer-events="none" fill="${inkOn(v)}">${v.toFixed(2).replace("0.", ".")}</text>`;
    });
  });
  svg += `</svg>`;
  el.innerHTML = `<div class="card">
    <p class="lead"><b>${CRIT_NAME[S.crit]}.</b> Kendall τ between two judges' rankings of each prompt's 4 images, averaged over the prompts where both judges separate the images (marks averaged over all runs; hover for the prompt count). The first row and column compare each judge with the designers${S.runs === "run0" ? " (run 0 only)" : ""}. Columns are numbered like the rows; hover a cell for both names.</p>
    <div class="legend"><span class="ramp" style="background:linear-gradient(90deg, ${div(-1)}, ${div(0)}, ${div(1)})"></span> −1 opposite · 0 unrelated · +1 same ranking</div>
    ${svg}</div>`;
  el.querySelectorAll(".mcell").forEach((r) => {
    r.addEventListener("mousemove", (e) => {
      const a = names[+r.dataset.a], b = names[+r.dataset.b], v = val(a, b);
      const nm = (x) => (x === "Designers" ? "Designers" : cfgFull(x));
      let nP;
      if (a === "Designers" || b === "Designers") nP = pc[a === "Designers" ? b : a]?.[S.crit]?.[S.runs === "run0" ? "human_tau_run0_n" : "human_tau_n"];
      else nP = (pw[`${a}||${b}`] || pw[`${b}||${a}`])?.[S.crit]?.within_n;
      tip(e, `<b>${esc(nm(a))}</b><br>vs <b>${esc(nm(b))}</b><br>τ = ${fmt(v)}${nP != null ? ` · over ${nP} of 25 prompts` : ""}`);
    });
    r.addEventListener("mouseleave", untip);
  });
}

// ================================================================ Images
function runMarks(c, a) { return D.marks[c]?.[a]?.[S.crit] || {}; }
function judgeMean(c, a) {
  const rm = runMarks(c, a);
  const vals = (S.runs === "run0" ? [rm["0"]] : Object.values(rm)).filter((v) => v != null);
  return vals.length ? vals.reduce((x, y) => x + y, 0) / vals.length : null;
}
function rankAmong(values, i) {
  if (values[i] == null) return null;
  return 1 + values.filter((v) => v != null && v > values[i]).length;
}

function strip(c, a) {
  const rm = runMarks(c, a);
  const H = 26, x = (v) => `${4 + v * 92}%`;  // percentages keep the dots round at any cell width
  let s = `<svg width="100%" height="${H}">`;
  s += `<line x1="${x(0)}" x2="${x(1)}" y1="${H / 2}" y2="${H / 2}" stroke="var(--axis)" stroke-width="1"/>`;
  for (const t of [0, 0.5, 1]) s += `<line x1="${x(t)}" x2="${x(t)}" y1="${H / 2 - 4}" y2="${H / 2 + 4}" stroke="var(--axis)" stroke-width="1"/>`;
  const runs = Object.keys(rm).map(Number).sort((p, q) => p - q);
  for (const r of runs) {
    if (rm[r] == null || r === 0) continue;
    s += `<circle cx="${x(rm[r])}" cy="${H / 2}" r="4" fill="var(--series-1)" fill-opacity="0.55" stroke="var(--surface-1)" stroke-width="1"/>`;
  }
  if (rm["0"] != null) s += `<circle cx="${x(rm["0"])}" cy="${H / 2}" r="5" fill="var(--surface-1)" stroke="var(--text-primary)" stroke-width="2"/>`;
  return s + `</svg>`;
}

function renderImages() {
  const el = $("#tab-images");
  const items = D.meta.items;
  const gids = [...new Set(items.map((i) => i.group))].sort();
  const g = D.meta.groups[S.group];
  const its = items.filter((i) => i.group === S.group).sort((p, q) => p.model.localeCompare(q.model));
  const cs = configs();
  const tp = D.meta.testpoints[S.group];
  const hum = its.map((i) => i.human[S.crit].mean_rank);

  let html = `<div class="card">
    <div class="prompt-pick"><label>Prompt <select id="grp">${gids.map((id) => `<option value="${id}" ${id === S.group ? "selected" : ""}>${id} — ${esc(D.meta.groups[id].intent.slice(0, 90))}</option>`).join("")}</select></label>
      <span class="muted">Designer agreement on ${CRIT_NAME[S.crit].toLowerCase()} for this prompt: W = ${fmt(g.agreement[S.crit])}</span></div>
    <details class="tp"><summary>Prompt and UniGen test points</summary><p>${esc(g.body)}</p>
      <ul>${tp.Testpoints.map((t, k) => `<li><b>${esc(t)}</b>: ${esc(tp["Testpoint Description"][k])}</li>`).join("")}</ul></details>
    <div class="thumbs" style="margin-top:10px"><div class="cell muted" style="text-align:right">Designers' mean rank<br>(1 best · 4 worst)</div>
    ${its.map((i, k) => `<div class="cell"><img src="/thumb/${i.asset_id}.jpg" data-full="/img/${i.files.orig}" alt="${esc(i.model)}"><br><b>${esc(i.model)}</b><br>
      ${CRIT_NAME[S.crit]}: <b>${fmt(hum[k], 1)}</b> <span class="muted">(${i.human[S.crit].ranks.map((r) => r[1]).join(", ")})</span></div>`).join("")}</div>
    <div class="legend" style="margin-top:12px">Each row: one judge setup. <svg width="14" height="14"><circle cx="7" cy="7" r="5" fill="var(--surface-1)" stroke="var(--text-primary)" stroke-width="2"/></svg> run 0 (benchmark default)
      <svg width="14" height="14"><circle cx="7" cy="7" r="4" fill="var(--series-1)" fill-opacity="0.55"/></svg> runs 1–9 · axis 0 → 1 · "#n" = the judge's rank of this image among the 4 · click a cell for the raw judgements</div>
    <div class="grid">`;
  let prev = null;
  for (const c of cs) {
    const { j } = split(c);
    if (j !== prev) { html += `<div class="judge-sep">${JUDGE_NAME[j]}</div>`; prev = j; }
    const means = its.map((i) => judgeMean(c, i.asset_id));
    html += `<div class="lab">${esc(cfgLabel(c))}</div>`;
    its.forEach((i, k) => {
      const r = rankAmong(means, k);
      html += `<div class="strip" data-cfg="${c}" data-asset="${i.asset_id}">${strip(c, i.asset_id)}<div class="muted" style="font-size:11px;text-align:center">${fmt(means[k])}${r ? ` · #${r}` : ""}</div></div>`;
    });
  }
  html += `</div></div>`;
  el.innerHTML = html;
  $("#grp").addEventListener("change", (e) => { S.group = e.target.value; render(); });
  el.querySelectorAll(".thumbs img").forEach((im) => im.addEventListener("click", () => window.open(im.dataset.full, "_blank")));
  el.querySelectorAll(".strip").forEach((s) => {
    s.addEventListener("click", () => openRaw(s.dataset.cfg, +s.dataset.asset));
    s.addEventListener("mousemove", (e) => {
      const rm = runMarks(s.dataset.cfg, s.dataset.asset);
      tip(e, `<b>${esc(cfgFull(s.dataset.cfg))}</b><br>${Object.entries(rm).sort((a, b) => a[0] - b[0]).map(([r, v]) => `run ${r}: ${fmt(v)}`).join("<br>") || "no marks"}`);
    });
    s.addEventListener("mouseleave", untip);
  });
}

async function openRaw(cfg, asset) {
  const recs = await (await fetch(`/api/raw?cfg=${encodeURIComponent(cfg)}&asset=${asset}`)).json();
  const it = D.meta.items.find((i) => i.asset_id === asset);
  const byRun = {};
  recs.forEach((r) => (byRun[r.run] ??= []).push(r));
  let h = `<h2>${esc(cfgFull(cfg))}</h2><p class="kv">Image ${asset} · ${esc(it.model)} · prompt ${it.group} · ${recs.length} records</p>`;
  for (const [run, rs] of Object.entries(byRun).sort((a, b) => a[0] - b[0])) {
    const r0 = rs[0];
    h += `<div class="rec"><b>Run ${run}</b> <span class="kv">${r0.sampled ? "sampled" : "default decoding"} · ${esc(JSON.stringify(r0.decoding))}</span>`;
    for (const r of rs) {
      if (r.criterion && r.criterion !== S.crit && r.judge !== "qjudger" && r.judge !== "unigen") continue;
      const tok = r.prompt_tokens != null ? ` · ${r.prompt_tokens} in / ${r.completion_tokens} out tokens` : r.request_input_tokens != null ? ` · request ${r.request_input_tokens} input tokens` : "";
      h += `<div style="margin-top:6px"><b>${esc(r.unit || "")}</b> <span class="kv">${r.criterion ? "(" + r.criterion + ") " : ""}latency ${fmt(r.latency_s)} s${tok}${r.parse_ok ? "" : " · <b>not parsed</b>"}</span>`;
      if (r.parsed?.probabilities) {
        h += `<div class="kv">choice <b>${esc(r.parsed.choice)}</b> · ${Object.entries(r.parsed.probabilities).map(([k, v]) => `${esc(k)}: ${fmt(v)}`).join(" · ")}</div>`;
      } else if (r.parsed?.facets) {
        h += `<div class="kv">${Object.entries(r.parsed.facets).map(([k, v]) => `${esc(k)}: ${esc(v.raw)}`).join(" · ")}</div>`;
      } else if (r.parsed?.score) {
        h += `<div class="kv">${Object.entries(r.parsed.score).map(([k, v]) => `${esc(k)}: ${v}`).join(" · ")}</div>`;
      }
      if (r.raw_text) h += `<details><summary class="kv">raw output (${r.raw_text.length} chars)</summary><pre>${esc(r.raw_text)}</pre></details>`;
      h += `</div>`;
    }
    h += `</div>`;
  }
  $("#drawer-body").innerHTML = h;
  $("#drawer").hidden = false;
}

// ================================================================ Timing
function renderTiming() {
  const el = $("#tab-timing");
  const T = D.timing.filter((t) => !S.judge || t.judge === S.judge);
  if (!T.length) { el.innerHTML = `<div class="card"><p class="lead">No timing yet.</p></div>`; return; }
  const per = (t) => t.wall_s_per_run ?? t.wall_s;
  const max = Math.max(...T.map(per));
  const sizeName = (t) => (t.judge === "qjudger" ? SIZE_NAME["1024"] : SIZE_NAME[t.size] || t.size);
  const rows = T.map((t) => `<tr><td class="l">${JUDGE_NAME[t.judge] || t.judge}</td><td class="l">${sizeName(t)}</td>
    <td class="l">${esc((t.runs || [t.run]).join(", "))}</td><td>${t.sampled ? "sampled" : "default"}</td><td>${t.requests}</td><td>${t.ok}</td>
    <td>${t.parse_ok ?? t.decisions_ok ?? "–"}</td><td>${t.concurrency}</td><td>${fmt(t.wall_s, 0)} s</td>
    <td class="l"><span class="inline-bar" style="width:${(per(t) / max) * 120}px"></span>${fmt(per(t), 0)} s</td>
    <td>${fmt(t.mean_latency_s)} s</td><td>${t.prompt_tokens?.toLocaleString() ?? "–"}</td><td>${t.completion_tokens?.toLocaleString() ?? "–"}</td>
    <td class="l muted">${esc(t.server_flags || t.model || "")}</td></tr>`);
  el.innerHTML = `<div class="card"><p class="lead">One line per run (or per block of runs sent together). Requests are batched, so latency is time in a busy queue, not single-request speed. JEV and TypeSafe lines cover all three wordings together; Q-Judger lines cover both wordings. Runs 1–9 on the pod were sent as one stream (warm prefix cache), so their per-run wall time is lower than run 0's. The JEV-27B-VL original-size block lists 13 538 of 13 788 decisions: 250 finished before a client restart and have no timing line. Notes show the server flags of the whole invocation.</p>
    <table class="t"><tr><th class="l">Judge</th><th class="l">Image size</th><th class="l">Runs</th><th>Decoding</th><th>Requests</th><th>OK</th><th>Parsed</th><th>Parallel</th><th>Wall</th><th class="l">Wall per run</th><th>Mean latency</th><th>Tokens in</th><th>Tokens out</th><th class="l">Notes</th></tr>${rows.join("")}</table></div>`;
}

bind();
load();
