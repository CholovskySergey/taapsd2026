const TARGET = 100;
const TARGET_CRITERIA = ["typography", "color_accuracy", "spatial_accuracy"];
const LABEL = {
  typography: "Typo", color_accuracy: "Color", spatial_accuracy: "Space", preference: "Pref",
  color_harmony: "Harmony", mood_and_color_tone: "Mood", visual_hierarchy: "Hierarchy",
};
const FULL = {
  typography: "Typography", color_accuracy: "Color accuracy", spatial_accuracy: "Spatial accuracy",
  preference: "Overall preference", color_harmony: "Color harmony", mood_and_color_tone: "Mood & tone",
  visual_hierarchy: "Visual hierarchy",
};

const state = { track: "descriptions", types: new Set(), search: "", view: "all", sort: "order" };
let DATA, selected = new Set(), saveTimer = null, lbList = [], lbIndex = 0;

const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const mean = (xs) => { const v = xs.filter((x) => x != null); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : -1; };

async function init() {
  DATA = await (await fetch("/data.json")).json();
  const saved = await (await fetch("/api/selection")).json();
  selected = new Set((saved.asset_ids || []).map(String));
  $("#save-status").textContent = saved.saved ? `saved ${saved.saved.slice(11)}` : "nothing saved yet";
  bindControls();
  renderTypeChips();
  render();
}

function bindControls() {
  document.querySelectorAll("#track button").forEach((b) => b.addEventListener("click", () => {
    state.track = b.dataset.track;
    state.types.clear();
    document.querySelectorAll("#track button").forEach((x) => x.classList.toggle("on", x === b));
    renderTypeChips();
    render();
  }));
  $("#search").addEventListener("input", (e) => { state.search = e.target.value.toLowerCase(); render(); });
  $("#view").addEventListener("change", (e) => { state.view = e.target.value; render(); });
  $("#sort").addEventListener("change", (e) => { state.sort = e.target.value; render(); });
  $("#clear").addEventListener("click", () => {
    if (selected.size && confirm(`Clear all ${selected.size} selected images?`)) { selected.clear(); changed(); }
  });
  $("#lb-close").addEventListener("click", closeLightbox);
  $("#lightbox").addEventListener("click", (e) => { if (e.target.closest(".lb-image")) closeLightbox(); });
  document.addEventListener("keydown", (e) => {
    if ($("#lightbox").hidden) return;
    if (e.key === "Escape") closeLightbox();
    if (e.key === "ArrowRight") showLightbox(lbIndex + 1);
    if (e.key === "ArrowLeft") showLightbox(lbIndex - 1);
    if (e.key === " ") { e.preventDefault(); toggle(lbList[lbIndex]); showLightbox(lbIndex); }
  });
}

function renderTypeChips() {
  const counts = {};
  DATA.groups.filter((g) => g.track === state.track).forEach((g) => g.tags.forEach((t) => (counts[t] = (counts[t] || 0) + 1)));
  const box = $("#types");
  box.innerHTML = "";
  Object.entries(counts).sort((a, b) => b[1] - a[1]).forEach(([t, n]) => {
    const c = document.createElement("button");
    c.className = "chip" + (state.types.has(t) ? " on" : "");
    c.textContent = `${t} · ${n}`;
    c.title = "Prompts whose user intent mentions this design type (a prompt can have several)";
    c.addEventListener("click", () => {
      state.types.has(t) ? state.types.delete(t) : state.types.add(t);
      c.classList.toggle("on");
      render();
    });
    box.appendChild(c);
  });
  $("#notice").hidden = state.track !== "aesthetics";
}

function visibleGroups() {
  let gs = DATA.groups.filter((g) => g.track === state.track);
  if (state.types.size) gs = gs.filter((g) => g.tags.some((t) => state.types.has(t)));
  if (state.search) gs = gs.filter((g) => (g.intent + " " + g.body + " " + g.id).toLowerCase().includes(state.search));
  if (state.view !== "all") {
    gs = gs.filter((g) => g.images.some((a) => selected.has(String(a)) === (state.view === "selected")));
  }
  if (state.sort !== "order") {
    const key = (g) => mean(Object.entries(g.agreement)
      .filter(([d]) => state.sort === "agree-all" || TARGET_CRITERIA.includes(d)).map(([, w]) => w));
    gs = [...gs].sort((a, b) => key(b) - key(a));
  }
  return gs;
}

function rankClass(r) { return "r" + Math.min(4, Math.max(1, Math.round(r))); }

function render() {
  const main = $("#groups");
  main.innerHTML = "";
  const crit = DATA.criteria[state.track];
  const gs = visibleGroups();
  $("#empty").hidden = gs.length > 0;

  for (const g of gs) {
    const nSel = g.images.filter((a) => selected.has(String(a))).length;
    const st = nSel === 0 ? "" : nSel === g.images.length ? "complete" : "partial";
    const el = document.createElement("section");
    el.className = "group " + st;
    const agree = crit.filter((d) => d in g.agreement).map((d) =>
      `<span class="agree ${TARGET_CRITERIA.includes(d) ? "target" : ""}" title="${FULL[d]}: Kendall's W of 5 designers">${LABEL[d]} W ${g.agreement[d] == null ? "–" : g.agreement[d].toFixed(2)}</span>`).join("");
    el.innerHTML = `
      <div class="g-head">
        <span class="g-id">${g.id}</span>
        <span class="g-intent">${esc(g.intent)}</span>
        <div class="g-actions">
          ${st ? `<span class="g-state ${st}">${nSel}/${g.images.length} selected${st === "partial" ? " — partial prompt" : ""}</span>` : ""}
          <button class="btn ${nSel === g.images.length ? "" : "primary"}" data-act="group">${nSel === g.images.length ? "Deselect all" : `Select all ${g.images.length}`}</button>
        </div>
      </div>
      <div class="g-meta">${g.tags.map((t) => `<span class="tag">${esc(t)}</span>`).join("")} ${agree}
        ${g.merged_block ? `<span class="agree" title="TASTE stores this ranking merged with another 4-image set (prompt ids ${g.duplicate_prompt_ids.concat(Object.values(g.prompt_ids)).join(", ")}); split back by image set">irregular source rows</span>` : ""}</div>
      <details><summary>Full prompt (${esc(g.body_label || "text")})</summary><p>${esc(g.body)}</p></details>
      <div class="tiles"></div>`;
    el.querySelector('[data-act="group"]').addEventListener("click", () => {
      const all = g.images.every((a) => selected.has(String(a)));
      g.images.forEach((a) => (all ? selected.delete(String(a)) : selected.add(String(a))));
      changed();
    });

    const tiles = el.querySelector(".tiles");
    for (const a of g.images) {
      if (state.view === "selected" && !selected.has(String(a))) continue;
      if (state.view === "unselected" && selected.has(String(a))) continue;
      tiles.appendChild(tile(a, crit, g));
    }
    main.appendChild(el);
  }
  renderSummary();
}

function tile(a, crit, g) {
  const im = DATA.images[a];
  const on = selected.has(String(a));
  const t = document.createElement("div");
  t.className = "tile" + (on ? " sel" : "");
  const ranks = crit.filter((d) => d in im.mean_rank).map((d) =>
    `<span class="rk ${rankClass(im.mean_rank[d])} ${TARGET_CRITERIA.includes(d) ? "target" : ""}" title="${FULL[d]}: mean designer rank">${LABEL[d]} ${im.mean_rank[d].toFixed(1)}</span>`).join("");
  const h = im.halluc || {};
  const hl = Object.keys(h).length
    ? `Hallucination: ${h["No Hallucination"] || 0} none · ${h["Minor"] || 0} minor · <span class="${h["Major"] ? "major" : ""}">${h["Major"] || 0} major</span>`
    : "Hallucination: not rated";
  t.innerHTML = `
    <img src="/${im.thumb}" loading="lazy" alt="${esc(im.model)} image ${a}">
    <span class="check">${on ? "✓" : ""}</span>
    <button class="btn zoom" title="Open full size">⤢</button>
    <div class="cap"><b>${esc(im.model)}</b><span class="muted">${im.w}×${im.h}</span></div>
    <div class="ranks">${ranks}</div>
    <div class="hl">${hl}</div>`;
  t.addEventListener("click", (e) => {
    if (e.target.closest(".zoom")) {
      lbList = g.images.map(String);
      return showLightbox(lbList.indexOf(String(a)));
    }
    toggle(String(a));
  });
  return t;
}

function toggle(a) {
  selected.has(a) ? selected.delete(a) : selected.add(a);
  changed();
}

function changed() {
  render();
  $("#save-status").textContent = "saving…";
  clearTimeout(saveTimer);
  saveTimer = setTimeout(save, 400);
}

async function save() {
  try {
    const r = await fetch("/api/selection", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ asset_ids: [...selected].map(Number) }),
    });
    const j = await r.json();
    $("#save-status").textContent = `saved ${j.saved.slice(11)} → selection/selection.json + .csv`;
  } catch (e) {
    $("#save-status").textContent = "save failed — is server.py running?";
  }
}

function renderSummary() {
  const n = selected.size;
  const c = $("#counter");
  c.textContent = `${n} / ${TARGET}`;
  c.className = "counter" + (n === TARGET ? " done" : n > TARGET ? " over" : "");
  const byModel = {}, byTrack = {}, byTag = {};
  let complete = 0, partial = 0;
  for (const g of DATA.groups) {
    const k = g.images.filter((a) => selected.has(String(a))).length;
    if (k === g.images.length) complete++; else if (k) partial++;
    if (k) g.tags.forEach((t) => (byTag[t] = (byTag[t] || 0) + k));
  }
  for (const a of selected) {
    const im = DATA.images[a];
    if (!im) continue;
    byModel[im.model] = (byModel[im.model] || 0) + 1;
    const tr = DATA.groups.find((g) => g.id === im.group).track;
    byTrack[tr] = (byTrack[tr] || 0) + 1;
  }
  const fmt = (o) => Object.entries(o).map(([k, v]) => `${esc(k)} ${v}`).join(" · ") || "–";
  $("#summary").innerHTML =
    `Prompts: ${complete} complete, ${partial ? `<b style="color:var(--warn)">${partial} partial</b>` : "0 partial"} · ` +
    `Generators: ${fmt(byModel)} · Tracks: ${fmt(byTrack)} · Types (images): ${fmt(byTag)}`;
}

function showLightbox(i) {
  if (!lbList.length) return;
  lbIndex = (i + lbList.length) % lbList.length;
  const a = lbList[lbIndex], im = DATA.images[a];
  const g = DATA.groups.find((x) => x.id === im.group);
  const crit = DATA.criteria[g.track].filter((d) => d in im.ranks);
  const evs = [...new Set(crit.flatMap((d) => im.ranks[d].map(([e]) => e)))].sort();
  const cell = (d, e) => (im.ranks[d].find(([x]) => x === e) || [, "–"])[1];
  $("#lb-img").src = "/" + im.path;
  $("#lb-info").innerHTML = `
    <h3 style="margin:0 28px 4px 0">${esc(im.model)}</h3>
    <div class="muted">${g.id} · image ${lbIndex + 1}/${lbList.length} · ${im.w}×${im.h} ${im.format} · ${(im.bytes / 1e6).toFixed(1)} MB</div>
    <p><button class="btn ${selected.has(a) ? "" : "primary"}" id="lb-toggle">${selected.has(a) ? "Deselect" : "Select"}</button>
       <span class="muted"> Space toggles · ← → steps · Esc closes</span></p>
    <p style="font-weight:600">${esc(g.intent)}</p>
    <table><tr><th>Designer rank</th>${evs.map((e) => `<th>${e.replace("eval_", "#")}</th>`).join("")}<th>mean</th></tr>
      ${crit.map((d) => `<tr><td>${FULL[d]}</td>${evs.map((e) => `<td>${cell(d, e)}</td>`).join("")}<td><b>${im.mean_rank[d].toFixed(1)}</b></td></tr>`).join("")}
    </table>
    <details open><summary>${esc(g.body_label || "Prompt")}</summary><p>${esc(g.body)}</p></details>`;
  $("#lb-toggle").addEventListener("click", () => { toggle(a); showLightbox(lbIndex); });
  $("#lightbox").hidden = false;
}

function closeLightbox() { $("#lightbox").hidden = true; $("#lb-img").src = ""; }

init();
