# -*- coding: utf-8 -*-
"""Copia a base SQLite para o Supabase quando as tabelas remotas ainda estão vazias.

Não imprime senha, hash nem o conteúdo dos arquivos.
Usa SUPABASE_DB_URL do ambiente. Não grava segredo no repositório.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import psycopg

RAIZ = Path(__file__).resolve().parents[1]
SQLITE = RAIZ / "data" / "vortech.db"


def _carregar_env_local() -> None:
    arquivo = RAIZ / ".env.local"
    if not arquivo.is_file():
        return
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip())
ORDEM = (
    "sites",
    "usuarios",
    "etapas",
    "documentos",
    "doc_ok",
    "meta",
    "imports",
    "aviso_visto",
    "financeiro_locacao",
    "financeiro_entrantes",
    "financeiro_faturamentos",
    "financeiro_comprovantes",
)


def main() -> None:
    _carregar_env_local()
    url = (os.environ.get("SUPABASE_DB_URL") or "").strip()
    if not url:
        raise SystemExit("Defina SUPABASE_DB_URL no ambiente. Não cole a senha no chat.")
    if "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    origem = sqlite3.connect(SQLITE)
    origem.row_factory = sqlite3.Row
    with psycopg.connect(url, prepare_threshold=None, autocommit=False) as destino:
        with destino.cursor() as cur:
            cur.execute("SELECT set_config('app.modo', 'sistema', false)")
            cur.execute("SELECT count(*) FROM sites")
            ja_tem = int(cur.fetchone()[0])
        if ja_tem:
            print(f"Supabase já tem {ja_tem} sites. Não copiei de novo.")
            return
        for tabela in ORDEM:
            copiar_tabela(origem, destino, tabela)
        with destino.cursor() as cur:
            for tabela in (
                "sites",
                "etapas",
                "documentos",
                "imports",
                "usuarios",
                "financeiro_entrantes",
                "financeiro_faturamentos",
                "financeiro_comprovantes",
            ):
                cur.execute(
                    "SELECT setval(pg_get_serial_sequence(%s, 'id'), "
                    "GREATEST(COALESCE((SELECT MAX(id) FROM "
                    + tabela
                    + "), 1), 1))",
                    (tabela,),
                )
        destino.commit()
    print("Cópia das tabelas concluída.")


def copiar_tabela(origem: sqlite3.Connection, destino, tabela: str) -> None:
    colunas_origem = [
        linha[1] for linha in origem.execute(f"PRAGMA table_info({tabela})")
    ]
    with destino.cursor() as cur:
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            ORDER BY ordinal_position
            """,
            (tabela,),
        )
        colunas_destino = [linha[0] for linha in cur.fetchall()]
    colunas = [nome for nome in colunas_origem if nome in colunas_destino]
    if not colunas:
        print(f"{tabela}: sem colunas em comum")
        return
    linhas = origem.execute(
        f"SELECT {', '.join(colunas)} FROM {tabela}"
    ).fetchall()
    if not linhas:
        print(f"{tabela}: 0")
        return
    marcas = ", ".join(["%s"] * len(colunas))
    nomes = ", ".join(colunas)
    with destino.cursor() as cur:
        cur.executemany(
            f"INSERT INTO {tabela} ({nomes}) VALUES ({marcas})",
            [tuple(linha) for linha in linhas],
        )
    print(f"{tabela}: {len(linhas)}")


if __name__ == "__main__":
    main()
