# -*- coding: utf-8 -*-
"""Ponte rede ↔ internet.

A base viva da empresa continua sendo o arquivo na pasta de rede.
Este módulo nunca troca esse arquivo por uma cópia.
A internet manda cada alteração (uma linha). A rede aplica essa linha.
Depois a rede envia uma foto da base já atualizada para a nuvem.
O OneDrive não entra nesse caminho.
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
import time
import uuid
from pathlib import Path

FILA_PREFIX = "bases/fila/"
TOKEN_NOME = "nuvem_token.txt"

# Só estas tabelas. Chave primária fixa — o evento não escolhe a tabela.
TABELAS: dict[str, tuple[str, ...]] = {
    "sites": ("id",),
    "etapas": ("id",),
    "documentos": ("id",),
    "doc_ok": ("site_id", "tipo"),
    "meta": ("chave",),
    "imports": ("id",),
    "usuarios": ("id",),
    "financeiro_locacao": ("site_id",),
    "financeiro_entrantes": ("id",),
    "financeiro_faturamentos": ("id",),
    "financeiro_comprovantes": ("id",),
}

_lock = threading.Lock()
_thread: threading.Thread | None = None
_parar = False
_pedido = threading.Event()
_ultimo_mtime = 0.0
_ja_subiu = False


def _q(nome: str) -> str:
    return '"' + str(nome).replace('"', '""') + '"'


def garantir_token() -> bool:
    """Lê o acesso da loja sem imprimir o valor."""
    if (os.environ.get("BLOB_READ_WRITE_TOKEN") or "").strip():
        return True
    caminho = Path(__file__).resolve().parent / "data" / TOKEN_NOME
    if not caminho.is_file():
        return False
    try:
        texto = caminho.read_text(encoding="utf-8").strip()
    except OSError:
        return False
    if not texto:
        return False
    os.environ["BLOB_READ_WRITE_TOKEN"] = texto
    return True


def base_da_rede(db_path: Path) -> bool:
    try:
        from pasta_rede import destino_rede
    except Exception:
        return False
    vivo = destino_rede() / "data" / "vortech.db"
    try:
        return Path(db_path).resolve() == vivo.resolve() and vivo.is_file()
    except OSError:
        return False


def _colunas(con: sqlite3.Connection, tabela: str) -> list[str]:
    return [str(row[1]) for row in con.execute(f"PRAGMA table_info({_q(tabela)})")]


def _json_obj(prefixo: str, colunas: list[str]) -> str:
    partes: list[str] = []
    for coluna in colunas:
        partes.append("'" + coluna.replace("'", "''") + "'")
        partes.append(f"{prefixo}.{_q(coluna)}")
    return "json_object(" + ", ".join(partes) + ")"


def _pk_json(prefixo: str, chaves: tuple[str, ...]) -> str:
    return _json_obj(prefixo, list(chaves))


def instalar_gatilhos(con: sqlite3.Connection) -> None:
    """Só na cópia da internet. A base da rede não ganha estes gatilhos."""
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS ponte_cfg (
          chave TEXT PRIMARY KEY,
          valor TEXT
        )
        """
    )
    con.execute(
        "INSERT OR IGNORE INTO ponte_cfg (chave, valor) VALUES ('pausa', '0')"
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS ponte_fila (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          tabela TEXT NOT NULL,
          op TEXT NOT NULL,
          pk_json TEXT NOT NULL,
          old_json TEXT,
          row_json TEXT,
          criado TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
        )
        """
    )
    when = "IFNULL((SELECT valor FROM ponte_cfg WHERE chave='pausa'), '0') != '1'"
    for tabela, chaves in TABELAS.items():
        colunas = _colunas(con, tabela)
        if not colunas or any(chave not in colunas for chave in chaves):
            continue
        novo = _json_obj("NEW", colunas)
        antigo = _json_obj("OLD", colunas)
        pk_new = _pk_json("NEW", chaves)
        pk_old = _pk_json("OLD", chaves)
        for sufixo in ("ai", "au", "ad"):
            con.execute(f"DROP TRIGGER IF EXISTS ponte_{sufixo}_{tabela}")
        con.execute(
            f"""
            CREATE TRIGGER ponte_ai_{tabela}
            AFTER INSERT ON {_q(tabela)}
            WHEN {when}
            BEGIN
              INSERT INTO ponte_fila (tabela, op, pk_json, old_json, row_json)
              VALUES ('{tabela}', 'I', {pk_new}, NULL, {novo});
            END
            """
        )
        con.execute(
            f"""
            CREATE TRIGGER ponte_au_{tabela}
            AFTER UPDATE ON {_q(tabela)}
            WHEN {when}
            BEGIN
              INSERT INTO ponte_fila (tabela, op, pk_json, old_json, row_json)
              VALUES ('{tabela}', 'U', {pk_new}, {antigo}, {novo});
            END
            """
        )
        con.execute(
            f"""
            CREATE TRIGGER ponte_ad_{tabela}
            AFTER DELETE ON {_q(tabela)}
            WHEN {when}
            BEGIN
              INSERT INTO ponte_fila (tabela, op, pk_json, old_json, row_json)
              VALUES ('{tabela}', 'D', {pk_old}, {antigo}, NULL);
            END
            """
        )
    con.commit()


def _pausar(con: sqlite3.Connection, pausa: bool) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS ponte_cfg (
          chave TEXT PRIMARY KEY,
          valor TEXT
        )
        """
    )
    con.execute(
        """
        INSERT INTO ponte_cfg (chave, valor) VALUES ('pausa', ?)
        ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor
        """,
        ("1" if pausa else "0",),
    )


def _norm(valor: object) -> str:
    if valor is None:
        return ""
    return str(valor)


def _linha_atual(
    con: sqlite3.Connection, tabela: str, chaves: tuple[str, ...], pk: dict
) -> dict | None:
    where = " AND ".join(f"{_q(chave)}=?" for chave in chaves)
    row = con.execute(
        f"SELECT * FROM {_q(tabela)} WHERE {where}",
        [pk.get(chave) for chave in chaves],
    ).fetchone()
    if row is None:
        return None
    return {chave: row[chave] for chave in row.keys()}


def _bate(atual: dict, antigo: dict) -> bool:
    if not antigo:
        return False
    for chave, valor in antigo.items():
        if chave not in atual:
            continue
        if _norm(atual.get(chave)) != _norm(valor):
            return False
    return True


def _aplicar_um(con: sqlite3.Connection, evento: dict) -> str:
    tabela = str(evento.get("tabela") or "")
    chaves = TABELAS.get(tabela)
    if not chaves:
        return "ignorado"
    op = str(evento.get("op") or "")
    pk = evento.get("pk") if isinstance(evento.get("pk"), dict) else {}
    if any(chave not in pk or pk.get(chave) in (None, "") for chave in chaves):
        return "ignorado"
    colunas = set(_colunas(con, tabela))
    if any(chave not in colunas for chave in chaves):
        return "ignorado"
    atual = _linha_atual(con, tabela, chaves, pk)
    antigo = evento.get("old") if isinstance(evento.get("old"), dict) else {}
    novo = evento.get("new") if isinstance(evento.get("new"), dict) else {}
    if op == "I":
        if atual is not None:
            return "rede"
        campos = [c for c in novo.keys() if c in colunas]
        if not campos:
            return "ignorado"
        marcas = ", ".join("?" for _ in campos)
        nomes = ", ".join(_q(c) for c in campos)
        con.execute(
            f"INSERT INTO {_q(tabela)} ({nomes}) VALUES ({marcas})",
            [novo.get(c) for c in campos],
        )
        return "aplicado"
    if op == "D":
        if atual is None:
            return "aplicado"
        if antigo and not _bate(atual, antigo):
            return "rede"
        where = " AND ".join(f"{_q(chave)}=?" for chave in chaves)
        con.execute(
            f"DELETE FROM {_q(tabela)} WHERE {where}",
            [pk.get(chave) for chave in chaves],
        )
        return "aplicado"
    if op == "U":
        if atual is None or not novo:
            return "rede"
        if antigo and not _bate(atual, antigo):
            return "rede"
        campos = [c for c in novo.keys() if c in colunas and c not in chaves]
        if not campos:
            return "aplicado"
        sets = ", ".join(f"{_q(c)}=?" for c in campos)
        where = " AND ".join(f"{_q(chave)}=?" for chave in chaves)
        con.execute(
            f"UPDATE {_q(tabela)} SET {sets} WHERE {where}",
            [novo.get(c) for c in campos] + [pk.get(chave) for chave in chaves],
        )
        return "aplicado"
    return "ignorado"


def _pausa_se_houver(con: sqlite3.Connection) -> bool:
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ponte_cfg'"
    ).fetchone()
    return bool(row)


def aplicar_eventos(db_path: Path, eventos: list[dict]) -> int:
    if not eventos:
        return 0
    con = sqlite3.connect(str(db_path), timeout=60)
    con.row_factory = sqlite3.Row
    aplicados = 0
    try:
        if _pausa_se_houver(con):
            _pausar(con, True)
        for evento in eventos:
            resultado = _aplicar_um(con, evento)
            if resultado == "aplicado":
                aplicados += 1
        con.commit()
    finally:
        try:
            if _pausa_se_houver(con):
                _pausar(con, False)
                con.commit()
        except sqlite3.Error:
            pass
        con.close()
    return aplicados


def _evento_de_blob(item: dict) -> tuple[str, dict] | None:
    pathname = str(item.get("pathname") or "")
    if not pathname.startswith(FILA_PREFIX) or not pathname.endswith(".json"):
        return None
    import nuvem

    dados = nuvem.ler(pathname)
    if not dados:
        return None
    try:
        evento = json.loads(dados.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(evento, dict):
        return None
    url = str(item.get("url") or "")
    return url, evento


def baixar_fila() -> list[tuple[str, dict]]:
    import nuvem

    if not garantir_token():
        return []
    saida: list[tuple[str, dict]] = []
    for item in nuvem.listar(FILA_PREFIX):
        par = _evento_de_blob(item)
        if par and par[0]:
            saida.append(par)
    return saida


def aplicar_fila(db_path: Path) -> tuple[int, list[str]]:
    pares = baixar_fila()
    if not pares:
        return 0, []
    eventos = [evento for _url, evento in pares]
    urls = [url for url, _evento in pares]
    aplicar_eventos(db_path, eventos)
    return len(eventos), urls


def _snapshot(origem: Path) -> Path:
    fd, nome = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    destino = Path(nome)
    src = sqlite3.connect(str(origem), timeout=60)
    dst = sqlite3.connect(str(destino))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return destino


def enviar_foto(db_path: Path) -> bool:
    """Manda uma foto consistente. Não grava em cima do arquivo de origem."""
    import nuvem

    if not garantir_token() or not db_path.is_file():
        return False
    foto = _snapshot(db_path)
    try:
        nuvem.enviar_banco(foto)
    finally:
        try:
            foto.unlink(missing_ok=True)
        except OSError:
            pass
    return True


def _baixar_anexo(caminho: str, raiz: Path) -> None:
    texto = str(caminho or "").replace("\\", "/").lstrip("/")
    if not texto.startswith("data/"):
        return
    if ".." in Path(texto).parts:
        return
    destino = (raiz / texto).resolve()
    base = (raiz / "data").resolve()
    if not str(destino).startswith(str(base)):
        return
    if destino.is_file() and destino.stat().st_size > 0:
        return
    import nuvem

    dados = nuvem.ler(texto)
    if not dados:
        return
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(dados)


def _anexos_do_evento(evento: dict, raiz: Path) -> None:
    novo = evento.get("new") if isinstance(evento.get("new"), dict) else {}
    caminho = str(novo.get("caminho") or "")
    if caminho and str(evento.get("op") or "") in {"I", "U"}:
        try:
            _baixar_anexo(caminho, raiz)
        except Exception:
            pass


def _apagar_fila(pares: list[tuple[str, dict]]) -> None:
    import nuvem

    urls = [url for url, _evento in pares if url]
    if urls:
        nuvem.apagar_urls(urls)


def ciclo_rede(db_path: Path) -> None:
    """Sobe a foto da rede. Nunca troca o arquivo vortech.db.

    Na primeira vez a fila antiga é descartada, sem INSERT na rede:
    a base da rede é a mais nova e a cópia velha da internet não volta.
    Depois, cada gravação da internet entra por INSERT/UPDATE/DELETE
    e a foto da rede sobe de novo.
    """
    global _ultimo_mtime, _ja_subiu
    if not base_da_rede(db_path):
        return
    if not garantir_token():
        return
    with _lock:
        try:
            if not _ja_subiu:
                if not enviar_foto(db_path):
                    return
                pares = baixar_fila()
                if pares:
                    _apagar_fila(pares)
                _ja_subiu = True
                _ultimo_mtime = db_path.stat().st_mtime
                print("Rede → internet: base da rede enviada.", flush=True)
                return
            pares = baixar_fila()
            if pares:
                aplicar_eventos(db_path, [evento for _url, evento in pares])
                raiz = db_path.resolve().parent.parent
                for _url, evento in pares:
                    _anexos_do_evento(evento, raiz)
            mtime = db_path.stat().st_mtime
            if not pares and mtime <= _ultimo_mtime:
                return
            if not enviar_foto(db_path):
                return
            _ultimo_mtime = mtime
            if pares:
                _apagar_fila(pares)
                print(
                    f"Internet → rede: {len(pares)} alteração(ões) aplicada(s).",
                    flush=True,
                )
        except Exception as exc:
            print(f"Ponte rede/internet: {exc}", flush=True)


def exportar_fila(db_path: Path) -> int:
    """Na internet: registra a alteração na nuvem. Não substitui a base da rede."""
    if not garantir_token() or not db_path.is_file():
        return 0
    import nuvem

    con = sqlite3.connect(str(db_path), timeout=30)
    con.row_factory = sqlite3.Row
    enviados: list[int] = []
    try:
        try:
            linhas = con.execute(
                "SELECT id, tabela, op, pk_json, old_json, row_json, criado FROM ponte_fila ORDER BY id"
            ).fetchall()
        except sqlite3.OperationalError:
            return 0
        for linha in linhas:
            evento = {
                "tabela": linha["tabela"],
                "op": linha["op"],
                "pk": json.loads(linha["pk_json"] or "{}"),
                "old": json.loads(linha["old_json"]) if linha["old_json"] else None,
                "new": json.loads(linha["row_json"]) if linha["row_json"] else None,
                "criado": linha["criado"],
            }
            nome = f"{FILA_PREFIX}{uuid.uuid4().hex}.json"
            nuvem.guardar(
                nome,
                json.dumps(evento, ensure_ascii=False).encode("utf-8"),
                "application/json",
            )
            enviados.append(int(linha["id"]))
        if enviados:
            marcas = ", ".join("?" for _ in enviados)
            con.execute(f"DELETE FROM ponte_fila WHERE id IN ({marcas})", enviados)
            con.commit()
    finally:
        con.close()
    return len(enviados)


def preparar_internet(db_path: Path) -> None:
    if not db_path.is_file():
        return
    con = sqlite3.connect(str(db_path), timeout=30)
    try:
        instalar_gatilhos(con)
    finally:
        con.close()
    if not garantir_token():
        return
    try:
        pares = baixar_fila()
        if pares:
            aplicar_eventos(db_path, [evento for _url, evento in pares])
    except Exception as exc:
        print(f"Fila da internet: {exc}", flush=True)


def _loop(db_path: Path) -> None:
    ciclo_rede(db_path)
    while not _parar:
        _pedido.wait(20)
        _pedido.clear()
        if _parar:
            break
        ciclo_rede(db_path)


def iniciar_na_rede(db_path: Path) -> None:
    global _thread
    if not base_da_rede(db_path):
        return
    if not garantir_token():
        print(
            "Internet: sem acesso à loja neste PC. A base da rede segue normal.",
            flush=True,
        )
        return
    if _thread and _thread.is_alive():
        return
    _thread = threading.Thread(target=_loop, args=(db_path,), daemon=True)
    _thread.start()
    print("Ponte: a rede atualiza a internet e recebe o que foi gravado lá.", flush=True)


def pedir_ciclo() -> None:
    _pedido.set()
