/* DraftDesk UI - plain JS, no external dependencies. */
"use strict";

const FAMILIES = {
  drake_any: "First dragon",
  rift_herald: "First Rift Herald",
  baron: "First Baron",
  void_grubs: "First Void Grubs",
  elder: "First Elder",
};

function el(id) { return document.getElementById(id); }

function fmtPct(x) { return x === null || x === undefined ? "-" : (100 * x).toFixed(1) + "%"; }

function table(headers, rows, numCols) {
  const num = new Set(numCols || []);
  let html = "<table><thead><tr>";
  headers.forEach((h) => {
    html += `<th class="${num.has(h) ? "num" : ""}">${h}</th>`;
  });
  html += "</tr></thead><tbody>";
  rows.forEach((r) => {
    html += "<tr>";
    r.forEach((c, i) => {
      const h = headers[i];
      html += `<td class="${num.has(h) ? "num" : ""}">${c}</td>`;
    });
    html += "</tr>";
  });
  html += "</tbody></table>";
  return html;
}

async function jget(url) {
  const res = await fetch(url);
  const data = await res.json();
  if (!res.ok || (data && data.error)) {
    throw new Error(data && data.error ? data.error : `HTTP ${res.status}`);
  }
  return data;
}

/* ---- tabs ---- */
function initTabs() {
  const tabs = [
    ["tab-advisor", "panel-advisor"],
    ["tab-slots", "panel-slots"],
    ["tab-scout", "panel-scout"],
  ];
  tabs.forEach(([tb, pn]) => {
    el(tb).addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
      el(tb).classList.add("active");
      el(pn).classList.add("active");
    });
  });
}

/* ---- advisor ---- */
function parseList(v) {
  return v.split(",").map((s) => s.trim()).filter(Boolean);
}

async function runAdvisor() {
  const patch = el("adv-patch").value;
  const side = el("adv-side").value;
  const minGames = el("adv-min").value || "20";
  const top = el("adv-top").value || "10";
  const q = new URLSearchParams({
    patch, side, min_games: minGames, top,
    own: parseList(el("adv-own").value).map(encodeURIComponent).join(","),
    enemy: parseList(el("adv-enemy").value).map(encodeURIComponent).join(","),
    banned: parseList(el("adv-banned").value).map(encodeURIComponent).join(","),
  });
  el("adv-results").innerHTML = "<p class='note'>Computing...</p>";
  try {
    const data = await jget(`/api/advisor?${q}`);
    const rows = data.rows.map((r) => [
      r.champion, r.games, fmtPct(r.winrate), fmtPct(r.wilson_lb), r.bucket,
    ]);
    el("adv-results").innerHTML =
      `<p class="note">${rows.length} recommendations; ${data.excluded_low_sample} champions ` +
      `excluded below the ${data.min_games}-game floor.</p>` +
      table(["Champion", "Games", "Winrate", "Wilson LB", "Sample"], rows,
            ["Games", "Winrate", "Wilson LB"]);
    el("adv-note").textContent =
      "Fearless drafts: list earlier-series picks/bans of THIS series under Banned.";
  } catch (e) {
    el("adv-results").innerHTML = `<p class="note">Error: ${e.message}</p>`;
  }
}

function initAdvisor(meta) {
  const sel = el("adv-patch");
  meta.patch_majors.slice().reverse().forEach((p) => {
    const o = document.createElement("option");
    o.value = p;
    o.textContent = p;
    sel.appendChild(o);
  });
  const dl = el("champ-list");
  meta.champions.forEach((c) => {
    const o = document.createElement("option");
    o.value = c;
    dl.appendChild(o);
  });
  el("adv-go").addEventListener("click", runAdvisor);
}

/* ---- pick order ---- */
async function loadSlots() {
  const picks = await jget("/api/table/pickslots");
  const rows = Object.entries(picks).map(([slot, r]) => [
    slot, r.overall.games, fmtPct(r.overall.winrate),
    r.blue.games, fmtPct(r.blue.winrate),
    r.red.games, fmtPct(r.red.winrate),
  ]);
  el("slots-results").innerHTML =
    table(["Slot", "Games", "Winrate", "Blue games", "Blue wr", "Red games", "Red wr"], rows,
          ["Games", "Winrate", "Blue games", "Blue wr", "Red games", "Red wr"]);
  const fl = await jget("/api/table/fearless");
  el("fearless-card").innerHTML =
    `<div class="card"><h3>Fearless in the corpus</h3>` +
    `<p><span class="big">${fmtPct(fl.games_with_repeats / fl.games)}</span> of ${fl.games} games ` +
    `repeat champions within their series</p>` +
    `<p>${fl.series_with_repeats} of ${fl.series} series are Fearless-style</p></div>`;
}

/* ---- scouting ---- */
async function loadObjectives() {
  const obj = await jget("/api/table/objectives");
  const cards = Object.entries(obj).map(([fam, r]) => {
    const t = r.taker;
    const blue = r.by_taker_side.blue || { games: 0, winrate: null };
    const red = r.by_taker_side.red || { games: 0, winrate: null };
    return `<div class="card"><h3>${FAMILIES[fam] || fam}</h3>` +
      `<p class="big">${fmtPct(t.winrate)}</p>` +
      `<p>taker winrate over ${t.games} decided firsts</p>` +
      `<p>blue ${fmtPct(blue.winrate)} · red ${fmtPct(red.winrate)}</p></div>`;
  });
  el("obj-results").innerHTML = `<div class="cards">${cards.join("")}</div>`;
}

async function runScout() {
  const id = el("scout-team").value;
  const patch = el("scout-patch").value;
  const q = new URLSearchParams({ id });
  if (patch) { q.set("patch", patch); }
  el("scout-results").innerHTML = "<p class='note'>Computing...</p>";
  try {
    const rep = await jget(`/api/team?${q}`);
    const objs = rep.objectives || {};
    const firstRows = Object.keys(FAMILIES).map((fam) => {
      const f = (objs.first && objs.first[fam]) || {};
      return [FAMILIES[fam], f.taken || 0, f.opponent_first || 0, f.neither || 0];
    });
    const sideRows = Object.entries(rep.by_side || {}).map(([s, b]) => [
      s, b.games, b.wins, fmtPct(b.winrate),
    ]);
    const pool = (rep.champion_pool_top || []).map((c) => [
      c.champion, c.games, fmtPct(c.winrate),
    ]);
    el("scout-results").innerHTML =
      `<h3>Side record</h3>` +
      table(["Side", "Games", "Wins", "Winrate"], sideRows, ["Games", "Wins", "Winrate"]) +
      `<h3>First objectives (team = took it first)</h3>` +
      table(["Objective", "Took first", "Opponent first", "Neither"], firstRows,
            ["Took first", "Opponent first", "Neither"]) +
      `<h3>Champion pool (top by games)</h3>` +
      table(["Champion", "Games", "Winrate"], pool, ["Games", "Winrate"]);
  } catch (e) {
    el("scout-results").innerHTML = `<p class="note">Error: ${e.message}</p>`;
  }
}

function initScout(meta) {
  const sel = el("scout-team");
  meta.teams.forEach((t) => {
    const o = document.createElement("option");
    o.value = t.id;
    o.textContent = t.name;
    sel.appendChild(o);
  });
  const psel = el("scout-patch");
  meta.patch_majors.slice().reverse().forEach((p) => {
    const o = document.createElement("option");
    o.value = p;
    o.textContent = p;
    psel.appendChild(o);
  });
  el("scout-go").addEventListener("click", runScout);
}

/* ---- boot ---- */
(async function boot() {
  initTabs();
  try {
    const meta = await jget("/api/meta");
    initAdvisor(meta);
    initScout(meta);
    await loadSlots();
    await loadObjectives();
  } catch (e) {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = `Failed to load: ${e.message}. Is serve.py running with derived/ built?`;
    document.querySelector("main").prepend(note);
  }
})();
