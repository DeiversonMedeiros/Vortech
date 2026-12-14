from pathlib import Path
import os, json, urllib.request
root = Path(r"C:\Users\leand\OneDrive\Desktop\VORTECH1")
for line in (root/".env.local").read_text(encoding="utf-8").splitlines():
    if line and not line.startswith("#") and "=" in line:
        k,v=line.split("=",1); os.environ.setdefault(k.strip(), v.strip().strip('"'))
url=os.environ["SUPABASE_URL"].rstrip("/")
key=os.environ["SUPABASE_SERVICE_ROLE_KEY"]
# recursive list via API - list data/docs with limit high
headers={"Authorization":f"Bearer {key}","apikey":key,"Content-Type":"application/json"}

def list_prefix(prefix, limit=1000):
    body=json.dumps({"prefix":prefix,"limit":limit,"offset":0}).encode()
    req=urllib.request.Request(f"{url}/storage/v1/object/list/anexos", data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode())

# walk
from collections import deque
q=deque(["data/docs"])
files=0
folders=0
while q:
    pref=q.popleft()
    items=list_prefix(pref if pref.endswith("/") else pref+"/" if pref else "", 1000)
    # API uses prefix without requiring trailing for folders as names with id null
    items=list_prefix(pref, 1000)
    for it in items:
        name=it.get("name") or ""
        meta=it.get("metadata")
        full = f"{pref}/{name}" if pref else name
        if meta is None and it.get("id") is None:
            folders += 1
            q.append(full)
        else:
            files += 1
print("storage_files", files, "folders_seen", folders)
