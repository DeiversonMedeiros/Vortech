# -*- coding: utf-8 -*-
"""Anexos no Supabase Storage. A chave de serviço fica só no servidor."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

_CACHE = Path("/tmp/vortech-sites")
_TIPOS = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".zip": "application/zip",
    ".msg": "application/vnd.ms-outlook",
    ".eml": "message/rfc822",
}


def ativo() -> bool:
    url = (os.environ.get("SUPABASE_URL") or "").strip()
    chave = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    return bool(url and chave)


def guardar(caminho: str, dados: bytes, *, timeout: int = 180) -> None:
    req = urllib.request.Request(
        _url(caminho),
        data=dados,
        headers={**_cabecalhos(_tipo(caminho)), "x-upsert": "true"},
        method="POST",
    )
    with _abrir(req, timeout) as resp:
        resp.read()


def existe(caminho: str, *, timeout: int = 10) -> bool:
    """True se o objeto já está no bucket privado anexos (sem baixar o arquivo)."""
    seguro = _seguro(caminho)
    if not seguro:
        return False
    headers = {**_cabecalhos(), "Range": "bytes=0-0"}
    req = urllib.request.Request(_url(seguro), headers=headers, method="GET")
    try:
        with _abrir(req, timeout) as resp:
            resp.read(64)
        return True
    except urllib.error.HTTPError as exc:
        corpo = exc.read()[:400]
        if exc.code in {404}:
            return False
        if exc.code in {400, 416} and b"not found" in corpo.lower():
            return False
        if exc.code == 400:
            return False
        raise RuntimeError(
            f"Não consegui verificar o anexo no Supabase (HTTP {exc.code})."
        ) from exc
    except (TimeoutError, urllib.error.URLError) as exc:
        raise TimeoutError(
            f"Timeout ao verificar anexo no Supabase ({timeout}s)."
        ) from exc


def listar_chaves(prefixo: str = "data/docs", *, timeout: int = 30) -> set[str]:
    """Lista chaves existentes no bucket (caminhada por pastas da API)."""
    base = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
    if not base:
        return set()
    endpoint = f"{base}/storage/v1/object/list/anexos"
    encontrados: set[str] = set()
    fila = [str(prefixo or "").replace("\\", "/").strip("/")]

    while fila:
        pref = fila.pop()
        offset = 0
        while True:
            corpo = json.dumps(
                {"prefix": pref, "limit": 1000, "offset": offset}
            ).encode("utf-8")
            req = urllib.request.Request(
                endpoint,
                data=corpo,
                headers={**_cabecalhos("application/json")},
                method="POST",
            )
            with _abrir(req, timeout) as resp:
                itens = json.loads(resp.read().decode("utf-8") or "[]")
            if not isinstance(itens, list) or not itens:
                break
            for it in itens:
                nome = str(it.get("name") or "").strip()
                if not nome:
                    continue
                full = f"{pref}/{nome}" if pref else nome
                meta = it.get("metadata")
                # Pasta: id/metadata nulos na API do Storage.
                if meta is None and it.get("id") is None:
                    fila.append(full)
                else:
                    encontrados.add(full.replace("\\", "/").lstrip("/"))
            if len(itens) < 1000:
                break
            offset += 1000
    return encontrados


def ler(caminho: str) -> bytes | None:
    req = urllib.request.Request(_url(caminho), headers=_cabecalhos(), method="GET")
    try:
        with _abrir(req, 180) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        corpo = exc.read()[:400]
        if exc.code in {404}:
            return None
        if exc.code == 400 and b"not found" in corpo.lower():
            return None
        raise RuntimeError(
            f"Não consegui ler o anexo no Supabase (HTTP {exc.code})."
        ) from exc


def url_assinada(
    caminho: str, *, segundos: int = 300, baixar: bool = False
) -> str | None:
    """URL temporária do Storage — a Vercel não precisa baixar o binário inteiro."""
    seguro = _seguro(caminho)
    if not seguro:
        return None
    base = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
    path_enc = urllib.parse.quote(seguro, safe="/")
    endpoint = f"{base}/storage/v1/object/sign/anexos/{path_enc}"
    corpo = json.dumps({"expiresIn": int(segundos)}).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=corpo,
        headers={**_cabecalhos("application/json")},
        method="POST",
    )
    try:
        with _abrir(req, 60) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in {404}:
            return None
        raise RuntimeError(
            f"Não consegui assinar o anexo no Supabase (HTTP {exc.code})."
        ) from exc
    signed = str(payload.get("signedURL") or payload.get("signedUrl") or "").strip()
    if not signed:
        return None
    if signed.startswith("http://") or signed.startswith("https://"):
        partes = urllib.parse.urlsplit(signed)
        caminho_enc = urllib.parse.quote(
            urllib.parse.unquote(partes.path), safe="/"
        )
        url = urllib.parse.urlunsplit(
            (partes.scheme, partes.netloc, caminho_enc, partes.query, partes.fragment)
        )
    else:
        bruto = signed if signed.startswith("/") else f"/{signed}"
        if "?" in bruto:
            caminho_bruto, query = bruto.split("?", 1)
        else:
            caminho_bruto, query = bruto, ""
        caminho_enc = urllib.parse.quote(
            urllib.parse.unquote(caminho_bruto), safe="/"
        )
        url = f"{base}/storage/v1{caminho_enc}"
        if query:
            url = f"{url}?{query}"
    if baixar:
        nome = Path(seguro).name
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}download={urllib.parse.quote(nome)}"
    return url


def apagar(caminho: str) -> None:
    req = urllib.request.Request(_url(caminho), headers=_cabecalhos(), method="DELETE")
    try:
        with _abrir(req, 60) as resp:
            resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code in {404, 400}:
            return
        raise RuntimeError("Não consegui apagar o anexo no Supabase.") from exc


def materializar(caminho: str) -> Path | None:
    seguro = _seguro(caminho)
    if not seguro:
        return None
    destino = (_CACHE / seguro).resolve()
    raiz = _CACHE.resolve()
    try:
        destino.relative_to(raiz)
    except ValueError:
        return None
    if destino.is_file() and destino.stat().st_size > 0:
        return destino
    dados = ler(seguro)
    if not dados:
        return None
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(dados)
    return destino


def _seguro(caminho: str) -> str:
    # Vercel/WSGI pode entregar o path ainda percent-encoded (%20).
    texto = urllib.parse.unquote(str(caminho or "")).replace("\\", "/").lstrip("/")
    if not texto or ".." in Path(texto).parts:
        return ""
    try:
        texto.encode("ascii")
    except UnicodeEncodeError as exc:
        raise RuntimeError(
            "Caminho do anexo tem acento ou caractere especial. "
            "Salve de novo ou rode scripts/enviar_anexos_storage.py."
        ) from exc
    return texto


def _url(caminho: str) -> str:
    base = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
    seguro = urllib.parse.quote(_seguro(caminho), safe="/")
    return f"{base}/storage/v1/object/anexos/{seguro}"


def _cabecalhos(content_type: str | None = None) -> dict[str, str]:
    chave = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    if not chave:
        raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY ausente.")
    headers = {
        "Authorization": f"Bearer {chave}",
        "apikey": chave,
    }
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def _tipo(caminho: str) -> str:
    return _TIPOS.get(Path(caminho).suffix.lower(), "application/octet-stream")


def _abrir(req: urllib.request.Request, timeout: int):
    return urllib.request.urlopen(req, timeout=timeout)
