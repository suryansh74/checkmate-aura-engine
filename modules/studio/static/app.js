"use strict";
const $ = (s, r = document) => r.querySelector(s);
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) k in e && k !== "list" ? (e[k] = v) : e.setAttribute(k, v);
  for (const c of kids) e.append(c);
  return e;
};
let pvT = 0, CAT, cfg, prep = null, arrows = [], metaDirty = false, lastResult = null, previewCtl = null, previewTimer = null;

async function api(path, method = "GET", body, raw) {
  const r = await fetch(path, {method, headers: {"X-Requested-With": "studio", ...(raw ? {} : {"Content-Type": "application/json"})},
                               body: raw ? raw : body === undefined ? undefined : JSON.stringify(body)});
  let data = null;
  try { data = await r.json(); } catch (e) { /* not json */ }
  if (!r.ok) throw new Error((data && (data.detail || data.error)) || r.statusText);
  data = data || {};
  data._status = r.status;
  return data;
}
const say = (msg, cls = "") => { const s = $("#status"); s.textContent = msg; s.className = cls || "muted"; };

// ---- config <-> inputs ----------------------------------------------------------------------------------------
const getp = (o, p) => p.split(".").reduce((a, k) => (a == null ? a : a[k]), o);
function setp(o, p, v) { const ks = p.split("."); const last = ks.pop(); ks.reduce((a, k) => a[k], o)[last] = v; }
function readInput(e) {
  if (e.type === "checkbox") return e.checked;
  if (e.type === "number" || e.type === "range") return e.value === "" ? null : Number(e.value);
  return e.value;
}
function writeInput(e, v) {
  if (e.type === "checkbox") e.checked = !!v; else e.value = v == null ? "" : v;
}
function syncInputs() { renderMemes(); document.querySelectorAll("[data-k]").forEach(e => writeInput(e, getp(cfg, e.dataset.k))); renderCaps(); renderMarkers(); renderArrows(); themeSel(); pieceWarn(); audio(); }
function onInput(e) {
  const k = e.target.dataset.k;
  if (!k) return;
  setp(cfg, k, readInput(e.target));
  if (k === "board.light" || k === "board.dark") themeSel();
  if (k === "pieces.set") pieceWarn();
  if (k === "music.track") { audio(); loadDraft(); }
  schedulePreview();
}
document.addEventListener("input", onInput);
document.addEventListener("change", onInput);

// ---- preview --------------------------------------------------------------------------------------------------
function schedulePreview() { clearTimeout(previewTimer); previewTimer = setTimeout(preview, 120); }
async function preview() {
  if (!prep || !prep.ok) return;
  if (previewCtl) previewCtl.abort();
  previewCtl = new AbortController();
  try {
    const r = await fetch("/studio/api/preview?w=720", {method: "POST", signal: previewCtl.signal,
      headers: {"Content-Type": "application/json", "X-Requested-With": "studio"}, body: JSON.stringify({prepared: prep, config: cfg, t: pvT})});
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    const url = URL.createObjectURL(await r.blob());
    const old = $("#pv").src; $("#pv").src = url; if (old.startsWith("blob:")) URL.revokeObjectURL(old);
    $("#pvmsg").classList.add("hide");
  } catch (e) { if (e.name !== "AbortError") { $("#pvmsg").textContent = e.message; $("#pvmsg").classList.remove("hide"); } }
}

// ---- meme layers ---------------------------------------------------------------------------------------------------
function memeTotal() {
  let t = cfg.duration;
  for (const l of cfg.memes || []) {
    if (!l.show || l.mode === "overlay") continue;
    const m = CAT.memes.find(x => x.id === l.meme); if (!m) continue;
    t += Math.min(l.duration || 1e9, l.loop && l.duration ? 1e9 : Math.max(0.2, m.duration - l.clip_start));
  }
  return t;
}
function syncPvt() {
  const s = $("#pvt"); s.max = memeTotal().toFixed(1); if (pvT > +s.max) pvT = +s.max; s.value = pvT; $("#pvtv").textContent = pvT.toFixed(1) + " s";
}
$("#pvt").addEventListener("input", e => { pvT = +e.target.value; $("#pvtv").textContent = pvT.toFixed(1) + " s"; schedulePreview(); });
function renderMemes() {
  if (!cfg) return;
  const box = $("#memelayers"); box.replaceChildren();
  const f = (label, k, attrs = {}) => el("label", {}, label, el("input", {...attrs, "data-k": "memes." + k}));
  (cfg.memes || []).forEach((l, i) => {
    const p = i + ".";
    const sel = el("select", {"data-k": "memes." + p + "meme"}, ...CAT.memes.map(m => el("option", {value: m.id, textContent: m.name + " (" + m.duration.toFixed(1) + "s" + (m.has_audio ? ", sound" : "") + ")"})));
    if (!CAT.memes.some(m => m.id === l.meme)) sel.prepend(el("option", {value: l.meme, textContent: l.meme + " (missing!)"}));
    const mode = el("select", {"data-k": "memes." + p + "mode"}, ...CAT.meme_modes.map(m => el("option", {value: m.id, textContent: m.label})));
    const chk = (label, k) => el("label", {className: "inl"}, el("input", {type: "checkbox", "data-k": "memes." + p + k}), label);
    const ck = el("select", {"data-k": "memes." + p + "chroma.on"}, el("option", {value: "", textContent: "library setting"}), el("option", {value: "true", textContent: "on"}), el("option", {value: "false", textContent: "off"}));
    ck.onchange = e => { cfg.memes[i].chroma.on = e.target.value === "" ? null : e.target.value === "true"; schedulePreview(); syncPvt(); e.stopPropagation(); };
    ck.value = l.chroma.on === null ? "" : String(l.chroma.on); ck.removeAttribute("data-k");
    box.append(el("div", {className: "cap"}, el("b", {textContent: "Layer " + (i + 1) + " "}, el("button", {textContent: "remove", onclick: () => { cfg.memes.splice(i, 1); renderMemes(); syncInputs(); syncPvt(); schedulePreview(); loadDraft(); }})),
      el("div", {className: "grid"}, el("label", {}, "Clip", sel), el("label", {}, "Placement", mode), chk("Visible", "show"),
        f("Overlay centre x (0-1)", p + "x", {type: "number", min: 0, max: 1, step: 0.05, style: "width:5em"}), f("centre y (0-1)", p + "y", {type: "number", min: 0, max: 1, step: 0.05, style: "width:5em"}),
        f("Width (0-1 of canvas)", p + "w", {type: "number", min: 0.05, max: 1, step: 0.05, style: "width:5em"}),
        f("Start (s into the board)", p + "start", {type: "number", min: 0, step: 0.1, style: "width:5em"}), f("Duration (s, empty = whole clip)", p + "duration", {type: "number", min: 0.2, step: 0.1, style: "width:5em"}),
        f("Skip first (s)", p + "clip_start", {type: "number", min: 0, step: 0.1, style: "width:5em"}), chk("Loop", "loop"),
        chk("Meme sound", "audio"), f("Meme volume", p + "volume", {type: "range", min: 0, max: 2, step: 0.05}), f("Music level while it plays (1 = no ducking)", p + "duck", {type: "range", min: 0, max: 1, step: 0.05}),
        el("label", {}, "Green-screen key", ck), f("Key colour", p + "chroma.color", {type: "color", value: "#00ff00"}), f("Similarity", p + "chroma.similarity", {type: "range", min: 0.01, max: 1, step: 0.01}), f("Blend", p + "chroma.blend", {type: "range", min: 0, max: 1, step: 0.01}))));
  });
  if (!CAT.memes.length) box.append(el("div", {className: "muted", textContent: "The library is empty - add clips in the Memes tab first."}));
  syncPvt();
}
$("#addmeme").onclick = () => {
  if (!CAT.memes.length) return say("Add a clip in the Memes tab first", "err");
  const l = structuredClone(CAT.meme_layer); l.meme = CAT.memes[0].id; cfg.memes = cfg.memes || []; cfg.memes.push(l);
  renderMemes(); syncInputs(); schedulePreview(); loadDraft();
};
document.addEventListener("input", e => { if (e.target.dataset && e.target.dataset.k && e.target.dataset.k.startsWith("memes.")) syncPvt(); });

// ---- puzzle ---------------------------------------------------------------------------------------------------
function filters() { const f = {}; document.querySelectorAll("[data-f]").forEach(e => f[e.dataset.f] = e.value); return f; }
async function poll(jid, onTick) {
  for (;;) {
    const j = await api("/studio/api/jobs/" + jid);
    onTick && onTick(j);
    if (j.state === "done") return j;
    if (j.state === "error") throw new Error(j.error);
    await new Promise(r => setTimeout(r, 700));
  }
}
async function setPuzzle(p) {
  prep = p; metaDirty = false;
  const q = p.puzzle, v = p.verdict;
  if (!p.ok) { $("#pdetail").textContent = "Rejected by Stockfish: " + p.reason; $("#render").disabled = true; return; }
  $("#pdetail").replaceChildren(el("b", {textContent: q.id + " · "}), document.createTextNode(
    (q.rating ? "rated " + q.rating + " · " : "") + (q.themes || []).join(", ") + " · Stockfish: " +
    (v.mate_in ? "mate in " + v.mate_in : "eval " + v.eval_cp + " cp") + (v.unique ? ", only move" : "")), " ",
    q.url ? el("a", {href: q.url, target: "_blank", rel: "noopener", textContent: "lichess", style: "color:#faca4c"}) : "");
  $("#render").disabled = false;
  const a = await api("/studio/api/puzzle/arrows", "POST", p); arrows = a.arrows; renderArrows();
  await loadDraft(); preview();
}
async function loadDraft() {
  if (!prep || !prep.ok || metaDirty) return;
  try { const m = await api("/studio/api/metadata", "POST", {prepared: prep, config: cfg}); fillMeta(m); } catch (e) { /* track missing etc. */ }
}
function fillMeta(m) { $("#m_title").value = m.title; $("#m_desc").value = m.description; $("#m_pin").value = m.pinned_comment; metaDirty = false; }
["#m_title", "#m_desc", "#m_pin"].forEach(s => $(s).addEventListener("input", () => { metaDirty = true; }));

async function withDownload(fn, btn) {
  btn.disabled = true;
  try {
    const r = await fn();
    if (r._status === 202) {
      say("Downloading the Lichess puzzle database (~300 MB, only once)…");
      await poll(r.download_job, j => say(j.step));
      say("Database ready.", "ok"); return await fn();
    }
    return r;
  } finally { btn.disabled = false; }
}
$("#random").onclick = async () => {
  say("Picking a random unused puzzle and checking it with Stockfish…");
  try {
    const r = await withDownload(() => api("/studio/api/puzzle/random", "POST", {filters: filters()}), $("#random"));
    await setPuzzle(r); say("Puzzle ready.", "ok");
  } catch (e) { say(e.message, "err"); }
};
$("#custom").onclick = async () => {
  say("Verifying…");
  try { const r = await api("/studio/api/puzzle/custom", "POST", {fen: $("#fen").value, solution: $("#sol").value, require_unique: $("#uniq").checked});
    await setPuzzle(r); say(r.ok ? "Puzzle ready." : "Rejected: " + r.reason, r.ok ? "ok" : "err");
  } catch (e) { say(e.message, "err"); }
};

// ---- board / pieces ---------------------------------------------------------------------------------------------
function themeSel() {
  const t = CAT.board_themes.find(t => t.light === cfg.board.light && t.dark === cfg.board.dark);
  $("#theme").value = t ? t.id : "custom";
}
$("#theme").onchange = e => {
  const t = CAT.board_themes.find(t => t.id === e.target.value);
  if (t) { cfg.board.light = t.light; cfg.board.dark = t.dark; syncInputs(); schedulePreview(); }
};
function pieceWarn() {
  const s = CAT.pieces.find(p => p.id === cfg.pieces.set), w = $("#pwarn");
  const msg = s ? s.id + " (" + s.license + (s.author ? ", " + s.author : "") + ")" : "";
  w.classList.toggle("hide", !(s && s.commercial_ok === false));
  w.textContent = s && s.commercial_ok === false ? "⚠ " + msg + " is a NON-COMMERCIAL license: do not use this set on a monetised channel." : "";
}

// ---- arrows -----------------------------------------------------------------------------------------------------
function renderArrows() {
  const box = $("#arrowlist");
  if (!arrows.length) { box.textContent = "This puzzle has no threat arrows (you can still show the solution's first move)."; }
  else box.replaceChildren();
  for (const a of arrows) {
    const sol = a.key === "sol";
    const per = cfg.arrows.per[a.key] || {};
    const show = el("input", {type: "checkbox", checked: sol ? cfg.arrows.solution.show : per.show !== false});
    const col = el("input", {type: "color", value: sol ? cfg.arrows.solution.color : per.color || cfg.arrows.color});
    show.onchange = () => { if (sol) cfg.arrows.solution.show = show.checked; else (cfg.arrows.per[a.key] ||= {}).show = show.checked; schedulePreview(); };
    col.oninput = () => { if (sol) cfg.arrows.solution.color = col.value; else (cfg.arrows.per[a.key] ||= {}).color = col.value; schedulePreview(); };
    box.append(el("div", {className: "row ar"}, show, el("span", {textContent: a.from + " → " + a.to + (sol ? "  (solution's first move)" : "  (opponent threat)")}), col));
  }
}

// ---- markers ----------------------------------------------------------------------------------------------------
const SQS = ["$to", "$from"].concat([..."abcdefgh"].flatMap(f => [..."12345678"].map(r => f + r)));
function renderMarkers() {
  const box = $("#markers"); box.replaceChildren();
  cfg.markers.forEach((m, i) => {
    const sq = el("select"); SQS.forEach(s => sq.append(el("option", {value: s, textContent: s === "$to" ? "first move: to-square" : s === "$from" ? "first move: from-square" : s})));
    sq.value = m.square;
    const ic = el("select"); CAT.icons.forEach(c => ic.append(el("option", {value: c.id, textContent: c.label}))); ic.value = m.icon;
    const col = el("input", {type: "color", value: m.color || (CAT.icons.find(c => c.id === m.icon) || {}).color || "#1baca6"});
    const size = el("input", {type: "number", min: 20, max: 90, value: m.size, style: "width:4.5em"});
    const txt = el("input", {value: m.text || "", placeholder: "text", maxLength: 3, style: "width:4em"});
    const rm = el("button", {textContent: "remove"});
    const upd = () => { m.square = sq.value; m.icon = ic.value; m.size = +size.value; m.text = txt.value; schedulePreview(); };
    [sq, ic, size, txt].forEach(x => x.onchange = x.oninput = upd);
    col.oninput = () => { m.color = col.value; schedulePreview(); };
    ic.addEventListener("change", () => { m.color = null; col.value = (CAT.icons.find(c => c.id === ic.value) || {}).color; });
    rm.onclick = () => { cfg.markers.splice(i, 1); renderMarkers(); schedulePreview(); };
    box.append(el("div", {className: "row mk"}, sq, ic, col, size, txt, rm));
  });
}
$("#addmarker").onclick = () => { cfg.markers.push({square: "$to", icon: "brilliant", color: null, size: 56, text: ""}); renderMarkers(); schedulePreview(); };

// ---- captions ---------------------------------------------------------------------------------------------------
const CAPS = {hook1: "Hook line 1", hook2: "Hook line 2", info1: "Info line 1 (threat)", info2: "Info line 2 (goal)", cta: "Call to action"};
function renderCaps() {
  const box = $("#caps"); box.replaceChildren();
  for (const [k, label] of Object.entries(CAPS)) {
    const c = cfg.captions[k];
    const g = el("div", {className: "grid"});
    const add = (lab, node, inl) => g.append(el("label", {className: inl ? "inl" : ""}, ...(inl ? [node, lab] : [lab, node])));
    const bind = (node, prop, conv = x => x) => { const ev = node.type === "checkbox" ? "change" : "input";
      node.addEventListener(ev, () => { c[prop] = node.type === "checkbox" ? node.checked : conv(node.value); schedulePreview(); }); return node; };
    const font = el("select"); CAT.fonts.forEach(f => font.append(el("option", {value: f.id, textContent: f.label}))); font.value = c.font;
    add("show", bind(el("input", {type: "checkbox", checked: c.show}), "show"), true);
    add("text", bind(el("input", {value: c.text}), "text"));
    add("font", bind(font, "font"));
    add("size", bind(el("input", {type: "number", min: 20, max: 200, value: c.size}), "size", Number));
    add("colour", bind(el("input", {type: "color", value: c.color}), "color"));
    add("vertical position (baseline y, 0-1920)", bind(el("input", {type: "number", min: 0, max: 1920, step: 5, value: c.y}), "y", Number));
    add("outline px", bind(el("input", {type: "number", min: 0, max: 20, value: c.stroke}), "stroke", Number));
    add("outline colour", bind(el("input", {type: "color", value: c.stroke_color}), "stroke_color"));
    add("drop shadow", bind(el("input", {type: "checkbox", checked: c.shadow}), "shadow"), true);
    box.append(el("div", {className: "cap"}, el("b", {textContent: label}), g));
  }
}

// ---- music ------------------------------------------------------------------------------------------------------
function fillTracks() {
  const s = $("#track"); s.replaceChildren(el("option", {value: "auto", textContent: "auto (least-used track)"}), el("option", {value: "none", textContent: "no music (silent draft)"}));
  CAT.music.filter(m => m.available).forEach(m => s.append(el("option", {value: m.file, textContent: m.artist + " - " + m.title + " (used " + m.used + "×)"})));
  s.value = cfg ? cfg.music.track : "auto"; if (s.value !== (cfg && cfg.music.track)) { s.value = "auto"; }
}
function audio() {
  const m = CAT.music.find(m => m.file === cfg.music.track) || CAT.music.find(m => m.available);
  $("#aud").src = m && m.url ? m.url : "";
}
$("#fetchmusic").onclick = async () => {
  $("#musicmsg").textContent = "downloading… (needs internet + yt-dlp)";
  try { const r = await api("/studio/api/music/fetch", "POST", {limit: 3}); const j = await poll(r.job, j => $("#musicmsg").textContent = j.step);
    CAT.music = (await api("/studio/api/catalog")).music; fillTracks(); $("#musicmsg").textContent = "added " + (j.result.added || 0) + " track(s)"; }
  catch (e) { $("#musicmsg").textContent = e.message; }
};
$("#upload").onclick = async () => {
  const f = $("#up").files[0]; if (!f) return;
  const q = new URLSearchParams({filename: f.name, title: $("#up_title").value, artist: $("#up_artist").value, license: $("#up_license").value, credit: $("#up_credit").value});
  try { const r = await api("/studio/api/music/upload?" + q, "POST", undefined, f); CAT.music = r.music; fillTracks(); cfg.music.track = r.file; $("#track").value = r.file; audio(); loadDraft(); $("#musicmsg").textContent = "uploaded " + r.file; }
  catch (e) { $("#musicmsg").textContent = e.message; }
};

// ---- render -----------------------------------------------------------------------------------------------------
function meta() { return metaDirty ? {title: $("#m_title").value, description: $("#m_desc").value, pinned_comment: $("#m_pin").value} : null; }
function progress(j) { $("#job").classList.remove("hide"); $("#barfill").style.width = j.pct + "%"; $("#jobstep").textContent = j.step + " (" + j.pct + "%)"; }
function showResult(r) {
  lastResult = r;
  $("#result").classList.remove("hide");
  $("#vid").src = r.video_url; $("#dl").href = r.video_url; $("#dlt").href = r.thumb_url;
  const q = r.qc; $("#qc").textContent = (q.pass ? "QC pass" : "QC FAIL" + (q.note ? " – " + q.note : "")) + " · " + q.duration_s + " s · " + q.lufs + " LUFS · " + r.secs + " s to render";
  $("#qc").className = q.pass ? "ok" : "err";
  $("#where").textContent = r.mp4_path;
  fillMeta(r.meta); $("#savemeta").disabled = false;
}
$("#render").onclick = async () => {
  $("#render").disabled = true; $("#result").classList.add("hide");
  try {
    const r = await api("/studio/api/render", "POST", {prepared: prep, config: cfg, metadata: meta(), ledger: $("#ledger").checked});
    const j = await poll(r.job, progress);
    showResult(j.result); say("Rendered.", "ok");
  } catch (e) { say(e.message, "err"); }
  $("#render").disabled = false; $("#job").classList.add("hide");
};
$("#savemeta").onclick = async () => {
  try { await api("/studio/api/outputs/" + lastResult.id + "/metadata", "PUT", {title: $("#m_title").value, description: $("#m_desc").value, pinned_comment: $("#m_pin").value});
    $("#metamsg").textContent = "saved to metadata.json / metadata.txt"; } catch (e) { $("#metamsg").textContent = e.message; }
};
$("#batch").onclick = async () => {
  $("#bres").replaceChildren(); $("#batch").disabled = true;
  try {
    const r = await withDownload(() => api("/studio/api/batch", "POST", {n: +$("#bn").value, config: cfg, filters: filters(), ledger: $("#ledger").checked}), $("#batch"));
    $("#batch").disabled = true;
    const j = await poll(r.job, progress);
    for (const x of j.result.results) $("#bres").append(el("a", {href: x.video_url, target: "_blank"}, el("img", {src: x.thumb_url}), x.id + (x.qc.pass ? "" : " (QC fail)")));
    say("Batch done: " + j.result.results.length + " video(s) in outputs/shorts/puzzle/" + (j.result.errors.length ? " · " + j.result.errors.join("; ") : ""), j.result.errors.length ? "err" : "ok");
  } catch (e) { say(e.message, "err"); }
  $("#batch").disabled = false; $("#job").classList.add("hide");
};

// ---- presets ----------------------------------------------------------------------------------------------------
function fillPresets(sel) { const s = $("#preset"); s.replaceChildren(...CAT.presets.map(n => el("option", {value: n, textContent: n}))); if (sel) s.value = sel; }
async function loadPreset(n) { cfg = await api("/studio/api/presets/" + encodeURIComponent(n)); fillTracks(); syncInputs(); schedulePreview(); loadDraft(); say("Loaded preset " + n, "ok"); }
$("#pload").onclick = () => loadPreset($("#preset").value).catch(e => say(e.message, "err"));
$("#psave").onclick = async () => {
  const n = $("#pname").value.trim() || $("#preset").value; if (!n) return;
  try { const r = await api("/studio/api/presets/" + encodeURIComponent(n), "PUT", cfg); CAT.presets = r.presets; fillPresets(r.name); say("Saved preset " + r.name, "ok"); } catch (e) { say(e.message, "err"); }
};
$("#pdel").onclick = async () => { try { const r = await api("/studio/api/presets/" + encodeURIComponent($("#preset").value), "DELETE"); CAT.presets = r.presets; fillPresets(); } catch (e) { say(e.message, "err"); } };
$("#preset0").onclick = () => { cfg = structuredClone(CAT.default_config); fillTracks(); syncInputs(); schedulePreview(); };

// ---- start ------------------------------------------------------------------------------------------------------
(async () => {
  CAT = await api("/studio/api/catalog");
  cfg = structuredClone(CAT.default_config);
  $("#theme").replaceChildren(...CAT.board_themes.map(t => el("option", {value: t.id, textContent: t.label})), el("option", {value: "custom", textContent: "custom colours"}));
  $("#pieceset").replaceChildren(...CAT.pieces.map(p => el("option", {value: p.id, textContent: p.id + (p.commercial_ok === false ? "  (non-commercial)" : "")})));
  document.querySelectorAll("[data-f]").forEach(e => e.value = CAT.filter_defaults[e.dataset.f] ?? "");
  fillPresets(); fillTracks();
  if (CAT.presets.includes("default")) { await loadPreset("default"); $("#preset").value = "default"; } else syncInputs();
})().catch(e => say(e.message, "err"));
