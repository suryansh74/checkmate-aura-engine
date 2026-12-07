"""
Local web page to merge a stats CSV from another machine into this one.

    python -m modules.approval.merge_server            # then open http://localhost:8765
    python -m modules.approval.merge_server --port 9000

Listens on 127.0.0.1 only. Nothing leaves this machine.
Optional: DATASET_CSV=data/brilliants_no_stalemates.csv (used only to fill missing ids / scores).
"""

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from modules.approval import merge as merger
from modules.approval import stats_store as store

MAX_BYTES = 25 * 1024 * 1024
DATASET_CSV = Path(os.environ.get("DATASET_CSV", "data/brilliants_no_stalemates.csv"))


def run_merge(text: str, apply: bool) -> dict:
    targets = merger.lookup_targets(text)
    lookup = None
    if targets and DATASET_CSV.exists():
        from modules.approval.full_dataset_stats import find_games  # imports pandas only when needed
        games, _ = find_games(str(DATASET_CSV), targets)
        lookup = {g["game_id"]: g for g in games}
    result = merger.merge(text, apply=apply, lookup=lookup)
    result["dataset_used"] = lookup is not None
    result["dataset_path"] = str(DATASET_CSV)
    result["dataset_found"] = DATASET_CSV.exists()
    return result


class Handler(BaseHTTPRequestHandler):
    server_version = "StatsMerge/1.0"

    def log_message(self, fmt, *args):
        pass

    # --- helpers
    def _allowed(self) -> bool:
        port = self.server.server_address[1]
        ok_hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        if self.headers.get("Host", "") not in ok_hosts:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in {f"http://{h}" for h in ok_hosts}

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: dict):
        self._send(code, json.dumps(obj).encode(), "application/json")

    # --- routes
    def do_GET(self):
        if not self._allowed():
            return self._json(403, {"error": "forbidden"})
        if self.path == "/":
            return self._send(200, PAGE.encode(), "text/html; charset=utf-8")
        if self.path == "/api/status":
            return self._json(200, {**store.summary(), "dataset_found": DATASET_CSV.exists(),
                                    "dataset_path": str(DATASET_CSV)})
        if self.path == "/download":
            with store.locked():
                data = store.STATS_PATH.read_bytes() if store.STATS_PATH.exists() else b""
            return self._send(200, data, "text/csv",
                              {"Content-Disposition": 'attachment; filename="full_game_stats.csv"'})
        self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self._allowed():
            return self._json(403, {"error": "forbidden"})
        if self.path not in ("/api/preview", "/api/merge"):
            return self._json(404, {"error": "not found"})
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "text/csv":
            return self._json(415, {"error": "send the file as text/csv"})
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BYTES:
            return self._json(413, {"error": f"file must be between 1 byte and {MAX_BYTES // 1024 // 1024} MB"})
        text = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            self._json(200, run_merge(text, apply=self.path == "/api/merge"))
        except merger.MergeError as e:
            self._json(400, {"error": str(e)})
        except Exception as e:  # keep the page usable, show the reason
            self._json(500, {"error": f"{type(e).__name__}: {e}"})


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Merge game stats</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--text:#1d2330;--muted:#667085;--line:#e4e7ec;--accent:#2f6fed;--ok:#157f3b;--warn:#b54708;--bad:#b42318}
@media (prefers-color-scheme:dark){:root{--bg:#12151c;--card:#1b1f2a;--text:#e8eaf0;--muted:#98a2b3;--line:#2c3242;--accent:#6b9bff;--ok:#4ade80;--warn:#fbbf24;--bad:#f87171}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:760px;margin:0 auto;padding:28px 18px 60px}h1{font-size:22px;margin:0 0 4px}.sub{color:var(--muted);margin:0 0 22px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;margin-bottom:16px}
h2{font-size:13px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin:0 0 12px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:10px}
.stat{border:1px solid var(--line);border-radius:10px;padding:10px 12px}.stat b{display:block;font-size:22px}.stat span{color:var(--muted);font-size:12px}
#drop{border:2px dashed var(--line);border-radius:12px;padding:30px 16px;text-align:center;cursor:pointer;color:var(--muted)}
#drop.over,#drop:hover{border-color:var(--accent);color:var(--text)}#drop strong{color:var(--text)}
button{background:var(--accent);color:#fff;border:0;border-radius:9px;padding:10px 16px;font:inherit;font-weight:600;cursor:pointer}
button:disabled{opacity:.45;cursor:not-allowed}button.ghost{background:transparent;color:var(--accent);border:1px solid var(--line)}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:14px}
.msg{margin-top:12px;padding:10px 12px;border-radius:9px;border:1px solid var(--line)}.msg.warn{color:var(--warn)}.msg.bad{color:var(--bad)}.msg.ok{color:var(--ok)}
code{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:2px 6px;font-size:13px}pre{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:10px 12px;overflow:auto;margin:8px 0 0}
a{color:var(--accent)}.hidden{display:none}.small{font-size:13px;color:var(--muted)}
</style></head><body><main>
<h1>Merge game stats</h1>
<p class="sub">Upload the <code>full_game_stats.csv</code> made on the other machine. Games already here keep their story status.</p>

<section class="card"><h2>This machine</h2><div class="grid" id="status"></div>
<p class="small" id="path"></p><p class="small"><a href="/download">Download current CSV</a></p></section>

<section class="card"><h2>1 · Choose the CSV</h2>
<div id="drop" tabindex="0"><strong>Drop the CSV here</strong> or click to browse<input id="file" type="file" accept=".csv,text/csv" class="hidden"></div>
<p class="small" id="fname"></p><div id="msg"></div></section>

<section class="card hidden" id="previewCard"><h2>2 · Check, then merge</h2>
<div class="grid" id="preview"></div><div id="warnings"></div>
<div class="row"><button id="mergeBtn" disabled>Merge</button><button class="ghost" id="cancelBtn">Cancel</button></div></section>

<section class="card hidden" id="doneCard"><h2>Done</h2><div id="doneMsg"></div>
<p class="small" style="margin-top:12px">Next phase, on this machine:</p>
<pre>python -m modules.approval.next_game claim</pre></section>
</main>
<script>
const $=id=>document.getElementById(id);let csvText="";
function stat(label,val){const d=document.createElement("div");d.className="stat";const b=document.createElement("b");b.textContent=val;const s=document.createElement("span");s.textContent=label;d.append(b,s);return d}
function note(el,cls,text){const d=document.createElement("div");d.className="msg "+cls;d.textContent=text;el.appendChild(d)}
async function api(path,opt){const r=await fetch(path,opt);const j=await r.json();if(!r.ok)throw new Error(j.error||r.statusText);return j}
async function refresh(){
  try{const s=await api("/api/status");const g=$("status");g.replaceChildren(
    stat("games in file",s.rows),stat("analysis ok",s.analysis_ok),stat("analysis failed",s.analysis_failed),
    stat("story pending",s.pending),stat("in progress",s.in_progress),stat("approved",s.approved),stat("rejected",s.rejected));
    $("path").textContent="File: "+s.path}catch(e){$("path").textContent=e.message}}
async function post(kind){return api("/api/"+kind,{method:"POST",headers:{"Content-Type":"text/csv"},body:csvText})}
async function choose(file){
  $("msg").replaceChildren();$("doneCard").classList.add("hidden");$("previewCard").classList.add("hidden");
  if(!file)return;$("fname").textContent=file.name+" · "+(file.size/1024).toFixed(0)+" KB";
  csvText=await file.text();
  try{const r=await post("preview");
    $("preview").replaceChildren(stat("rows in file",r.incoming_rows),stat("new games",r.new_games),stat("already here",r.already_present),
      stat("updated",r.updated+r.ids_or_scores_filled),stat("total after",r.total_after));
    const w=$("warnings");w.replaceChildren();
    if(r.duplicates_in_file)note(w,"warn",r.duplicates_in_file+" duplicate game ids inside the file were ignored.");
    if(r.invalid_rows)note(w,"warn",r.invalid_rows+" rows without a game_id were skipped.");
    if(r.missing_id_after||r.zero_score_after){
      let t=r.missing_id_after+" games have no id and "+r.zero_score_after+" have a 0 brilliant score. ";
      t+=r.dataset_found?"The dataset at "+r.dataset_path+" was "+(r.dataset_used?"used":"not needed")+".":
        "Dataset not found at "+r.dataset_path+". Run --migrate-only on the machine that has it, then upload again (or put the dataset there).";
      note(w,"warn",t)}
    const n=r.new_games+r.updated+r.ids_or_scores_filled;
    const b=$("mergeBtn");b.disabled=n===0;b.textContent=n===0?"Nothing to merge":"Merge "+r.new_games+" new game"+(r.new_games===1?"":"s")+(r.updated?" + "+r.updated+" updates":"");
    $("previewCard").classList.remove("hidden")}
  catch(e){note($("msg"),"bad",e.message)}}
$("mergeBtn").onclick=async()=>{const b=$("mergeBtn");b.disabled=true;b.textContent="Merging…";
  try{const r=await post("merge");$("previewCard").classList.add("hidden");const d=$("doneMsg");d.replaceChildren();
    note(d,"ok","Merged "+r.new_games+" new games"+(r.updated?" and updated "+r.updated:"")+". File now has "+r.total_after+" games.");
    if(r.backup)d.appendChild(Object.assign(document.createElement("p"),{className:"small",textContent:"Backup of the previous file: "+r.backup}));
    $("doneCard").classList.remove("hidden");csvText="";$("fname").textContent="";$("file").value="";refresh()}
  catch(e){note($("msg"),"bad",e.message);b.disabled=false;b.textContent="Retry merge"}};
$("cancelBtn").onclick=()=>{csvText="";$("previewCard").classList.add("hidden");$("fname").textContent="";$("file").value=""};
const drop=$("drop");drop.onclick=()=>$("file").click();drop.onkeydown=e=>{if(e.key==="Enter"||e.key===" ")$("file").click()};
$("file").onchange=e=>choose(e.target.files[0]);
["dragover","dragenter"].forEach(t=>drop.addEventListener(t,e=>{e.preventDefault();drop.classList.add("over")}));
["dragleave","drop"].forEach(t=>drop.addEventListener(t,e=>{e.preventDefault();drop.classList.remove("over")}));
drop.addEventListener("drop",e=>choose(e.dataTransfer.files[0]));
refresh();
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Open http://localhost:{args.port}   (Ctrl+C to stop)")
    print(f"Stats file: {store.STATS_PATH}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
