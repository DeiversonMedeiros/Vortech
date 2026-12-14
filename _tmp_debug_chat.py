"""Debug: what Flask sees on multipart chat."""
from pathlib import Path
import sys

# Import app and use test client
sys.path.insert(0, str(Path(__file__).resolve().parent))
import app as flask_app
import banco

client = flask_app.app.test_client()

# login
with client.session_transaction() as sess:
    # find adm id
    pass

png = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)

# Login via form
r = client.post("/login", data={"login": "adm", "senha": "adm@1111"}, follow_redirects=True)
print("login", r.status_code, r.request.path if hasattr(r, "request") else "")

from io import BytesIO
data = {
    "texto": "",
    "para": "todos",
    "imagem": (BytesIO(png), "t.png", "image/png"),
}
r2 = client.post(
    "/api/chat",
    data=data,
    content_type="multipart/form-data",
)
print("chat status", r2.status_code)
print("chat body", r2.get_data(as_text=True)[:500])
