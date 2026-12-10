"use strict";
const $ = (s, r = document) => r.querySelector(s);
const el = (tag, attrs = {}, ...kids) => { const e = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) k in e ? (e[k] = v) : e.setAttribute(k, v); for (const c of kids) e.append(c); return e; };
async function api(path, method = "GET", body, raw) {
  const r = await fetch(path, {method, headers: {"X-Requested-With": "studio", ...(raw ? {} : {"Content-Type": "application/json"})}, body: raw ? raw : body === undefined ? undefined : JSON.stringify(body)});
  let d = null; try { d = await r.json(); } catch (e) { /* not json */ }
  if (!r.ok) throw new Error((d && (d.detail || d.error)) || r.statusText);
  return d || {};
}
const say = (m, c = "") => { const s = $("#status"); s.textContent = m; s.className = c || "muted"; };
let data = {memes: [], tags: [], use_as: []}, sel = null, tag = "";
async function poll(jid) {
  $("#job").classList.remove("hide");
  try { for (;;) { const j = await api("/studio/api/jobs/" + jid); $("#barfill").style.width = j.pct + "%"; $("#jobstep").textContent = j.step + " (" + j.pct + "%)";
    if (j.state === "done") return j.result; if (j.state === "error") throw new Error(j.error); await new Promise(r => setTimeout(r, 700)); } }
  finally { $("#job").classList.add("hide"); }
}
const csv = s => s.split(",").map(x => x.trim()).filter(Boolean);
async function load() {
  const q = new URLSearchParams({q: $("#q").value, tag, use_as: $("#useas").value});
  data = await api("/studio/api/memes?" + q);
  if (![...$("#useas").options].slice(1).length) $("#useas").append(...data.use_as.map(u => el("option", {value: u, textContent: u})));
  $("#tags").replaceChildren(...data.tags.map(t => el("span", {className: "chip" + (t === tag ? " on" : ""), textContent: t, onclick: () => { tag = tag === t ? "" : t; load(); }})));
  $("#empty").classList.toggle("hide", data.memes.length > 0);
  $("#cards").replaceChildren(...data.memes.map(m => {
    const c = el("div", {className: "card" + (sel === m.id ? " sel" : ""), onclick: () => select(m.id)},
      el("img", {src: m.thumb_url, alt: m.name, loading: "lazy"}), el("b", {textContent: m.name}),
      el("span", {className: "muted small", textContent: m.duration.toFixed(1) + " s · " + (m.has_audio ? "sound" : "mute") + (m.chroma.on ? " · green screen" : "") + (m.use_as.length ? " · " + m.use_as.join("/") : "")}),
      el("span", {}, ...m.tags.map(t => el("span", {className: "chip", textContent: t}))));
    return c;
  }));
}
function select(id) {
  sel = id; const m = data.memes.find(x => x.id === id); if (!m) return;
  $("#editor").classList.remove("hide"); $("#editor").open = true;
  $("#pv").src = m.clip_url + "?v=" + encodeURIComponent(m.added + m.duration);
  $("#facts").textContent = m.id + " · " + m.width + "x" + m.height + " · " + m.duration + " s · source " + (m.source_url || "uploaded file") + " (source trim " + m.trim.start + "–" + (m.trim.end ?? "end") + ")";
  $("#e_name").value = m.name; $("#e_tags").value = m.tags.join(", "); $("#e_use").value = m.use_as.join(", "); $("#e_notes").value = m.notes || "";
  $("#e_chroma").checked = m.chroma.on; $("#e_ckey").value = m.chroma.color; $("#t_start").value = 0; $("#t_end").value = m.duration;
  load();
}
const common = p => ({name: $("#a_name").value, tags: $("#a_tags").value, use_as: csv($("#a_use").value), chroma: {on: $("#a_chroma").checked, color: $("#a_ckey").value}, ...p});
$("#add_url").onclick = async () => {
  say("Adding…");
  try { const r = await api("/studio/api/memes/url", "POST", common({url: $("#a_url").value, start: $("#a_start").value, end: $("#a_end").value}));
    const m = await poll(r.job); say("Added " + m.name, "ok"); sel = m.id; await load(); select(m.id); }
  catch (e) { say(e.message, "err"); }
};
$("#add_file").onclick = async () => {
  const f = $("#a_file").files[0]; if (!f) return say("choose a file first", "err");
  const q = new URLSearchParams({filename: f.name, start: $("#a_start").value, end: $("#a_end").value, name: $("#a_name").value, tags: $("#a_tags").value,
    use_as: $("#a_use").value.replace(/\s/g, ""), chroma_on: $("#a_chroma").checked, chroma_color: $("#a_ckey").value});
  say("Uploading…");
  try { const r = await api("/studio/api/memes/upload?" + q, "POST", undefined, f); const m = await poll(r.job); say("Added " + m.name, "ok"); await load(); select(m.id); }
  catch (e) { say(e.message, "err"); }
};
$("#e_save").onclick = async () => {
  try { await api("/studio/api/memes/" + sel, "PUT", {name: $("#e_name").value, tags: $("#e_tags").value, use_as: csv($("#e_use").value), notes: $("#e_notes").value,
    chroma: {on: $("#e_chroma").checked, color: $("#e_ckey").value}}); say("Saved", "ok"); await load(); } catch (e) { say(e.message, "err"); }
};
$("#e_del").onclick = async () => {
  if (!confirm("Delete this clip from the library?")) return;
  try { await api("/studio/api/memes/" + sel, "DELETE"); sel = null; $("#editor").classList.add("hide"); $("#pv").removeAttribute("src"); say("Deleted", "ok"); await load(); } catch (e) { say(e.message, "err"); }
};
$("#t_go").onclick = async () => {
  try { const r = await api("/studio/api/memes/" + sel + "/trim", "POST", {start: $("#t_start").value, end: $("#t_end").value}); const m = await poll(r.job); say("Trimmed to " + m.duration + " s", "ok"); await load(); select(sel); }
  catch (e) { say(e.message, "err"); }
};
let qt; $("#q").oninput = () => { clearTimeout(qt); qt = setTimeout(load, 200); }; $("#useas").onchange = load;
load().catch(e => say(e.message, "err"));
