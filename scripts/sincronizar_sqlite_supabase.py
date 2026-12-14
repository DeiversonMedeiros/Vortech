# -*- coding: utf-8 -*-
"""Sincroniza um SQLite local para o Supabase sem apagar o remoto.

- Insere linhas que existem no SQLite e ainda não estão no Postgres (por PK).
- Não remove nada do Supabase.
- Não sobrescreve linhas já existentes.
"""
from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config_ambiente

RAIZ = Path(__file__).resolve().parents[1]

# ordem: pais antes dos filhos
TABELAS = (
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
    "recado",
    "recado_visto",
    "chat_conversa",
    "chat_mensagem",
)

PK = {
    "sites": ("id",),
    "usuarios": ("id",),
    "etapas": ("id",),
    "documentos": ("id",),
    "doc_ok": ("site_id", "tipo"),
    "meta": ("chave",),
    "imports": ("id",),
    "aviso_visto": ("usuario_id", "aviso_id"),
    "financeiro_locacao": ("site_id",),
    "financeiro_entrantes": ("id",),
    "financeiro_faturamentos": ("id",),
    "financeiro_comprovantes": ("id",),
    "recado": ("id",),
    "recado_visto": ("recado_id", "usuario_id"),
    "chat_conversa": ("id",),
    "chat_mensagem": ("id",),
}


def _colunas(origem: sqlite3.Connection, destino, tabela: str) -> list[str]:
    cols_o = [r[1] for r in origem.execute(f"PRAGMA table_info({tabela})")]
    with destino.cursor() as cur:
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema='public' AND table_name=%s
            ORDER BY ordinal_position
            """,
            (tabela,),
        )
        cols_d = [r[0] for r in cur.fetchall()]
    return [c for c in cols_o if c in cols_d]


def _existe_tabela(destino, tabela: str) -> bool:
    with destino.cursor() as cur:
        cur.execute(
            """
            SELECT 1 FROM information_schema.tables
            WHERE table_schema='public' AND table_name=%s
            """,
            (tabela,),
        )
        return bool(cur.fetchone())


def sincronizar(sqlite_path: Path) -> None:
    config_ambiente._ENV_CARREGADO = False
    config_ambiente.carregar_env_local(sobrescrever=True)
    url = (os.environ.get("SUPABASE_DB_URL") or "").strip().strip('"').strip("'")
    if not url:
        raise SystemExit("Defina SUPABASE_DB_URL no .env.local")
    if "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    if not sqlite_path.is_file():
        raise SystemExit(f"SQLite não encontrado: {sqlite_path}")

    origem = sqlite3.connect(sqlite_path)
    origem.row_factory = sqlite3.Row
    with psycopg.connect(
        url, prepare_threshold=None, autocommit=False, connect_timeout=20
    ) as destino:
        with destino.cursor() as cur:
            cur.execute("SELECT set_config('app.modo', 'sistema', false)")

        for tabela in TABELAS:
            if not _existe_tabela(destino, tabela):
                print(f"{tabela}: tabela ausente no Supabase (rode a migration)")
                continue
            cols = _colunas(origem, destino, tabela)
            if not cols:
                print(f"{tabela}: sem colunas em comum")
                continue
            pks = [c for c in PK.get(tabela, ()) if c in cols]
            if not pks:
                print(f"{tabela}: sem PK conhecida, pulado")
                continue
            linhas = origem.execute(
                f"SELECT {', '.join(cols)} FROM {tabela}"
            ).fetchall()
            if not linhas:
                print(f"{tabela}: 0 origem")
                continue

            marcas = ", ".join(["%s"] * len(cols))
            nomes = ", ".join(cols)
            conflito = ", ".join(pks)
            sql = (
                f"INSERT INTO {tabela} ({nomes}) VALUES ({marcas}) "
                f"ON CONFLICT ({conflito}) DO NOTHING"
            )
            valores = [tuple(row[c] for c in cols) for row in linhas]
            with destino.cursor() as cur:
                cur.executemany(sql, valores)
                # rowcount no executemany pode ser -1; confere pelo total remoto
                cur.execute(f"SELECT count(*) FROM {tabela}")
                total_remoto = int(cur.fetchone()[0])
            print(f"{tabela}: origem={len(linhas)} remoto_agora={total_remoto}")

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
                "recado",
                "chat_conversa",
                "chat_mensagem",
            ):
                if not _existe_tabela(destino, tabela):
                    continue
                cur.execute(
                    """
                    SELECT setval(
                      pg_get_serial_sequence(%s, 'id'),
                      GREATEST(COALESCE((SELECT MAX(id) FROM """
                    + tabela
                    + """), 1), 1)
                    )
                    """,
                    (tabela,),
                )
        destino.commit()
    print("Sincronização concluída (sem apagar remoto).")


if __name__ == "__main__":
    caminho = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(
            r"C:\Users\Vinicius\Downloads\Vortech-Sites-V02 (1)\Vortech-Sites\data\vortech.db"
        )
    )
    sincronizar(caminho)
