import sys, json, uuid, pathlib
sys.path.insert(0, "/home/hatch/workspace/custom-connectors/custom.cloudflare/bin")
from cf import call
script = pathlib.Path("worker.js").read_bytes()
boundary = "----kernl" + uuid.uuid4().hex
meta = json.dumps({"main_module":"worker.js","compatibility_date":"2025-01-01"})
parts = []
def part(name, data, filename=None, ctype="application/octet-stream"):
    h = f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
    if filename: h += f'; filename="{filename}"'
    h += f'\r\nContent-Type: {ctype}\r\n\r\n'
    parts.append(h.encode() + data + b"\r\n")
part("metadata", meta.encode(), ctype="application/json")
part("worker.js", script, filename="worker.js", ctype="application/javascript+module")
parts.append(f"--{boundary}--\r\n".encode())
status, resp = call("PUT", "/accounts/{account}/workers/scripts/kernl-yas",
                    raw=b"".join(parts), content_type=f"multipart/form-data; boundary={boundary}")
print(status, json.dumps(resp)[:600])
status, resp = call("POST", "/accounts/{account}/workers/scripts/kernl-yas/subdomain", {"enabled": True})
print(status, json.dumps(resp)[:300])
