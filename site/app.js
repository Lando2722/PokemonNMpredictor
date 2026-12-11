/* PokeNM Exchange: static front end. Data comes from `pokenm site` (site/data/*.json). */
"use strict";

const S = { cards: [], bySku: new Map(), byId: new Map(), pokemon: [], pokeByName: new Map(), meta: {}, hist: {},
  home: { bucket: "all", popular: false, profile: "hold" } };
const BUCKETS = { "5-20": "$5–20", "20-50": "$20–50", "50-100": "$50–100" };
const COMP = [["V", "Value"], ["P", "Popularity"], ["S", "Scarcity"], ["M", "Momentum"], ["C", "Catalyst"], ["L", "Liquidity"]];
const ALIASES = { moonbreon: "umbreon vmax 215", "moon breon": "umbreon vmax 215", zard: "charizard", eeveelutions: "family:eeveelution" };
const EEVEE = ["Eevee", "Umbreon", "Espeon", "Sylveon", "Vaporeon", "Jolteon", "Flareon", "Leafeon", "Glaceon"];
const $ = (sel, el = document) => el.querySelector(sel);

/* ---------------- utils ---------------- */
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const money = (v) => (v == null ? "–" : "$" + (v >= 1000 ? v.toLocaleString(undefined, { maximumFractionDigits: 0 }) : v.toFixed(2)));
const pct = (v) => (v == null ? "–" : (v > 0 ? "▲ " : v < 0 ? "▼ " : "") + Math.abs(v * 100).toFixed(1) + "%");
const cls = (v) => (v == null || Math.abs(v) < 0.005 ? "flat" : v > 0 ? "up" : "down");
const sprite = (dex) => `https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/${dex}.png`;
const artwork = (dex) => `https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/official-artwork/${dex}.png`;
const thumb = (c) => (c.img ? c.img.replace(/\/high\.webp$/, "/low.webp") : "");
const cardHref = (c) => "#/card/" + encodeURIComponent(c.s);
const pokeHref = (name) => "#/pokemon/" + encodeURIComponent(name);
const printingLabel = (p) => ({ holofoil: "Holofoil", normal: "Normal", "reverse-holofoil": "Reverse Holo",
  "1st-edition-holofoil": "1st Ed. Holo", "1st-edition": "1st Edition", "unlimited-holofoil": "Unlimited Holo" }[p] ||
  p.replace(/-/g, " ").replace(/\b\w/g, (m) => m.toUpperCase()));
const median = (a) => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const today = () => new Date().toISOString().slice(0, 10);

/* ---------------- personal data (localStorage only) ---------------- */
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem("pnm." + k)) ?? d; } catch { return d; } },
  set(k, v) { localStorage.setItem("pnm." + k, JSON.stringify(v)); },
};
const watch = () => store.get("watch", {});
const isWatched = (sku) => !!watch()[sku];
function toggleWatch(sku) {
  const w = watch();
  if (w[sku]) delete w[sku]; else w[sku] = { added: today(), target: null };
  store.set("watch", w);
}
const collection = () => store.get("collection", []);

/* ---------------- buy links ---------------- */
function query(c, withTotal = true) {
  return `${c.n} ${c.no}${withTotal && c.tot ? "/" + c.tot : ""}`;
}
const links = (c) => ({
  tcgplayer: c.tp ? `https://www.tcgplayer.com/product/${c.tp}?Language=English&Condition=Near+Mint`
    : `https://www.tcgplayer.com/search/pokemon/product?q=${encodeURIComponent(query(c, false))}`,
  ebayBin: "https://www.ebay.com/sch/i.html?_sacat=183454&LH_BIN=1&_nkw=" +
    encodeURIComponent(query(c) + " -psa -bgs -cgc -sgc -graded -lot -japanese"),
  ebaySold: "https://www.ebay.com/sch/i.html?_sacat=183454&LH_Sold=1&LH_Complete=1&_nkw=" +
    encodeURIComponent(query(c) + " -psa -bgs -cgc -sgc -graded -lot -japanese"),
  priceCharting: "https://www.pricecharting.com/search-products?type=prices&q=" + encodeURIComponent("pokemon " + query(c, false)),
});

/* ---------------- data ---------------- */
async function load() {
  const [cards, pokemon, meta] = await Promise.all(
    ["cards", "pokemon", "meta"].map((f) => fetch(`data/${f}.json`).then((r) => { if (!r.ok) throw new Error(f); return r.json(); })));
  S.cards = cards; S.pokemon = pokemon; S.meta = meta;
  for (const c of cards) {
    c._h = `${c.n} ${c.set} ${c.no} ${String(c.no).replace(/^0+/, "")} ${c.pk || ""} ${c.r || ""} ${c.f ? "family:" + c.f : ""}`.toLowerCase();
    S.bySku.set(c.s, c);
    if (!S.byId.has(c.id)) S.byId.set(c.id, []);
    S.byId.get(c.id).push(c);
  }
  for (const p of pokemon) S.pokeByName.set(p.name, p);
}
async function history(c) {
  if (!(c.sid in S.hist)) {
    try { S.hist[c.sid] = await (await fetch(`data/hist/${encodeURIComponent(c.sid)}.json`)).json(); }
    catch { S.hist[c.sid] = {}; }
  }
  return S.hist[c.sid][c.s] || [];
}

/* ---------------- frame ---------------- */
function framePokemon() {
  const ranked = S.pokemon.filter((p) => p.dex && (p.t === "S" || p.t === "A")).sort((a, b) => b.pop - a.pop);
  return ranked.length ? ranked : [{ name: "Pikachu", dex: 25 }];
}
function buildFrame() {
  const list = framePokemon();
  const fill = (el, n, offset) => {
    el.innerHTML = Array.from({ length: n }, (_, i) => {
      const p = list[(i + offset) % list.length];
      return `<a href="${pokeHref(p.name)}" title="${esc(p.name)}"><img src="${sprite(p.dex)}" alt="" loading="lazy"></a>`;
    }).join("");
  };
  const across = Math.max(4, Math.floor(window.innerWidth / 64));
  const down = Math.max(3, Math.floor((window.innerHeight - 120) / 70));
  fill($("#frameTop"), across, 0);
  fill($("#frameBottom"), across, Math.floor(list.length / 2));
  fill($("#frameLeft"), down, across);
  fill($("#frameRight"), down, across + down);
}

/* ---------------- shared renderers ---------------- */
function tile(c) {
  const star = isWatched(c.s) ? `<span class="badge" style="position:absolute;top:14px;right:14px;background:var(--yellow);color:#1d1f2b">★</span>` : "";
  return `<a class="tile" href="${cardHref(c)}">${star}
    <img class="card" src="${esc(thumb(c))}" alt="${esc(c.n)}" loading="lazy">
    <div class="t">${esc(c.n)}</div>
    <div class="meta">${esc(c.set)} · #${esc(c.no)} · ${esc(printingLabel(c.pr))}</div>
    <div class="line"><span>${money(c.m)}</span><span class="${cls(c.w)}">${pct(c.w)}</span></div>
    ${c.bh != null ? `<div class="meta">Boom <span class="boom">${c.bh.toFixed(0)}</span> hold · ${c.bf.toFixed(0)} flip</div>` : ""}
  </a>`;
}
function boardRow(c) {
  return `<a class="row" href="${cardHref(c)}">
    <img src="${esc(thumb(c))}" alt="" loading="lazy">
    <div style="min-width:0"><div class="name">${esc(c.n)} <span class="sub">#${esc(c.no)}</span></div>
      <div class="sub">${esc(c.set)} · ${esc(printingLabel(c.pr))}${c.t === "S" || c.t === "A" ? ` · <span class="badge ${c.t}">${c.t}</span>` : ""}</div></div>
    <div class="px">${money(c.m)}</div>
    <div class="chg ${cls(c.w)}">${pct(c.w)}</div></a>`;
}
function basisNote() {
  return S.meta.weekly_basis === "tcg7d"
    ? "Weekly change = TCGPlayer market price vs ~7 days ago."
    : `Weekly change is estimated from Cardmarket 7-day vs 30-day <b>sold</b> averages until 7 days of TCGPlayer snapshots exist (${S.meta.history_days} day(s) collected so far).`;
}
function setActiveNav() {
  const h = location.hash || "#/";
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("on", a.getAttribute("href") === h));
}

/* ---------------- home: the exchange ---------------- */
function movers({ bucket = "all", popular = false } = {}) {
  let pool = S.cards.filter((c) => c.w != null && c.m >= 5);
  if (bucket !== "all") pool = pool.filter((c) => c.bk === bucket);
  if (popular) pool = pool.filter((c) => c.t === "S" || c.t === "A");
  const up = [...pool].sort((a, b) => b.w - a.w).filter((c) => c.w > 0).slice(0, 12);
  const down = [...pool].sort((a, b) => a.w - b.w).filter((c) => c.w < 0).slice(0, 12);
  return { up, down, pool };
}
function renderTicker() {
  const { up, down } = movers({ popular: true });
  const items = [];
  for (let i = 0; i < Math.max(up.length, down.length); i++) { if (up[i]) items.push(up[i]); if (down[i]) items.push(down[i]); }
  const html = items.map((c) => `<a href="${cardHref(c)}"><b>${esc(c.n)}</b> ${esc(c.set)} ${money(c.m)} <span class="${cls(c.w)}">${pct(c.w)}</span></a>`).join("");
  $("#tickerTrack").innerHTML = html + html; // duplicated for a seamless loop
}
function renderBoard() {
  const h = S.home;
  const { up, down } = movers(h);
  const tabs = [["all", "All"], ...Object.entries(BUCKETS)].map(([k, v]) =>
    `<button class="tab ${h.bucket === k ? "on" : ""}" data-bucket="${k}">${v}</button>`).join("");
  $("#board").innerHTML = `
    <div class="tabs">${tabs}<label class="toggle"><input type="checkbox" id="popOnly" ${h.popular ? "checked" : ""}> Popular Pokémon only (S/A tier)</label></div>
    <div class="grid2">
      <div class="board"><h2><span class="up">▲</span> Top gainers this week</h2>${up.map(boardRow).join("") || '<div class="empty">No gainers</div>'}</div>
      <div class="board"><h2><span class="down">▼</span> Top losers this week</h2>${down.map(boardRow).join("") || '<div class="empty">No losers</div>'}</div>
    </div>`;
  $("#board").querySelectorAll("[data-bucket]").forEach((b) => b.onclick = () => { h.bucket = b.dataset.bucket; renderBoard(); });
  $("#popOnly").onchange = (e) => { h.popular = e.target.checked; renderBoard(); };
}
function renderPicks() {
  const prof = S.home.profile;
  const key = prof === "hold" ? "bh" : "bf";
  const cols = Object.entries(BUCKETS).map(([b, label]) => {
    const top = S.cards.filter((c) => c.bk === b && c[key] != null && !c.fl.some((f) => f.startsWith("FALLING KNIFE")))
      .sort((x, y) => y[key] - x[key]).slice(0, 5);
    return `<div class="panel"><h3>${label}</h3>${top.map((c) => `
      <a class="pick" href="${cardHref(c)}"><img src="${esc(thumb(c))}" alt="" loading="lazy">
        <div style="min-width:0"><div><b>${esc(c.n)}</b> <span class="muted">#${esc(c.no)}</span></div>
        <div class="note">${esc(c.set)} · ${money(c.m)}${c.fv ? ` · fair ~${money(c.fv)}` : ""}</div></div>
        <div class="boom num">${c[key].toFixed(0)}</div></a>`).join("")}</div>`;
  }).join("");
  $("#picks").innerHTML = `
    <div class="tabs"><button class="tab ${prof === "hold" ? "on" : ""}" data-p="hold">Hold (1–3 yr)</button>
      <button class="tab ${prof === "flip" ? "on" : ""}" data-p="flip">Flip (≤3 mo)</button>
      <span class="note">Boom = value + popularity + scarcity + momentum + catalysts, scaled by liquidity. Falling knives hidden.</span></div>
    <div class="grid3">${cols}</div>`;
  $("#picks").querySelectorAll("[data-p]").forEach((b) => b.onclick = () => { S.home.profile = b.dataset.p; renderPicks(); });
}
function popularPokemon() {
  const order = ["Pikachu", ...EEVEE, "Charizard"];
  const first = order.map((n) => S.pokeByName.get(n)).filter(Boolean);
  const rest = S.pokemon.filter((p) => p.dex && (p.t === "S" || p.t === "A") && !order.includes(p.name)).sort((a, b) => b.pop - a.pop);
  return [...first, ...rest].slice(0, 30);
}
function pokeTile(p) {
  const img = p.dex ? artwork(p.dex) : "";
  return `<a class="poke-tile" href="${pokeHref(p.name)}"><img src="${img}" alt="" loading="lazy">
    <div class="n">${esc(p.name)}</div><div class="note">${p.n} cards · top ${money(p.top)}</div></a>`;
}
function catalystWatch() {
  const seen = new Map();
  for (const c of S.cards) {
    if (!c.pk || !c.ca.length || seen.has(c.pk)) continue;
    const p = S.pokeByName.get(c.pk);
    if (p && p.t !== "T") seen.set(c.pk, { p, ca: c.ca[0] });
  }
  const val = (t) => parseFloat(t.match(/\(([+-]\d+)\)$/)?.[1] || 0);
  const perCat = new Map();
  return [...seen.values()].sort((a, b) => val(b.ca) - val(a.ca) || b.p.pop - a.p.pop).filter(({ ca }) => {
    const k = ca.replace(/\s*\([+-]\d+\)$/, "");
    perCat.set(k, (perCat.get(k) || 0) + 1);
    return perCat.get(k) <= 2;
  }).slice(0, 8);
}
const shortCat = (t) => { const s = t.replace(/\s*\(([+-]\d+)\)$/, " · $1"); return s.length > 70 ? s.slice(0, 67) + "…" : s; };
function watchAlerts() {
  const w = watch();
  return Object.entries(w).map(([sku, v]) => ({ c: S.bySku.get(sku), v }))
    .filter(({ c, v }) => c && v.target && c.lo != null && c.lo <= v.target);
}
function renderHome() {
  const { pool } = movers();
  const popular = pool.filter((c) => c.t === "S" || c.t === "A");
  const idx = median(popular.map((c) => c.w));
  const adv = pool.filter((c) => c.w > 0.005).length, dec = pool.filter((c) => c.w < -0.005).length;
  const alerts = watchAlerts();
  $("#app").innerHTML = `
    <h1>Market overview</h1>
    <p class="note">Raw Near Mint prices as of <b>${esc(S.meta.asof)}</b>. ${basisNote()}</p>
    <div class="chips section">
      <div class="chip"><div class="k">Popular Index (S/A tier)</div><div class="v ${cls(idx)}">${pct(idx)}</div><div class="s">median weekly change, ${popular.length} cards ≥ $5</div></div>
      <div class="chip"><div class="k">Advancers / Decliners</div><div class="v"><span class="up">${adv}</span> / <span class="down">${dec}</span></div><div class="s">cards ≥ $5 with a weekly read</div></div>
      <div class="chip"><div class="k">Cards tracked</div><div class="v">${S.cards.length.toLocaleString()}</div><div class="s">English printings ≥ $0.50</div></div>
      <div class="chip"><div class="k">Watchlist at target</div><div class="v">${alerts.length}</div><div class="s"><a href="#/watchlist">open watchlist →</a></div></div>
    </div>
    ${alerts.length ? `<div class="section panel"><h2>★ Watchlist cards at or under your target</h2><div class="tiles">${alerts.map(({ c }) => tile(c)).join("")}</div></div>` : ""}
    <div class="section" id="board"></div>
    <div class="section"><h2>Undervalued picks</h2><div id="picks"></div></div>
    <div class="section"><h2>Catalyst watch</h2>
      <div class="poke-tiles">${catalystWatch().map(({ p, ca }) => `
        <a class="poke-tile" href="${pokeHref(p.name)}"><img src="${p.dex ? artwork(p.dex) : ""}" alt="" loading="lazy">
          <div class="n">${esc(p.name)}</div><div class="note">${esc(shortCat(ca))}</div></a>`).join("")}</div></div>
    <div class="section"><h2>Popular Pokémon</h2><div class="poke-tiles">${popularPokemon().map(pokeTile).join("")}</div></div>`;
  renderBoard();
  renderPicks();
}

/* ---------------- search ---------------- */
function searchCards(q, limit = 200) {
  q = q.trim().toLowerCase();
  if (!q) return [];
  q = ALIASES[q] || q;
  const toks = q.split(/\s+/);
  const hits = S.cards.filter((c) => toks.every((t) => c._h.includes(t)));
  const score = (c) => (c.n.toLowerCase().startsWith(toks[0]) ? 3 : 0) + ((c.pk || "").toLowerCase() === toks[0] ? 2 : 0);
  return hits.sort((a, b) => score(b) - score(a) || (b.m || 0) - (a.m || 0)).slice(0, limit);
}
function searchPokemon(q) {
  q = q.trim().toLowerCase();
  if (!q) return [];
  if (q === "eeveelutions" || q === "eeveelution") return EEVEE.map((n) => S.pokeByName.get(n)).filter(Boolean);
  return S.pokemon.filter((p) => p.name.toLowerCase().includes(q))
    .sort((a, b) => (b.name.toLowerCase().startsWith(q) - a.name.toLowerCase().startsWith(q)) || b.pop - a.pop).slice(0, 12);
}
function renderSearch(q) {
  const pk = searchPokemon(q), cards = searchCards(q);
  $("#searchInput").value = q;
  $("#app").innerHTML = `<h1>Results for “${esc(q)}”</h1>
    ${pk.length ? `<div class="section"><h2>Pokémon</h2><div class="poke-tiles">${pk.map(pokeTile).join("")}</div></div>` : ""}
    <div class="section"><h2>Cards (${cards.length}${cards.length === 200 ? "+" : ""})</h2>
      ${cards.length ? `<div class="tiles">${cards.map(tile).join("")}</div>` : '<div class="empty">No cards match. Try a Pokémon name, set or card number.</div>'}</div>`;
}
let sugIdx = -1;
function renderSuggest() {
  const q = $("#searchInput").value;
  const box = $("#suggest");
  if (q.trim().length < 2) { box.hidden = true; return; }
  const pk = searchPokemon(q).slice(0, 5), cards = searchCards(q, 8);
  if (!pk.length && !cards.length) { box.hidden = true; return; }
  box.innerHTML = (pk.length ? `<div class="sec">Pokémon</div>` + pk.map((p) =>
      `<a href="${pokeHref(p.name)}"><img src="${p.dex ? sprite(p.dex) : ""}" alt="" style="image-rendering:pixelated">
       <span><b>${esc(p.name)}</b> <span class="note">${p.n} cards</span></span></a>`).join("") : "") +
    (cards.length ? `<div class="sec">Cards</div>` + cards.map((c) =>
      `<a href="${cardHref(c)}"><img src="${esc(thumb(c))}" alt="" loading="lazy">
       <span><b>${esc(c.n)}</b> <span class="note">#${esc(c.no)} · ${esc(c.set)} · ${esc(printingLabel(c.pr))}</span></span>
       <span class="num" style="margin-left:auto">${money(c.m)}</span></a>`).join("") : "");
  box.hidden = false;
  sugIdx = -1;
}

/* ---------------- Pokemon page ---------------- */
function renderPokemon(name) {
  const p = S.pokeByName.get(name);
  const all = S.cards.filter((c) => c.pk === name);
  if (!all.length) { $("#app").innerHTML = `<div class="empty">No cards found for ${esc(name)}.</div>`; return; }
  const fam = p && p.f && p.f !== "trainer" ? S.pokemon.filter((x) => x.f === p.f && x.name !== name).sort((a, b) => b.pop - a.pop) : [];
  const cats = [...new Set(all.flatMap((c) => c.ca))];
  const img = p && p.dex ? artwork(p.dex) : thumb(all[0]);
  const st = { sort: "price", bucket: "all", limit: 120 };
  $("#app").innerHTML = `
    <div class="poke-head"><img src="${esc(img)}" alt="${esc(name)}">
      <div><h1>${esc(name)} ${p && p.t && p.t !== "C" && p.t !== "T" ? `<span class="badge ${p.t}">${p.t}-tier</span>` : ""}</h1>
        <div class="note">${all.length} printings tracked${p && p.pop ? ` · popularity ${p.pop}/100` : ""}${p && p.f && p.f !== "trainer" ? ` · family: ${esc(p.f.replace(/_/g, " "))}` : ""}</div>
        ${fam.length ? `<div class="controls">${fam.map((x) => `<a class="tab" href="${pokeHref(x.name)}">${esc(x.name)}</a>`).join("")}</div>` : ""}
        ${cats.map((c) => `<div class="cat">${esc(c)}</div>`).join("")}
      </div></div>
    <div class="controls">
      <label>Sort <select id="pkSort"><option value="price">Price (high→low)</option><option value="chg">Weekly change</option>
        <option value="boom">Boom (hold)</option><option value="new">Newest set</option><option value="cheap">Price (low→high)</option></select></label>
      <label>Range <select id="pkBucket"><option value="all">All prices</option>${Object.entries(BUCKETS).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></label>
    </div>
    <div class="tiles" id="pkTiles"></div><div class="controls" id="pkMore"></div>`;
  const draw = () => {
    let list = st.bucket === "all" ? all : all.filter((c) => c.bk === st.bucket);
    const sorters = { price: (a, b) => (b.m || 0) - (a.m || 0), cheap: (a, b) => (a.m || 0) - (b.m || 0),
      chg: (a, b) => (b.w ?? -9) - (a.w ?? -9), boom: (a, b) => (b.bh ?? -1) - (a.bh ?? -1), new: (a, b) => (b.rel || "").localeCompare(a.rel || "") };
    list = [...list].sort(sorters[st.sort]);
    $("#pkTiles").innerHTML = list.slice(0, st.limit).map(tile).join("") || '<div class="empty">Nothing in this range.</div>';
    $("#pkMore").innerHTML = list.length > st.limit ? `<button class="btn alt" id="more">Show more (${list.length - st.limit})</button>` : "";
    const m = $("#more"); if (m) m.onclick = () => { st.limit += 120; draw(); };
  };
  $("#pkSort").onchange = (e) => { st.sort = e.target.value; draw(); };
  $("#pkBucket").onchange = (e) => { st.bucket = e.target.value; draw(); };
  draw();
}

/* ---------------- card page ---------------- */
function chartSVG(pts) {
  const W = 640, H = 220, P = 36;
  const vals = pts.flatMap((p) => [p[1], p[2]]).filter((v) => v != null);
  if (!pts.length || !vals.length) return "";
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (hi - lo < 0.01) { lo *= 0.9; hi *= 1.1; }
  const x = (i) => P + (pts.length === 1 ? (W - 2 * P) / 2 : (i * (W - 2 * P)) / (pts.length - 1));
  const y = (v) => H - P - ((v - lo) / (hi - lo)) * (H - 2 * P);
  const line = (k) => pts.map((p, i) => (p[k] == null ? null : `${x(i)},${y(p[k])}`)).filter(Boolean).join(" ");
  const dots = (k, color) => pts.map((p, i) => (p[k] == null ? "" : `<circle cx="${x(i)}" cy="${y(p[k])}" r="3" fill="${color}"/>`)).join("");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Price history">
    <line x1="${P}" y1="${H - P}" x2="${W - P}" y2="${H - P}" stroke="currentColor" opacity=".15"/>
    <text x="4" y="${y(hi) + 4}">${money(hi)}</text><text x="4" y="${y(lo) + 4}">${money(lo)}</text>
    <text x="${P}" y="${H - 10}">${esc(pts[0][0])}</text><text x="${W - P}" y="${H - 10}" text-anchor="end">${esc(pts[pts.length - 1][0])}</text>
    <polyline fill="none" stroke="#ffcb05" stroke-width="2" stroke-dasharray="5 4" points="${line(2)}"/>
    <polyline fill="none" stroke="#e3350d" stroke-width="2.5" points="${line(1)}"/>
    ${pts.length < 20 ? dots(1, "#e3350d") + dots(2, "#ffcb05") : ""}
  </svg>`;
}
async function renderCard(sku) {
  const c = S.bySku.get(sku);
  if (!c) { $("#app").innerHTML = `<div class="empty">Card not found.</div>`; return; }
  const L = links(c);
  const siblings = (S.byId.get(c.id) || []).filter((x) => x.s !== c.s);
  const more = c.pk ? S.cards.filter((x) => x.pk === c.pk && x.id !== c.id).sort((a, b) => (b.bh ?? -1) - (a.bh ?? -1) || b.m - a.m).slice(0, 12) : [];
  const w = watch()[c.s];
  const basis = c.wb === "tcg7d" ? "vs ~7 days ago (TCGPlayer)" : c.wb === "cm7v30" ? "Cardmarket 7d vs 30d sold avg" : "not enough data yet";
  $("#app").innerHTML = `
    <div class="card-page">
      <div><img class="big" src="${esc(c.img || "")}" alt="${esc(c.n)}"></div>
      <div>
        <div class="note"><a href="${c.pk ? pokeHref(c.pk) : "#/"}">${esc(c.pk || "Card")}</a> · ${esc(c.set)} (${esc(c.rel || "")})</div>
        <h1>${esc(c.n)} <span class="muted">#${esc(c.no)}${c.tot ? "/" + c.tot : ""}</span></h1>
        <div>${esc(c.r || "")} · ${esc(printingLabel(c.pr))} ${c.t === "S" || c.t === "A" ? `<span class="badge ${c.t}">${c.t}-tier Pokémon</span>` : ""}</div>
        <div class="stats">
          <div class="stat"><div class="k">Market (NM, sold-based)</div><div class="v">${money(c.m)}</div></div>
          <div class="stat"><div class="k">Lowest ask (TCGPlayer)</div><div class="v">${money(c.lo)}</div></div>
          <div class="stat"><div class="k">Weekly change</div><div class="v ${cls(c.w)}">${pct(c.w)}</div><div class="note">${esc(basis)}</div></div>
          ${c.fv ? `<div class="stat"><div class="k">Peer fair value</div><div class="v">${money(c.fv)}</div></div>` : ""}
          ${c.bh != null ? `<div class="stat"><div class="k">Boom: hold / flip</div><div class="v boom">${c.bh.toFixed(0)} / ${c.bf.toFixed(0)}</div></div>` : ""}
          ${c.sd != null ? `<div class="stat"><div class="k">Sale-days (14d, Cardmarket)</div><div class="v">${c.sd}</div></div>` : ""}
        </div>
        <div class="buy">
          <a class="btn primary" href="${L.tcgplayer}" target="_blank" rel="noopener">Buy on TCGPlayer (NM)</a>
          <a class="btn alt" href="${L.ebayBin}" target="_blank" rel="noopener">eBay Buy It Now (raw)</a>
          <a class="btn alt" href="${L.ebaySold}" target="_blank" rel="noopener">eBay sold comps</a>
          <a class="btn alt" href="${L.priceCharting}" target="_blank" rel="noopener">PriceCharting</a>
        </div>
        <div class="buy">
          <button class="btn alt star ${w ? "on" : ""}" id="starBtn">${w ? "★ Watching" : "☆ Add to watchlist"}</button>
          ${w ? `<label class="note">Target buy $ <input type="number" step="0.01" min="0" id="target" value="${w.target ?? ""}" style="width:100px"></label>` : ""}
          <button class="btn alt" id="collBtn">+ Add to my collection</button>
        </div>
        <form id="collForm" class="controls panel" hidden>
          <label>Paid $ <input type="number" step="0.01" min="0" id="cPrice" value="${(c.lo ?? c.m ?? 0).toFixed(2)}" style="width:100px"></label>
          <label>Qty <input type="number" min="1" id="cQty" value="1" style="width:70px"></label>
          <label>Date <input type="date" id="cDate" value="${today()}"></label>
          <label>Where <select id="cVenue"><option>TCGPlayer</option><option>eBay</option><option>Local / show</option><option>Other</option></select></label>
          <button class="btn primary" type="submit">Save</button>
        </form>
        ${c.ca.map((x) => `<div class="cat">Catalyst: ${esc(x)}</div>`).join("")}
        ${c.fl.map((x) => `<div class="flag">${esc(x)}</div>`).join("")}
      </div>
    </div>
    ${c.c[0] != null ? `<div class="section panel"><h2>Score breakdown</h2><div class="bars">${COMP.map(([k, label], i) => `
      <div class="bar"><span>${k} · ${label}</span><div class="track"><div class="fill" style="width:${c.c[i] ?? 0}%"></div></div><span class="num">${c.c[i] ?? "–"}</span></div>`).join("")}</div>
      <p class="note">Value, Momentum and Liquidity are ranked against other cards in the ${BUCKETS[c.bk] || ""} range. Popularity, Scarcity and Catalyst are absolute (0–100).</p></div>`
      : `<div class="section note">Scores are calculated for cards in the $5–100 ranges only.</div>`}
    <div class="section panel"><h2>Price history</h2><div id="chart" class="note">Loading…</div>
      <p class="note"><span style="color:#e3350d">━</span> market &nbsp; <span style="color:#ffcb05">┅</span> lowest ask · history builds from daily snapshots.</p></div>
    ${siblings.length ? `<div class="section"><h2>Other printings</h2><div class="tiles">${siblings.map(tile).join("")}</div></div>` : ""}
    ${more.length ? `<div class="section"><h2>More ${esc(c.pk)} cards</h2><div class="tiles">${more.map(tile).join("")}</div>
      <p><a href="${pokeHref(c.pk)}">See all ${esc(c.pk)} cards →</a></p></div>` : ""}`;
  $("#starBtn").onclick = () => { toggleWatch(c.s); renderCard(sku); };
  const t = $("#target");
  if (t) t.onchange = () => { const all = watch(); all[c.s].target = t.value ? parseFloat(t.value) : null; store.set("watch", all); };
  $("#collBtn").onclick = () => { $("#collForm").hidden = !$("#collForm").hidden; };
  $("#collForm").onsubmit = (e) => {
    e.preventDefault();
    const col = collection();
    col.push({ id: Date.now(), sku: c.s, price: parseFloat($("#cPrice").value) || 0, qty: parseInt($("#cQty").value, 10) || 1,
      date: $("#cDate").value, venue: $("#cVenue").value });
    store.set("collection", col);
    $("#collForm").innerHTML = `<span>Saved to your collection. <a href="#/collection">View collection →</a></span>`;
  };
  const pts = await history(c);
  const el = $("#chart");
  if (el) el.innerHTML = pts.length > 1 ? chartSVG(pts) : (pts.length ? chartSVG(pts) + `<p class="note">Only ${pts.length} snapshot so far. The chart fills in as the daily job runs.</p>` : "No history yet.");
}

/* ---------------- watchlist ---------------- */
function renderWatchlist() {
  const w = watch();
  const rows = Object.entries(w).map(([sku, v]) => ({ c: S.bySku.get(sku), v, sku })).filter((r) => r.c);
  $("#app").innerHTML = `<h1>★ Watchlist</h1>
    <p class="note">Stored privately in this browser. Set a target price; the home page highlights cards whose lowest ask is at or under it.</p>
    ${rows.length ? `<div class="panel"><table class="tbl"><thead><tr><th>Card</th><th class="r">Market</th><th class="r">Lowest ask</th>
      <th class="r">Target</th><th class="r">Week</th><th class="r">Boom</th><th></th></tr></thead><tbody>
      ${rows.map(({ c, v }) => `<tr><td><a href="${cardHref(c)}"><b>${esc(c.n)}</b></a> <span class="note">#${esc(c.no)} · ${esc(c.set)} · ${esc(printingLabel(c.pr))}</span></td>
        <td class="r">${money(c.m)}</td><td class="r ${v.target && c.lo != null && c.lo <= v.target ? "up" : ""}">${money(c.lo)}</td>
        <td class="r"><input type="number" step="0.01" min="0" data-target="${esc(c.s)}" value="${v.target ?? ""}" style="width:90px"></td>
        <td class="r ${cls(c.w)}">${pct(c.w)}</td><td class="r">${c.bh != null ? c.bh.toFixed(0) : "–"}</td>
        <td><button class="btn alt" data-rm="${esc(c.s)}">Remove</button></td></tr>`).join("")}
      </tbody></table></div>` : `<div class="empty">Nothing yet. Open any card and click ☆ Add to watchlist.</div>`}`;
  document.querySelectorAll("[data-target]").forEach((i) => i.onchange = () => {
    const all = watch(); all[i.dataset.target].target = i.value ? parseFloat(i.value) : null; store.set("watch", all); });
  document.querySelectorAll("[data-rm]").forEach((b) => b.onclick = () => { toggleWatch(b.dataset.rm); renderWatchlist(); });
}

/* ---------------- collection / portfolio ---------------- */
function renderCollection() {
  const col = collection();
  const rows = col.map((e) => {
    const c = S.bySku.get(e.sku);
    const value = c && c.m != null ? c.m * e.qty : null;
    const cost = e.price * e.qty;
    return { e, c, value, cost, pl: value == null ? null : value - cost };
  });
  const cost = rows.reduce((s, r) => s + r.cost, 0);
  const value = rows.reduce((s, r) => s + (r.value ?? r.cost), 0);
  const pl = value - cost;
  $("#app").innerHTML = `<h1>My collection</h1>
    <p class="note">Your portfolio at today's NM market prices. Stored privately in this browser; export a backup now and then.</p>
    <div class="chips section">
      <div class="chip"><div class="k">Cost basis</div><div class="v">${money(cost)}</div></div>
      <div class="chip"><div class="k">Market value</div><div class="v">${money(value)}</div></div>
      <div class="chip"><div class="k">Unrealized P/L</div><div class="v ${cls(cost ? pl / cost : 0)}">${pl >= 0 ? "+" : "−"}${money(Math.abs(pl))}</div>
        <div class="s ${cls(cost ? pl / cost : 0)}">${cost ? pct(pl / cost) : "–"}</div></div>
      <div class="chip"><div class="k">Cards</div><div class="v">${rows.reduce((s, r) => s + r.e.qty, 0)}</div></div>
    </div>
    <div class="controls"><button class="btn alt" id="exp">Export backup (JSON)</button>
      <label class="btn alt">Import backup <input type="file" id="imp" accept="application/json" hidden></label></div>
    ${rows.length ? `<div class="panel"><table class="tbl"><thead><tr><th>Card</th><th class="r">Qty</th><th class="r">Paid</th><th>Bought</th>
      <th class="r">Market now</th><th class="r">P/L</th><th class="r">P/L %</th><th></th></tr></thead><tbody>
      ${rows.map(({ e, c, pl, cost: cst }) => `<tr><td>${c ? `<a href="${cardHref(c)}"><b>${esc(c.n)}</b></a> <span class="note">#${esc(c.no)} · ${esc(c.set)}</span>` : esc(e.sku)}</td>
        <td class="r">${e.qty}</td><td class="r">${money(e.price)}</td><td>${esc(e.date)} <span class="note">${esc(e.venue || "")}</span></td>
        <td class="r">${money(c?.m)}</td><td class="r ${cls(pl)}">${pl == null ? "–" : (pl >= 0 ? "+" : "−") + money(Math.abs(pl))}</td>
        <td class="r ${cls(pl)}">${pl == null || !cst ? "–" : pct(pl / cst)}</td>
        <td><button class="btn alt" data-del="${e.id}">Remove</button></td></tr>`).join("")}
      </tbody></table></div>
      <p class="note">Reselling costs roughly 13% in eBay fees plus shipping, so a card needs about 20% gain to break even.</p>`
      : `<div class="empty">No cards yet. Open any card and click “+ Add to my collection”.</div>`}`;
  document.querySelectorAll("[data-del]").forEach((b) => b.onclick = () => {
    store.set("collection", collection().filter((e) => String(e.id) !== b.dataset.del)); renderCollection(); });
  $("#exp").onclick = () => {
    const blob = new Blob([JSON.stringify({ watch: watch(), collection: collection() }, null, 2)], { type: "application/json" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `pokenm-backup-${today()}.json` });
    a.click(); URL.revokeObjectURL(a.href);
  };
  $("#imp").onchange = async (ev) => {
    const f = ev.target.files[0]; if (!f) return;
    try {
      const d = JSON.parse(await f.text());
      if (d.watch && typeof d.watch === "object") store.set("watch", d.watch);
      if (Array.isArray(d.collection)) store.set("collection", d.collection);
      renderCollection();
    } catch { alertBox("That file isn't a PokeNM backup."); }
  };
}
function alertBox(msg) { const p = document.createElement("div"); p.className = "flag"; p.textContent = msg; $("#app").prepend(p); }

/* ---------------- router ---------------- */
function route() {
  const h = decodeURIComponent((location.hash || "#/").slice(2));
  const [page, ...rest] = h.split("/");
  const arg = rest.join("/");
  $("#suggest").hidden = true;
  setActiveNav();
  window.scrollTo(0, 0);
  if (page === "card") renderCard(arg);
  else if (page === "pokemon") renderPokemon(arg);
  else if (page === "search") renderSearch(arg);
  else if (page === "watchlist") renderWatchlist();
  else if (page === "collection") renderCollection();
  else renderHome();
}

/* ---------------- image fallback ---------------- */
const PLACEHOLDER = "data:image/svg+xml;utf8," + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 63 88"><rect width="63" height="88" rx="4" fill="#1a2742"/>
   <circle cx="31.5" cy="44" r="14" fill="#e3350d"/><rect x="17.5" y="42" width="28" height="4" fill="#1d1f2b"/>
   <path d="M17.5 46a14 14 0 0 0 28 0z" fill="#fff"/><circle cx="31.5" cy="44" r="4" fill="#fff" stroke="#1d1f2b" stroke-width="2"/></svg>`);
document.addEventListener("error", (e) => {
  const img = e.target;
  if (img.tagName === "IMG" && !img.closest(".frame") && img.src !== PLACEHOLDER) { img.src = PLACEHOLDER; img.title = "No scan available"; }
}, true);

/* ---------------- boot ---------------- */
function initUI() {
  const theme = store.get("theme", "dark");
  document.documentElement.dataset.theme = theme;
  $("#themeBtn").onclick = () => {
    const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = t; store.set("theme", t);
  };
  const input = $("#searchInput");
  let timer;
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(renderSuggest, 120); });
  input.addEventListener("keydown", (e) => {
    const items = [...$("#suggest").querySelectorAll("a")];
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!items.length) return;
      sugIdx = (sugIdx + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      items.forEach((a, i) => a.classList.toggle("active", i === sugIdx));
    } else if (e.key === "Enter" && sugIdx >= 0 && items[sugIdx]) {
      e.preventDefault(); location.hash = items[sugIdx].getAttribute("href"); input.blur();
    } else if (e.key === "Escape") { $("#suggest").hidden = true; }
  });
  $("#searchForm").onsubmit = (e) => {
    e.preventDefault();
    if (input.value.trim()) location.hash = "#/search/" + encodeURIComponent(input.value.trim());
  };
  document.addEventListener("click", (e) => { if (!e.target.closest(".search")) $("#suggest").hidden = true; });
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !/input|textarea|select/i.test(document.activeElement.tagName)) { e.preventDefault(); input.focus(); }
  });
  let rt; window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(buildFrame, 200); });
  window.addEventListener("hashchange", route);
}

(async () => {
  initUI();
  try { await load(); }
  catch (err) {
    $("#app").innerHTML = `<div class="empty">Couldn't load market data. Run <code>pokenm site</code> then <code>pokenm serve</code>,
      and open the page from that server (not as a file).</div>`;
    return;
  }
  $("#footMeta").innerHTML = `Data as of <b>${esc(S.meta.asof)}</b> · ${S.meta.n_cards.toLocaleString()} printings · ${S.meta.history_days} day(s) of price history.`;
  buildFrame();
  renderTicker();
  route();
})();
