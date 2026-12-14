# -*- coding: utf-8 -*-
import os
from pathlib import Path

import pytest

import config_ambiente


def test_local_sem_supabase_nao_exige_variavel(monkeypatch):
    for nome in config_ambiente.OBRIGATORIAS_INTERNET:
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    config_ambiente.validar_internet()


def test_vercel_exige_nomes(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    for nome in config_ambiente.OBRIGATORIAS_INTERNET:
        monkeypatch.delenv(nome, raising=False)
    with pytest.raises(RuntimeError) as exc:
        config_ambiente.validar_internet()
    assert "SUPABASE_URL" in str(exc.value)
    assert "eyJ" not in str(exc.value)


def test_rejeita_localhost(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    for nome in config_ambiente.OBRIGATORIAS_INTERNET:
        monkeypatch.setenv(nome, "valor-de-teste")
    monkeypatch.setenv("SUPABASE_URL", "http://localhost:8000")
    monkeypatch.setenv(
        "SUPABASE_DB_URL",
        "postgresql://usuario:segredo@db.exemplo.supabase.co:5432/postgres",
    )
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "publica")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "servico")
    with pytest.raises(RuntimeError) as exc:
        config_ambiente.validar_internet()
    assert "remoto" in str(exc.value)
    assert "segredo" not in str(exc.value)


def test_frontend_nao_recebe_chave_de_servico():
    raiz = Path(__file__).resolve().parents[1]
    for pasta in ("static", "templates"):
        for arquivo in (raiz / pasta).rglob("*"):
            if not arquivo.is_file():
                continue
            texto = arquivo.read_text(encoding="utf-8", errors="ignore")
            assert "SUPABASE_SERVICE_ROLE_KEY" not in texto
            assert "service_role" not in texto


def test_exemplo_de_env_nao_tem_segredo():
    exemplo = Path(__file__).resolve().parents[1] / ".env.example"
    texto = exemplo.read_text(encoding="utf-8")
    assert "eyJ" not in texto
    assert "sb_secret" not in texto
    assert "SUPABASE_SERVICE_ROLE_KEY=" in texto
    for linha in texto.splitlines():
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        valor = linha.split("=", 1)[1].strip()
        assert "senha-real" not in valor
        assert len(valor) < 90


def test_url_publica_prefere_app_url(monkeypatch):
    monkeypatch.setenv("APP_URL", "https://vortech-sites.vercel.app/")
    monkeypatch.setenv("VERCEL_URL", "preview.vercel.app")
    assert config_ambiente.url_publica() == "https://vortech-sites.vercel.app"


def test_carregar_env_local_preenche_ausentes(tmp_path, monkeypatch):
    arquivo = tmp_path / ".env.local"
    arquivo.write_text("SUPABASE_PROJECT_ID=tjjcjtuabdwnmdfnxfii\n", encoding="utf-8")
    monkeypatch.setattr(config_ambiente, "_RAIZ", tmp_path)
    monkeypatch.setattr(config_ambiente, "_ENV_CARREGADO", False)
    monkeypatch.delenv("SUPABASE_PROJECT_ID", raising=False)
    lido = config_ambiente.carregar_env_local(sobrescrever=True)
    assert lido == arquivo
    assert os.environ["SUPABASE_PROJECT_ID"] == "tjjcjtuabdwnmdfnxfii"
