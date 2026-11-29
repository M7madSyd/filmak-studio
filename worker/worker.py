#!/usr/bin/env python3
"""filmak worker (uses anon key + worker secret only; no service_role).
  worker.py next                      -> prints next queued job as JSON (marks it processing) or {}
  worker.py progress JOB_ID "text"    -> update progress text
  worker.py publish JOB_ID file.mp4   -> upload to storage + mark done
  worker.py fail JOB_ID "reason"      -> mark error
Env: ~/projects/.filmak_env (SB_URL, SB_ANON, FM_WORKER)"""
import json, os, sys, requests
env = {}
for l in open(os.path.expanduser("~/projects/.filmak_env")):
    if l.startswith("export "):
        k, v = l[7:].strip().split("=", 1); env[k] = v
U, K, S = env["SB_URL"], env["SB_ANON"], env["FM_WORKER"]
H = {"apikey": K, "Authorization": "Bearer " + K, "Content-Type": "application/json"}
def rpc(n, b):
    r = requests.post(f"{U}/rest/v1/rpc/{n}", headers=H, json=b, timeout=60); r.raise_for_status(); return r.json() if r.text else None
def upd(j, st, prog, url=None, err=None):
    rpc("worker_update", {"sec": S, "jid": j, "st": st, "prog": prog, "url": url, "err": err})
c = sys.argv[1]
if c == "next":
    r = rpc("worker_next", {"sec": S}); print(json.dumps(r[0] if r else {}, ensure_ascii=False))
elif c == "progress": upd(sys.argv[2], "processing", sys.argv[3])
elif c == "fail": upd(sys.argv[2], "error", "فشل", None, sys.argv[3])
elif c == "publish":
    j, f = sys.argv[2], sys.argv[3]; name = f"{j}.mp4"
    with open(f, "rb") as fh:
        r = requests.post(f"{U}/storage/v1/object/videos/{name}", headers={"apikey": K, "Authorization": "Bearer " + K, "Content-Type": "video/mp4", "x-upsert": "true"}, data=fh, timeout=600)
    r.raise_for_status()
    upd(j, "done", "جاهز", f"{U}/storage/v1/object/public/videos/{name}")
    print("published", f"{U}/storage/v1/object/public/videos/{name}")
