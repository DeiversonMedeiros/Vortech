# -*- coding: utf-8 -*-
"""Datas: armazenamento ISO (yyyy-mm-dd), exibição e digitação dd/mm/aaaa."""
from __future__ import annotations

import re
from calendar import monthrange
from datetime import date, datetime
from typing import Any

_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_BR = re.compile(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})")
_BR_ESTRITO = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
MSG_DATA_DIGITADA = "Use a data no formato dd/mm/aaaa"


def parse_data(valor: Any) -> datetime | None:
    """Interpreta ISO, dd/mm/aaaa ou datetime. None se vazio ou não for data."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return datetime(valor.year, valor.month, valor.day)
    if isinstance(valor, date):
        return datetime(valor.year, valor.month, valor.day)
    texto = str(valor).strip()
    if not texto:
        return None
    m = _ISO.match(texto)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = _BR.match(texto)
    if m:
        dia, mes, ano = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if ano < 100:
            ano += 2000
        try:
            return datetime(ano, mes, dia)
        except ValueError:
            return None
    return None


def iso_para_br(valor: Any) -> str:
    """Exibe dd/mm/aaaa. Vazio permanece vazio; texto que não é data permanece."""
    if valor is None:
        return ""
    dt = parse_data(valor)
    if dt is None:
        return str(valor).strip()
    return dt.strftime("%d/%m/%Y")


def data_digitada_para_iso(valor: Any) -> str:
    """Entrada nova da pessoa: vazio ou dd/mm/aaaa. Não aceita texto, N/A nem aaaa-mm-dd."""
    if valor is None:
        return ""
    texto = str(valor).strip()
    if not texto:
        return ""
    m = _BR_ESTRITO.fullmatch(texto)
    if not m:
        raise ValueError(MSG_DATA_DIGITADA)
    dia, mes, ano = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        dt = datetime(ano, mes, dia)
    except ValueError:
        raise ValueError(MSG_DATA_DIGITADA) from None
    return dt.strftime("%Y-%m-%d")


def br_para_iso(valor: Any) -> str:
    """Normaliza para yyyy-mm-dd. Vazio → ''. Valor inválido → ValueError."""
    if valor is None:
        return ""
    if isinstance(valor, (datetime, date)):
        dt = parse_data(valor)
        return dt.strftime("%Y-%m-%d") if dt else ""
    texto = str(valor).strip()
    if not texto:
        return ""
    dt = parse_data(texto)
    if dt is None:
        raise ValueError(f"Data inválida: use dd/mm/aaaa ({texto})")
    return dt.strftime("%Y-%m-%d")


def adicionar_meses(valor: Any, meses: int) -> str:
    """Soma meses a uma data (ISO ou dd/mm/aaaa). Dia estoura para o último do mês."""
    dt = parse_data(valor)
    if dt is None:
        return ""
    try:
        n = int(meses)
    except (TypeError, ValueError):
        return ""
    mes0 = dt.month - 1 + n
    ano = dt.year + mes0 // 12
    mes = mes0 % 12 + 1
    dia = min(dt.day, monthrange(ano, mes)[1])
    return date(ano, mes, dia).strftime("%Y-%m-%d")
