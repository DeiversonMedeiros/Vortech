# -*- coding: utf-8 -*-
"""Confere as variáveis da internet sem imprimir o valor delas."""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

OBRIGATORIAS_INTERNET = (
    "SUPABASE_URL",
    "SUPABASE_PUBLISHABLE_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "SUPABASE_DB_URL",
    "SUPABASE_PROJECT_ID",
    "VORTECH_SECRET",
)

_RAIZ = Path(__file__).resolve().parent
_ENV_CARREGADO = False


def carregar_env_local(*, sobrescrever: bool = False) -> Path | None:
    """Lê `.env.local` (e, se existir, `.env`) sem imprimir valores."""
    global _ENV_CARREGADO
    if _ENV_CARREGADO and not sobrescrever:
        return None
    lido: Path | None = None
    for nome in (".env.local", ".env"):
        arquivo = _RAIZ / nome
        if not arquivo.is_file():
            continue
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            texto = linha.strip()
            if not texto or texto.startswith("#") or "=" not in texto:
                continue
            chave, valor = texto.split("=", 1)
            chave = chave.strip()
            if not chave:
                continue
            valor = valor.strip().strip("'").strip('"')
            if sobrescrever or chave not in os.environ:
                os.environ[chave] = valor
        lido = arquivo
    _ENV_CARREGADO = True
    return lido


carregar_env_local()


def internet_ligada() -> bool:
    if (os.environ.get("VERCEL") or "").strip() == "1":
        return True
    return bool((os.environ.get("SUPABASE_DB_URL") or "").strip())


def validar_internet() -> None:
    if not internet_ligada():
        return
    faltando = [
        nome
        for nome in OBRIGATORIAS_INTERNET
        if not (os.environ.get(nome) or "").strip()
    ]
    if faltando:
        raise RuntimeError(
            "Configuração incompleta para a internet. Faltam: "
            + ", ".join(faltando)
        )
    url = _host(os.environ["SUPABASE_URL"])
    banco = _host(os.environ["SUPABASE_DB_URL"])
    if _endereco_local(url) or _endereco_local(banco):
        raise RuntimeError(
            "SUPABASE_URL e SUPABASE_DB_URL precisam apontar para o Supabase remoto."
        )
    if (
        os.environ["SUPABASE_SERVICE_ROLE_KEY"].strip()
        == os.environ["SUPABASE_PUBLISHABLE_KEY"].strip()
    ):
        raise RuntimeError(
            "SUPABASE_SERVICE_ROLE_KEY não pode ser igual à chave publicável."
        )


def url_publica() -> str:
    app = (os.environ.get("APP_URL") or "").strip().rstrip("/")
    if app:
        return app
    vercel = (os.environ.get("VERCEL_URL") or "").strip()
    if not vercel:
        return ""
    if vercel.startswith(("http://", "https://")):
        return vercel.rstrip("/")
    return "https://" + vercel


def _host(valor: str) -> str:
    texto = (valor or "").strip()
    if "://" not in texto:
        texto = "postgresql://" + texto
    return (urlparse(texto).hostname or "").lower()


def _endereco_local(host: str) -> bool:
    if host in {"localhost", "127.0.0.1"}:
        return True
    if host.startswith(("10.", "192.168.")):
        return True
    partes = host.split(".")
    if len(partes) == 4 and partes[0] == "172":
        try:
            segundo = int(partes[1])
        except ValueError:
            return False
        return 16 <= segundo <= 31
    return False
