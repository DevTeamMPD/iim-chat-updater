#!/usr/bin/env python3
"""Upload IIM data to Supabase — iim_sessions + iim_messages

CLI:
  upload_supabase.py [--run-start EPOCH]        upload + log a 'success' run
  upload_supabase.py --log-error "detail" [--run-start EPOCH]
                                                write an 'error' run-log only
                                                (no upload — used by the .bat
                                                when scraping/upload failed)
"""
import json, sys, time, argparse
from pathlib import Path
import requests

SUPABASE_URL = "https://nroyacasuchqniaiuirk.supabase.co"
ANON_KEY     = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Im5yb3lhY2FzdWNocW5pYWl1aXJrIiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODA5MDE3NjIsImV4cCI6MjA5NjQ3Nzc2Mn0.kN_o7boGn592MCf9HwhHI9vNzA9ncFgDAqeRQzfGQZ8"

HEADERS = {
    "apikey": ANON_KEY,
    "Authorization": f"Bearer {ANON_KEY}",
    "Content-Type": "application/json",
    "Prefer": "resolution=merge-duplicates,return=minimal",
}

WORKSPACE = Path(__file__).parent / "output"
BATCH = 200


def log_run(status: str, *, sessions_fetched=0, sessions_uploaded=0,
            pages_scanned=0, duration_sec=0, error_detail=None, message=None):
    """Append a row to iim_run_logs so the /integrations web panel can show it.

    iim_run_logs has RLS (anon can only read), so we go through the
    SECURITY DEFINER RPC log_iim_run() which anon is allowed to execute.
    Best-effort: never let a logging failure crash the pipeline.
    """
    try:
        r = requests.post(
            f"{SUPABASE_URL}/rest/v1/rpc/log_iim_run",
            headers={"apikey": ANON_KEY, "Authorization": f"Bearer {ANON_KEY}",
                     "Content-Type": "application/json"},
            json={"p_status": status, "p_sessions_fetched": int(sessions_fetched),
                  "p_sessions_uploaded": int(sessions_uploaded),
                  "p_pages_scanned": int(pages_scanned),
                  "p_duration_sec": round(float(duration_sec), 1),
                  "p_error_detail": error_detail, "p_message": message},
            timeout=15)
        if r.status_code not in (200, 201, 204):
            print(f"  [WARN] log_run: {r.status_code} {r.text[:150]}")
    except Exception as e:
        print(f"  [WARN] log_run failed: {e}")

def upsert(table: str, rows: list):
    if not rows: return
    r = requests.post(f"{SUPABASE_URL}/rest/v1/{table}", headers=HEADERS, json=rows)
    if r.status_code not in (200, 201):
        print(f"  [ERROR] {table}: {r.status_code} {r.text[:200]}")
        sys.exit(1)

def upload(run_start=None):
    started = float(run_start) if run_start else time.time()
    files = sorted(WORKSPACE.glob("IIM_Chats_*.json"))
    if not files:
        print("[ERROR] ไม่พบ IIM_Chats_*.json"); sys.exit(1)
    f = files[-1]
    print(f"[READ] {f.name}")
    data = json.loads(f.read_text(encoding="utf-8"))
    sessions = data["sessions"]
    fetched_at = data.get("fetched_at", "")
    print(f"[INFO] {len(sessions)} sessions")

    # ── 1. Upsert sessions ──────────────────────────────────────────────
    print("[UPSERT] iim_sessions ...")
    sess_rows = []
    for s in sessions:
        last_t = s.get("last_time") or None
        sess_rows.append({
            "ms_id":         s["ms_id"],
            "customer":      s.get("customer") or "",
            "channel":       s.get("channel") or "",
            "page":          s.get("page") or "",
            "msg_type":      s.get("msg_type") or "",
            "account_type":  s.get("account_type") or "",
            "mop_id":        s.get("mop_id") or "",
            "mop_status":    s.get("mop_status") or "",
            "order_status":  s.get("order_status") or "",
            "tags":          s.get("tags") or [],
            "session_tag":   s.get("session_tag") or "",
            "no_read_count": int(s.get("no_read_count") or 0),
            "remark":        s.get("remark") or "",
            "last_time":     last_t,
            "msg_count":     int(s.get("msg_count") or 0),
            "fetched_at":    fetched_at or None,
        })

    for i in range(0, len(sess_rows), BATCH):
        chunk = sess_rows[i:i+BATCH]
        upsert("iim_sessions", chunk)
        print(f"  {min(i+BATCH, len(sess_rows))}/{len(sess_rows)}")

    # ── 2. Delete old messages then insert fresh ────────────────────────
    print("[MESSAGES] กำลัง upload messages ...")
    ms_ids = [s["ms_id"] for s in sessions]

    # Delete existing messages for these sessions (avoid duplicates)
    del_headers = {**HEADERS, "Prefer": "return=minimal"}
    id_list = ",".join(str(m) for m in ms_ids)
    r = requests.delete(
        f"{SUPABASE_URL}/rest/v1/iim_messages?ms_id=in.({id_list})",
        headers=del_headers)
    if r.status_code not in (200, 204):
        print(f"  [WARN] delete messages: {r.status_code}")

    ins_headers = {**HEADERS, "Prefer": "return=minimal"}
    msg_rows = []
    for s in sessions:
        for m in s.get("messages") or []:
            msg_rows.append({
                "ms_id":  s["ms_id"],
                "time":   m.get("time") or None,
                "dir":    m.get("dir") or "",
                "fmt":    m.get("fmt") or "",
                "text":   m.get("text") or "",
                "sender": m.get("sender") or "",
            })

    total_msg = len(msg_rows)
    print(f"  {total_msg} messages รวม")
    ins_h = {**HEADERS, "Prefer": "return=minimal"}
    ins_h.pop("Prefer"); ins_h["Prefer"] = "return=minimal"
    for i in range(0, total_msg, BATCH):
        chunk = msg_rows[i:i+BATCH]
        r = requests.post(f"{SUPABASE_URL}/rest/v1/iim_messages", headers=ins_h, json=chunk)
        if r.status_code not in (200, 201):
            print(f"  [ERROR] messages: {r.status_code} {r.text[:200]}"); sys.exit(1)
        print(f"  {min(i+BATCH, total_msg)}/{total_msg}")

    print(f"\n[DONE] sessions={len(sessions)}  messages={total_msg}")

    # ── 3. Record a success row for the /integrations web panel ──────────
    log_run("success",
            sessions_fetched=len(sessions), sessions_uploaded=len(sessions),
            duration_sec=time.time() - started,
            message=f"snapshot {len(sessions)} sessions / {total_msg} messages")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-start", type=float, default=None,
                    help="pipeline start (epoch seconds) for accurate duration")
    ap.add_argument("--log-error", metavar="DETAIL", default=None,
                    help="write an 'error' run-log row and exit (no upload)")
    args = ap.parse_args()

    if args.log_error is not None:
        dur = (time.time() - args.run_start) if args.run_start else 0
        log_run("error", duration_sec=dur, error_detail=args.log_error[:500],
                message="pipeline failed")
        return

    upload(run_start=args.run_start)


if __name__ == "__main__":
    main()
