# -*- coding: utf-8 -*-
"""Gera Site Book (ZIP) com checklist + anexos do site."""
from __future__ import annotations

import json
import re
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

import banco
from datas import iso_para_br
from versao import VERSAO

ROOT = Path(__file__).resolve().parent
SAIDA = ROOT / "saida" / "site-books"


def _pasta_site_book() -> Path:
    """Pasta em que o ZIP pode nascer.

    Na rede, saida\\ é só leitura para os colaboradores (errno 13).
    Quem não grava lá usa a pasta Temp do próprio Windows.
    """
    reserva = Path(tempfile.gettempdir()) / "Vortech-Sites" / "site-books"
    for pasta in (SAIDA, reserva):
        try:
            pasta.mkdir(parents=True, exist_ok=True)
            teste = pasta / "._escrita.tmp"
            teste.write_bytes(b"ok")
            try:
                teste.unlink()
            except OSError:
                pass
            return pasta
        except OSError:
            continue
    reserva.mkdir(parents=True, exist_ok=True)
    return reserva


def _parte_nome_zip(valor: object, fallback: str = "") -> str:
    """Remove caracteres que não podem compor nomes de arquivo no Windows."""
    texto = str(valor or "").strip()
    texto = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", texto)
    texto = texto.rstrip(" .")
    return texto or fallback


def _nome_curto_tipo(tipo: object) -> str:
    """Usa a key curta de TIPOS_DOCUMENTO como nome estável do documento."""
    codigo = str(tipo or "").strip()
    conhecido = next(
        (item["codigo"] for item in banco.TIPOS_DOCUMENTO if item["codigo"] == codigo),
        codigo,
    )
    nome = re.sub(r"[^0-9A-Za-zÀ-ÿ_-]+", "_", conhecido).strip("_-")
    return nome.upper() or "DOCUMENTO"


def gerar_site_book(site_id: int) -> Path:
    site = banco.get_site(site_id)
    if not site:
        raise ValueError("Site não encontrado.")
    pasta = _pasta_site_book()
    end_id = _parte_nome_zip(site.get("end_id_vortech"), f"SITE-{site_id}")
    id_tim = _parte_nome_zip(site.get("id_tim"))
    # Sem ID TIM, evita underscore solto no fim do nome.
    nome_zip = f"{end_id}_{id_tim}.ZIP" if id_tim else f"{end_id}.ZIP"
    dest = pasta / nome_zip

    checklist = site.get("checklist") or banco.checklist_site(site_id)
    resumo = {
        "versao_sistema": VERSAO,
        "gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "site": {
            **{
                k: site.get(k)
                for k in (
                    "end_id_vortech",
                    "id_tim",
                    "end_id_tim",
                    "oc",
                    "projeto",
                    "uf",
                    "municipio",
                    "status_geral",
                    "status_detalhado",
                    "focal",
                    "observacao",
                )
            },
            "acionamento": iso_para_br(site.get("acionamento")),
        },
        "checklist": [
            {
                "codigo": c["codigo"],
                "nome": c["nome"],
                "grupo": c["grupo"],
                "status": c["status"],
                "ok_manual": bool(c.get("ok_manual")),
                "qtd": c["qtd"],
            }
            for c in checklist
        ],
        "pendentes": [
            " ".join(str(c["nome"] or "").split())
            for c in checklist
            if (
                c["status"] == "PENDENTE"
                and c["codigo"] not in banco.TIPOS_OPCIONAIS
                and c["codigo"] not in banco.TIPOS_FORA_PERCENTUAL
            )
        ],
    }

    sufixo_site = f"{end_id}_{id_tim}" if id_tim else end_id
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            f"{end_id}/CHECKLIST_JSON_{sufixo_site}.json",
            json.dumps(resumo, ensure_ascii=False, indent=2),
        )
        linhas = ["Site Book — " + end_id, ""]
        for c in checklist:
            nome_plano = " ".join(str(c.get("nome") or "").split())
            linhas.append(f"[{c['status']}] {c['grupo']} / {nome_plano} ({c['qtd']} arquivo(s))")
        if resumo["pendentes"]:
            linhas.append("")
            linhas.append("PENDÊNCIAS:")
            for p in resumo["pendentes"]:
                linhas.append(f" - {p}")
        zf.writestr(
            f"{end_id}/CHECKLIST_TXT_{sufixo_site}.txt",
            "\n".join(linhas),
        )
        docs_por_tipo: dict[str, list[tuple[dict, Path]]] = {}
        for doc in site.get("documentos") or []:
            src = banco.arquivo_no_disco(str(doc.get("caminho") or ""))
            if src is not None and src.is_file():
                docs_por_tipo.setdefault(str(doc.get("tipo") or ""), []).append((doc, src))

        for tipo, anexos in docs_por_tipo.items():
            nome_tipo = _nome_curto_tipo(tipo)
            varios = len(anexos) > 1
            for indice, (doc, src) in enumerate(anexos, start=1):
                numero = str(indice) if varios else ""
                extensao = "".join(Path(str(doc.get("nome_arquivo") or "")).suffixes)
                nome_interno = f"{nome_tipo}{numero}_{sufixo_site}{extensao}"
                zf.write(src, arcname=f"{end_id}/documentos/{nome_interno}")
    return dest
