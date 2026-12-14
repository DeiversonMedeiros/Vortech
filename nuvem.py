# -*- coding: utf-8 -*-
"""Base e anexos da cópia na internet (Vercel Blob, loja privada).

No PC e na pasta de rede este módulo não é usado: VERCEL não existe.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://vercel.com/api/blob"
BANCO_PATHNAME = "bases/vortech.db"
_CACHE = Path("/tmp/vortech-sites")


def ativo() -> bool:
    return (os.environ.get("VERCEL") or "").strip() == "1"


def _token() -> str:
    return (os.environ.get("BLOB_READ_WRITE_TOKEN") or "").strip()


def _url(pathname: str) -> str:
    return API + "/?" + urllib.parse.urlencode({"pathname": pathname})


def _loja() -> str:
    token = _token()
    partes = token.split("_")
    if len(partes) < 5 or partes[0] != "vercel":
        raise RuntimeError("A cópia da internet está sem o acesso aos arquivos.")
    return partes[3].lower() + ".private.blob.vercel-storage.com"


def _headers(content_type: str | None = None) -> dict[str, str]:
    token = _token()
    if not token:
        raise RuntimeError("A cópia da internet está sem o acesso aos arquivos.")
    headers = {
        "Authorization": f"Bearer {token}",
        "x-api-version": "13",
        "x-add-random-suffix": "0",
        "x-allow-overwrite": "1",
        "x-vercel-blob-access": "private",
    }
    if content_type:
        headers["x-content-type"] = content_type
    return headers


def _abrir(req: urllib.request.Request, timeout: int = 120):
    return urllib.request.urlopen(req, timeout=timeout)


def guardar(pathname: str, dados: bytes, content_type: str = "application/octet-stream") -> None:
    """Grava ou substitui um arquivo na loja privada."""
    req = urllib.request.Request(
        _url(pathname),
        data=dados,
        headers=_headers(content_type),
        method="PUT",
    )
    with _abrir(req, timeout=180) as resp:
        resp.read()


def ler(pathname: str) -> bytes | None:
    """Devolve o arquivo, ou None se ainda não existe."""
    seguro = urllib.parse.quote(pathname, safe="/")
    url = f"https://{_loja()}/{seguro}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {_token()}"}, method="GET")
    try:
        with _abrir(req, timeout=180) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code in {404, 410}:
            return None
        detalhe = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Não li o arquivo ({exc.code}). {detalhe}") from exc


def cache_local(pathname: str) -> Path | None:
    """Copia o arquivo para a pasta temporária desta instância, se existir na loja."""
    seguro = pathname.replace("\\", "/").lstrip("/")
    if not seguro or ".." in Path(seguro).parts:
        return None
    destino = (_CACHE / seguro).resolve()
    raiz = _CACHE.resolve()
    if not str(destino).startswith(str(raiz)):
        return None
    if destino.is_file() and destino.stat().st_size > 0:
        return destino
    dados = ler(seguro)
    if not dados:
        return None
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(dados)
    return destino


def baixar_banco(destino: Path) -> bool:
    dados = ler(BANCO_PATHNAME)
    if not dados:
        return False
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(dados)
    return True


def enviar_banco(origem: Path) -> None:
    if not origem.is_file():
        return
    guardar(BANCO_PATHNAME, origem.read_bytes(), "application/x-sqlite3")


def listar(prefix: str) -> list[dict]:
    """Lista arquivos da loja. Não inclui senha nem token na resposta usada pelo app."""
    itens: list[dict] = []
    cursor = ""
    while True:
        qs: dict[str, str] = {"prefix": prefix}
        if cursor:
            qs["cursor"] = cursor
        req = urllib.request.Request(
            API + "?" + urllib.parse.urlencode(qs),
            headers=_headers(),
            method="GET",
        )
        with _abrir(req) as resp:
            bruto = json.loads(resp.read().decode("utf-8"))
        itens.extend(bruto.get("blobs") or [])
        if not bruto.get("hasMore") or not bruto.get("cursor") or len(itens) >= 400:
            break
        cursor = str(bruto.get("cursor") or "")
    return itens


def apagar_urls(urls: list[str]) -> None:
    if not urls:
        return
    corpo = json.dumps({"urls": urls}).encode("utf-8")
    req = urllib.request.Request(
        API + "/delete",
        data=corpo,
        headers=_headers("application/json"),
        method="POST",
    )
    with _abrir(req) as resp:
        resp.read()
