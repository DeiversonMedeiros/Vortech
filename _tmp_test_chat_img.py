import http.cookiejar
import urllib.request
from urllib.parse import urlencode

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
opener.open("http://127.0.0.1:5057/login").read()
data = urlencode({"login": "adm", "senha": "adm@1111"}).encode()
req = urllib.request.Request(
    "http://127.0.0.1:5057/login", data=data, method="POST"
)
req.add_header("Content-Type", "application/x-www-form-urlencoded")
try:
    r = opener.open(req)
    print("login", getattr(r, "status", 200), r.geturl())
except Exception as e:
    print("login err", getattr(e, "code", e))
    if hasattr(e, "read"):
        print(e.read()[:300])

boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
png = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)
parts = [
    f"--{boundary}\r\nContent-Disposition: form-data; name=\"texto\"\r\n\r\n\r\n",
    f"--{boundary}\r\nContent-Disposition: form-data; name=\"para\"\r\n\r\ntodos\r\n",
    (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="imagem"; filename="t.png"\r\n'
        f"Content-Type: image/png\r\n\r\n"
    ),
]
body = "".join(parts).encode() + png + f"\r\n--{boundary}--\r\n".encode()
req2 = urllib.request.Request("http://127.0.0.1:5057/api/chat", data=body, method="POST")
req2.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
try:
    r2 = opener.open(req2)
    print("chat", r2.status, r2.read().decode())
except Exception as e:
    print("chat err", getattr(e, "code", e))
    if hasattr(e, "read"):
        print(e.read().decode())
