# -*- coding: utf-8 -*-
"""Sincroniza binários de public.documentos para o bucket anexos (aditivo, sem status)."""
from __future__ import annotations

import socket
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import armazenamento
import banco

ROOT = Path(__file__).resolve().parent
DOCS_DIR = ROOT / "data" / "docs"
TIMEOUT_HTTP_S = 10
TIMEOUT_STORAGE_S = 10


def _rotulo_tipo(codigo: str) -> str:
    for t in banco.TIPOS_DOCUMENTO:
        if t["codigo"] == codigo:
            return " ".join(str(t["nome"] or "").split())
    return codigo or "—"


def _chave_storage(doc: dict[str, Any]) -> str:
    """Chave definitiva no bucket — mantém data/docs/... do sistema."""
    caminho = str(doc.get("caminho") or "").strip()
    site_id = int(doc["site_id"])
    tipo = str(doc.get("tipo") or "outros").strip() or "outros"
    nome = banco.nome_arquivo_seguro(
        str(doc.get("nome_arquivo") or Path(caminho.replace("\\", "/")).name or "arquivo")
    )
    rel = caminho.replace("\\", "/").lstrip("/")
    if rel.lower().startswith("data/docs/"):
        seguro = banco.caminho_storage_seguro(rel)
        return seguro or f"data/docs/{site_id}/{tipo}/{nome}"
    if rel.lower().startswith("sites/"):
        seguro = banco.caminho_storage_seguro(rel)
        return seguro or f"data/docs/{site_id}/{tipo}/{nome}"
    return f"data/docs/{site_id}/{tipo}/{nome}"


def _parece_url(texto: str) -> bool:
    t = (texto or "").strip().lower()
    return t.startswith("http://") or t.startswith("https://")


def _baixar_url(url: str) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "VortechSites-SyncDocs/1.0"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_HTTP_S) as resp:
        return resp.read()


def _arquivo_local(caminho: str, site_id: int, tipo: str, nome_arquivo: str) -> Path | None:
    texto = unquote(str(caminho or "")).strip().strip('"')
    if not texto:
        return None
    candidatos: list[Path] = []

    bruto = Path(texto)
    if bruto.is_absolute():
        candidatos.append(bruto)
    else:
        candidatos.append((ROOT / texto.replace("\\", "/")).resolve())

    rel = texto.replace("\\", "/").lstrip("/")
    if rel:
        candidatos.append((ROOT / rel).resolve())
        if not rel.lower().startswith("data/"):
            candidatos.append((DOCS_DIR / rel).resolve())

    nome = Path(nome_arquivo or bruto.name or "").name
    if nome:
        candidatos.append((DOCS_DIR / str(site_id) / str(tipo) / nome).resolve())
        candidatos.append((DOCS_DIR / nome).resolve())

    vistos: set[str] = set()
    for cand in candidatos:
        chave = str(cand)
        if chave in vistos:
            continue
        vistos.add(chave)
        try:
            if cand.is_file() and cand.stat().st_size > 0:
                return cand
        except OSError:
            continue

    pasta = DOCS_DIR / str(site_id) / str(tipo)
    if pasta.is_dir() and nome:
        alvo = banco.nome_arquivo_seguro(nome).casefold()
        for arq in pasta.iterdir():
            if not arq.is_file():
                continue
            if banco.nome_arquivo_seguro(arq.name).casefold() == alvo:
                return arq
    return None


def _ler_origem(doc: dict[str, Any]) -> tuple[bytes | None, str | None]:
    caminho = str(doc.get("caminho") or "").strip()
    if _parece_url(caminho):
        try:
            return _baixar_url(caminho), None
        except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
            return None, f"Falha ao baixar URL (timeout {TIMEOUT_HTTP_S}s): {exc}"
        except Exception as exc:  # noqa: BLE001 — relatório de lote
            return None, f"Falha ao baixar URL: {exc}"

    local = _arquivo_local(
        caminho,
        int(doc["site_id"]),
        str(doc.get("tipo") or ""),
        str(doc.get("nome_arquivo") or ""),
    )
    if local is None:
        return None, "Arquivo não encontrado no caminho local"
    try:
        return local.read_bytes(), None
    except OSError as exc:
        return None, f"Não foi possível ler o arquivo local: {exc}"


def listar_documentos_sync(
    *, clientes: set[str] | None = None
) -> list[dict[str, Any]]:
    filtro = banco.clausula_clientes(clientes, "s.projeto")
    with banco.connect(leitura=True) as con:
        rows = con.execute(
            f"""
            SELECT d.id, d.site_id, d.tipo, d.nome_arquivo, d.caminho, d.tamanho,
                   s.end_id_vortech, s.projeto, s.municipio
            FROM documentos d
            JOIN sites s ON s.id = d.site_id
            WHERE d.caminho IS NOT NULL AND trim(d.caminho) <> ''
            {filtro}
            ORDER BY s.end_id_vortech COLLATE NOCASE, d.tipo, d.id
            """
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["tipo_nome"] = _rotulo_tipo(str(item.get("tipo") or ""))
        item["chave_storage"] = _chave_storage(item)
        out.append(item)
    return out


def _item_publico(d: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(d["id"]),
        "site_id": int(d["site_id"]),
        "end_id_vortech": d.get("end_id_vortech") or "",
        "projeto": d.get("projeto") or "",
        "tipo": d.get("tipo") or "",
        "tipo_nome": d.get("tipo_nome") or "",
        "nome_arquivo": d.get("nome_arquivo") or "",
        "caminho": d.get("caminho") or "",
        "chave_storage": d.get("chave_storage") or "",
        "tamanho": d.get("tamanho"),
    }


def levantar_pendentes(
    *, clientes: set[str] | None = None, max_workers: int = 8
) -> dict[str, Any]:
    del max_workers  # compat: levantamento usa listagem em lote do Storage
    if not armazenamento.ativo():
        raise RuntimeError(
            "Supabase Storage não configurado (SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY)."
        )
    todos = listar_documentos_sync(clientes=clientes)
    try:
        no_storage = armazenamento.listar_chaves("data/docs", timeout=TIMEOUT_STORAGE_S)
        no_storage |= armazenamento.listar_chaves("sites", timeout=TIMEOUT_STORAGE_S)
    except Exception as exc:
        raise RuntimeError(f"Não consegui listar o Storage: {exc}") from exc

    pendentes: list[dict[str, Any]] = []
    for doc in todos:
        chave = str(doc.get("chave_storage") or "").replace("\\", "/").lstrip("/")
        if chave and chave in no_storage:
            continue
        pendentes.append(doc)
    pendentes.sort(
        key=lambda d: (
            str(d.get("end_id_vortech") or "").casefold(),
            str(d.get("tipo") or ""),
            int(d["id"]),
        )
    )
    sites = {int(d["site_id"]) for d in pendentes}
    return {
        "total_documentos": len(todos),
        "pendentes": len(pendentes),
        "sites": len(sites),
        "itens": [_item_publico(d) for d in pendentes],
    }


def _normalizar_item_lote(bruto: dict[str, Any]) -> dict[str, Any] | None:
    try:
        doc_id = int(bruto.get("id"))
        site_id = int(bruto.get("site_id"))
    except (TypeError, ValueError):
        return None
    caminho = str(bruto.get("caminho") or "").strip()
    tipo = str(bruto.get("tipo") or "").strip()
    nome = str(bruto.get("nome_arquivo") or Path(caminho.replace("\\", "/")).name or "")
    item = {
        "id": doc_id,
        "site_id": site_id,
        "end_id_vortech": str(bruto.get("end_id_vortech") or ""),
        "projeto": str(bruto.get("projeto") or ""),
        "tipo": tipo,
        "tipo_nome": str(bruto.get("tipo_nome") or _rotulo_tipo(tipo)),
        "nome_arquivo": nome,
        "caminho": caminho,
        "tamanho": bruto.get("tamanho"),
    }
    chave = str(bruto.get("chave_storage") or "").strip()
    item["chave_storage"] = chave or _chave_storage(item)
    return item


def processar_um(item: dict[str, Any]) -> dict[str, Any]:
    """Processa 1 documento. Nunca altera doc_ok / status dos painéis."""
    caminho_orig = str(item.get("caminho") or "")
    chave = str(item.get("chave_storage") or "")
    base = {
        "id": int(item["id"]),
        "end_id_vortech": item.get("end_id_vortech") or "",
        "tipo_nome": item.get("tipo_nome") or item.get("tipo") or "",
        "nome_arquivo": item.get("nome_arquivo") or Path(caminho_orig).name,
        "caminho": caminho_orig,
    }
    try:
        blob, erro = _ler_origem(item)
        if blob is None:
            return {
                **base,
                "resultado": "falha",
                "motivo": erro or "Arquivo não encontrado no caminho local",
            }

        armazenamento.guardar(chave, blob, timeout=TIMEOUT_STORAGE_S)
        # Aditivo: só alinha caminho/tamanho deste registro; nunca mexe em doc_ok.
        if chave != caminho_orig or item.get("tamanho") != len(blob):
            banco.atualizar_caminho_documento_sem_status(int(item["id"]), chave, len(blob))
        return {**base, "resultado": "ok", "motivo": ""}
    except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
        return {
            **base,
            "resultado": "falha",
            "motivo": f"Timeout/rede ao armazenar ({TIMEOUT_STORAGE_S}s): {exc}",
        }
    except Exception as exc:  # noqa: BLE001 — relatório de lote
        return {**base, "resultado": "falha", "motivo": f"Erro ao armazenar: {exc}"}


def _ids_permitidos_lote(
    ids: list[int], *, clientes: set[str] | None = None
) -> set[int]:
    if not ids:
        return set()
    filtro = banco.clausula_clientes(clientes, "s.projeto")
    placeholders = ",".join("?" for _ in ids)
    with banco.connect(leitura=True) as con:
        rows = con.execute(
            f"""
            SELECT d.id
            FROM documentos d
            JOIN sites s ON s.id = d.site_id
            WHERE d.id IN ({placeholders})
            {filtro}
            """,
            tuple(ids),
        ).fetchall()
    return {int(r["id"]) for r in rows}


def processar_lote(
    itens_brutos: list[dict[str, Any]],
    *,
    clientes: set[str] | None = None,
) -> dict[str, Any]:
    """Processa um mini-lote (3–5 itens). Resposta JSON imediata para o frontend."""
    if not armazenamento.ativo():
        raise RuntimeError(
            "Supabase Storage não configurado (SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY)."
        )
    if not itens_brutos:
        return {"sucesso": 0, "falhas": 0, "resultados": [], "erros": []}

    normalizados: list[dict[str, Any]] = []
    for bruto in itens_brutos:
        item = _normalizar_item_lote(bruto if isinstance(bruto, dict) else {})
        if item is not None:
            normalizados.append(item)

    permitidos = _ids_permitidos_lote(
        [int(i["id"]) for i in normalizados], clientes=clientes
    )

    resultados: list[dict[str, Any]] = []
    erros: list[dict[str, Any]] = []
    sucesso = 0
    falhas = 0

    for item in normalizados:
        if int(item["id"]) not in permitidos:
            falhas += 1
            erro = {
                "end_id_vortech": item.get("end_id_vortech") or "",
                "tipo_nome": item.get("tipo_nome") or "",
                "nome_arquivo": item.get("nome_arquivo") or "",
                "caminho": item.get("caminho") or "",
                "motivo": "Documento fora do escopo permitido deste usuário.",
            }
            erros.append(erro)
            resultados.append({**erro, "id": int(item["id"]), "resultado": "falha"})
            continue

        out = processar_um(item)
        resultados.append(out)
        if out.get("resultado") == "ok":
            sucesso += 1
        else:
            falhas += 1
            erros.append(
                {
                    "end_id_vortech": out.get("end_id_vortech") or "",
                    "tipo_nome": out.get("tipo_nome") or "",
                    "nome_arquivo": out.get("nome_arquivo") or "",
                    "caminho": out.get("caminho") or "",
                    "motivo": out.get("motivo") or "Falha",
                }
            )

    return {
        "sucesso": sucesso,
        "falhas": falhas,
        "resultados": resultados,
        "erros": erros,
    }
