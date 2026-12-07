"""
Merge a stats CSV produced on another machine (e.g. the Windows box that runs fetching + analysis)
into this machine's outputs/approval/full_game_stats.csv.

Rules (matched by game_id):
  - game not here yet            -> added (story_status pending unless the file says otherwise)
  - game here, analysis failed,
    incoming analysis ok         -> analysis columns taken from the incoming file
  - game here, otherwise         -> nothing overwritten; only EMPTY fields (id, scores...) get filled
  - story_status / story_rank / story_attempts of existing rows are NEVER touched
Handles Excel quirks: UTF-8 BOM, CRLF, ';' delimiters with decimal commas.
A timestamped backup is written to outputs/approval/backups/ before every real merge.
"""

import csv
import io

from modules.approval import stats_store as store

ANALYSIS_FIELDS = ["total_brilliants", "white_brilliants", "black_brilliants", "total_moves",
                   "white_accuracy", "black_accuracy", "overall_accuracy"]
SCORE_FIELDS = ["highest_brilliant_score", "avg_brilliant_score"]
REQUIRED = ["game_id", "total_brilliants", "overall_accuracy"]
NUMERIC = set(ANALYSIS_FIELDS + SCORE_FIELDS + ["id", "story_rank", "story_attempts"])


class MergeError(ValueError):
    pass


def _blank(v) -> bool:
    return v is None or str(v).strip() == ""


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def parse_csv(text: str) -> tuple[list[dict], list[str]]:
    text = text.lstrip("\ufeff")
    if not text.strip():
        raise MergeError("The file is empty.")
    delim = ","
    try:
        delim = csv.Sniffer().sniff(text[:4096], delimiters=",;\t").delimiter
    except csv.Error:
        pass
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delim)
    header = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    rows = []
    for raw in reader:
        row = {}
        for k, v in raw.items():
            if k is None:
                continue
            key = k.strip().lower()
            val = (v or "").strip()
            if delim == ";" and key in NUMERIC:
                val = val.replace(",", ".")
            row[key] = val
        rows.append(row)
    return rows, header


def lookup_targets(text: str) -> set[str]:
    """Game ids in the incoming file that lack an id or a dataset score (the dataset could fill them)."""
    rows, _ = parse_csv(text)
    return {r["game_id"] for r in rows
            if r.get("game_id") and (r.get("analysis_status") or "ok") == "ok"
            and (_blank(r.get("id")) or _num(r.get("highest_brilliant_score")) == 0)}


def _apply_lookup(row: dict, lookup: dict | None) -> bool:
    g = (lookup or {}).get(row.get("game_id", ""))
    if not g:
        return False
    changed = False
    if _blank(row.get("id")):
        row["id"] = g["id"]; changed = True
    if _num(row.get("highest_brilliant_score")) == 0 and _num(row.get("avg_brilliant_score")) == 0 and g["highest"] > 0:
        row["highest_brilliant_score"] = g["highest"]
        row["avg_brilliant_score"] = g["avg"]; changed = True
    return changed


def merge(text: str, *, apply: bool, lookup: dict | None = None) -> dict:
    incoming, header = parse_csv(text)
    missing_cols = [c for c in REQUIRED if c not in header]
    if missing_cols:
        raise MergeError("This doesn't look like a game stats CSV. Missing columns: "
                         + ", ".join(missing_cols) + ". Found: " + ", ".join(header[:12]))

    s = {"incoming_rows": len(incoming), "new_games": 0, "already_present": 0, "updated": 0,
         "duplicates_in_file": 0, "invalid_rows": 0, "ids_or_scores_filled": 0,
         "missing_id_after": 0, "zero_score_after": 0, "total_after": 0, "applied": False, "backup": None}

    seen: dict[str, dict] = {}
    for r in incoming:
        gid = r.get("game_id", "")
        if not gid:
            s["invalid_rows"] += 1
            continue
        if gid in seen:
            s["duplicates_in_file"] += 1
            # prefer an ok row over a failed one
            if (seen[gid].get("analysis_status") or "ok") != "ok" and (r.get("analysis_status") or "ok") == "ok":
                seen[gid] = r
            continue
        seen[gid] = r

    with store.locked():
        rows = store.load()
        by_id = {r["game_id"]: r for r in rows}

        for gid, inc in seen.items():
            inc_status = inc.get("analysis_status") or store.ANALYSIS_OK
            ex = by_id.get(gid)
            if ex is None:
                new = {f: inc.get(f, "") for f in store.FIELDS}
                new["analysis_status"] = inc_status
                st = inc.get("story_status") or store.PENDING
                new["story_status"] = st if st in (store.PENDING, store.APPROVED, store.REJECTED) else store.PENDING
                new["story_attempts"] = inc.get("story_attempts") or 0
                rows.append(new)
                by_id[gid] = new
                s["new_games"] += 1
                continue

            changed = False
            if ex.get("analysis_status") == store.ANALYSIS_FAILED and inc_status == store.ANALYSIS_OK:
                for f in ANALYSIS_FIELDS:
                    ex[f] = inc.get(f, "")
                ex["analysis_status"] = store.ANALYSIS_OK
                changed = True
            for f in ["id"] + SCORE_FIELDS + ANALYSIS_FIELDS:
                if _blank(ex.get(f)) and not _blank(inc.get(f)):
                    ex[f] = inc[f]; changed = True
            for f in SCORE_FIELDS:
                if _num(ex.get(f)) == 0 and _num(inc.get(f)) > 0:
                    ex[f] = inc[f]; changed = True
            s["updated" if changed else "already_present"] += 1

        if lookup:
            for r in rows:
                if r.get("analysis_status") == store.ANALYSIS_OK and _apply_lookup(r, lookup):
                    s["ids_or_scores_filled"] += 1

        ok_rows = [r for r in rows if r.get("analysis_status") == store.ANALYSIS_OK]
        s["missing_id_after"] = sum(_blank(r.get("id")) for r in ok_rows)
        s["zero_score_after"] = sum(_num(r.get("highest_brilliant_score")) == 0 for r in ok_rows)
        s["total_after"] = len(rows)

        if apply and (s["new_games"] or s["updated"] or s["ids_or_scores_filled"]):
            s["backup"] = str(store.backup() or "")
            store.save(rows)
            s["applied"] = True
    return s
