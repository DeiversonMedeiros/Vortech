# -*- coding: utf-8 -*-
"""Lê .msg (Outlook) ou .eml do e-mail de acionamento."""
from __future__ import annotations

import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any


def _fmt_data(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.strftime("%Y-%m-%d")
    texto = str(valor).strip()
    if not texto:
        return ""
    # ISO / extract_msg: 2026-10-28 14:32:01+00:00
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", texto)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})", texto)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    try:
        from email.utils import parsedate_to_datetime

        return parsedate_to_datetime(texto).strftime("%Y-%m-%d")
    except Exception:
        return ""

def _meta_vazio() -> dict[str, Any]:
    return {
        "assunto": "",
        "remetente": "",
        "data": "",
        "data_bruta": "",
        "corpo_resumo": "",
    }


def ler_eml(blob: bytes, nome: str = "email.eml") -> dict[str, Any]:
    """Extrai assunto, remetente, data e trecho do corpo do .eml (RFC 822)."""
    from email import policy
    from email.parser import BytesParser

    msg = BytesParser(policy=policy.default).parsebytes(blob)
    assunto = str(msg.get("Subject") or "").strip()
    remetente = str(msg.get("From") or "").strip()
    data_bruta = msg.get("Date")
    data = _fmt_data(data_bruta)
    corpo = ""
    try:
        body = msg.get_body(preferencelist=("plain", "html"))
        if body is not None:
            corpo = str(body.get_content() or "").strip()
    except Exception:
        corpo = ""
    return {
        "assunto": assunto,
        "remetente": remetente,
        "data": data,
        "data_bruta": str(data_bruta) if data_bruta is not None else "",
        "corpo_resumo": " ".join(corpo.split())[:400],
    }


def ler_email(blob: bytes, nome: str = "email.msg") -> dict[str, Any]:
    """Despacha .eml ou .msg. .eml sem parse ainda devolve meta vazia."""
    sufixo = Path(nome or "").suffix.lower()
    if sufixo == ".eml":
        try:
            return ler_eml(blob, nome)
        except Exception:
            return _meta_vazio()
    return ler_msg(blob, nome)


def ler_msg(blob: bytes, nome: str = "email.msg") -> dict[str, Any]:
    """Extrai assunto, remetente, data e trecho do corpo do .msg."""
    import extract_msg

    suffix = Path(nome).suffix.lower() or ".msg"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(blob)
        path = Path(tmp.name)
    try:
        msg = extract_msg.Message(str(path))
        try:
            assunto = (msg.subject or "").strip()
            remetente = (msg.sender or "").strip()
            data_bruta = msg.date
            corpo = (msg.body or "").strip()
            data = _fmt_data(data_bruta)
            return {
                "assunto": assunto,
                "remetente": remetente,
                "data": data,
                "data_bruta": str(data_bruta) if data_bruta is not None else "",
                "corpo_resumo": " ".join(corpo.split())[:400],
            }
        finally:
            try:
                msg.close()
            except Exception:
                pass
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def montar_obs_email(meta: dict[str, Any]) -> str:
    partes = ["[E-mail Acionamento]"]
    if meta.get("assunto"):
        partes.append(f"Assunto: {meta['assunto']}")
    if meta.get("remetente"):
        partes.append(f"De: {meta['remetente']}")
    if meta.get("data"):
        from datas import iso_para_br

        partes.append(f"Data: {iso_para_br(meta['data'])}")
    return " | ".join(partes)
