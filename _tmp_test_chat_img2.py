import requests

s = requests.Session()
s.get("http://127.0.0.1:5057/login")
r = s.post(
    "http://127.0.0.1:5057/login",
    data={"login": "adm", "senha": "adm@1111"},
    allow_redirects=True,
)
print("login", r.status_code, r.url)

png = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)
r2 = s.post(
    "http://127.0.0.1:5057/api/chat",
    data={"texto": "(teste imagem)", "para": "todos"},
    files={"imagem": ("teste.png", png, "image/png")},
)
print("chat", r2.status_code, r2.text)
