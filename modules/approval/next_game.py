"""CLI for the story side: python -m modules.approval.next_game [claim|requeue|rank]"""
import sys
from modules.approval import stats_store as store

cmd = sys.argv[1] if len(sys.argv) > 1 else "claim"
if cmd == "claim":
    print(store.claim_next_pending() or "No pending games")
elif cmd == "requeue":
    print(f"Re-queued {store.requeue_in_progress()} games")
elif cmd == "rank":
    store.rank_approved(); print("Ranked approved stories")
