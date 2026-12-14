# -*- coding: utf-8 -*-
"""Caminho da pasta de rede (pode ser renomeada)."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARQUIVO = ROOT / "data" / "pasta_rede.txt"
DESTINO_PADRAO = Path(r"Z:\VORTECH\Sistema Vortech (Acesso Restrito)")


def destino_rede() -> Path:
    if ARQUIVO.is_file():
        linha = ""
        for raw in ARQUIVO.read_text(encoding="utf-8").splitlines():
            texto = raw.strip()
            if texto and not texto.startswith("#"):
                linha = texto
                break
        if linha:
            return Path(linha)
    return DESTINO_PADRAO
