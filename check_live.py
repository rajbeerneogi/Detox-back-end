import json
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid
import zlib

BACKEND = (sys.argv[1] if len(sys.argv) > 1 else "https://detox-back-end.onrender.com").rstrip("/")
ORIGIN = sys.argv[2] if len(sys.argv) > 2 else "https://detox-front-end-hz46.vercel.app"
BAD_ORIGIN = "https://evil.example.com"

results = []


def request(path, method="GET", headers=None, body=None, timeout=90):
    req = urllib.request.Request(BACKEND + path, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
    except Exception as e:  # network error, timeout, DNS
        return None, {}, str(e).encode()


def make_png(w=64, h=64, rgb=(90, 180, 200)):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


def multipart(field, filename, content, ctype):
    boundary = uuid.uuid4().hex
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; '
            f'filename="{filename}"\r\nContent-Type: {ctype}\r\n\r\n').encode()
    body = head + content + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def lower(headers):
    return {k.lower(): v for k, v in headers.items()}


def report(ok, label, hint=""):
    results.append(ok)
    print(("PASS" if ok else "FAIL") + " - " + label)
    if not ok and hint:
        print("       -> " + hint)


print(f"Backend : {BACKEND}")
print(f"Frontend: {ORIGIN}\n")
print("Waking the server (the free tier can take up to a minute)...")

t0 = time.time()
status, hdr, body = request("/")
report(status == 200, f"server is up (GET /), {time.time() - t0:.1f}s",
       "No answer or an error. In Render, open Logs. A SyntaxError means the deploy crashed "
       "and the fixed main.py has not been pushed to the branch Render uses.")

status, hdr, body = request("/openapi.json")
paths = {}
try:
    paths = json.loads(body).get("paths", {})
except Exception:
    pass
report("/api/analyze" in paths, "route /api/analyze exists",
       f"Routes found: {list(paths) or 'none'}. Render may be running an old version.")

status, hdr, _ = request("/api/analyze", "OPTIONS",
                         {"Origin": ORIGIN, "Access-Control-Request-Method": "POST"})
report(status == 200 and lower(hdr).get("access-control-allow-origin") == ORIGIN,
       "CORS allows your frontend address",
       f"Got status {status}. Check allow_origins / allow_origin_regex in main.py "
       "and that it was deployed.")

status, hdr, _ = request("/api/analyze", "OPTIONS",
                         {"Origin": BAD_ORIGIN, "Access-Control-Request-Method": "POST"})
report("access-control-allow-origin" not in lower(hdr), "CORS still blocks unknown sites",
       "Too open: any website could call your API.")

print("\nSending a tiny test image through the AI step (can take a while)...")
body_bytes, ctype = multipart("file", "test.png", make_png(), "image/png")
status, hdr, body = request("/api/analyze", "POST",
                            {"Content-Type": ctype, "Origin": ORIGIN}, body_bytes)
detail = ""
try:
    detail = json.loads(body).get("detail", "")
except Exception:
    pass

hints = {
    502: "The route works but the Gemini call failed. Open Render Logs and read the last two "
         "lines of the traceback (model name, quota, or key).",
    503: "GEMINI_API_KEY is missing in Render's Environment tab.",
    404: "Wrong path, or Render is running an old version.",
    422: "The server rejected the upload format.",
}
report(status == 200, "analysis works end to end",
       hints.get(status, f"Status {status}: {detail or body[:150]!r}"))
if status == 200:
    report(lower(hdr).get("access-control-allow-origin") == ORIGIN,
           "browser would be allowed to read the reply",
           "Reply is missing the CORS header.")

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
