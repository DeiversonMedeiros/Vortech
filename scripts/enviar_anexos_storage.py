# -*- coding: utf-8 -*-
"""Envia anexos locais (data/docs) para o bucket privado anexos do Supabase.

A cópia das tabelas não sobe os binários. Sem este passo, Abrir/Baixar na
Vercel respondem \"Arquivo não encontrado\".

Nomes com acento são regravados com chave ASCII e o caminho no banco é
atualizado (o Storage rejeita InvalidKey com ç/ã/ó etc.).

Uso:
  python scripts/enviar_anexos_storage.py
  python scripts/enviar_anexos_storage.py "C:\\caminho\\com\\data\\docs"
  python scripts/enviar_anexos_storage.py --sem-checagem "C:\\..."
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import armazenamento  # noqa: E402
import banco  # noqa: E402
import config_ambiente  # noqa: E402

ORIGENS_PADRAO = (
    Path(r"C:\Users\leand\OneDrive\Leandro\_temp\Sistema Vortech (Acesso Restrito)"),
    Path(r"C:\Users\leand\OneDrive\Leandro\Cursor\Sistemas WEB\Vortech-Sites"),
    RAIZ,
)


def _carregar_env_local() -> None:
    arquivo = RAIZ / ".env.local"
    if not arquivo.is_file():
        return
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip().strip('"'))


def _escolher_origem(arg: str | None) -> Path:
    if arg:
        pasta = Path(arg)
        if not (pasta / "data" / "docs").is_dir():
            raise SystemExit(f"Não achei data/docs em: {pasta}")
        return pasta
    for pasta in ORIGENS_PADRAO:
        if (pasta / "data" / "docs").is_dir():
            return pasta
    raise SystemExit(
        "Informe a pasta que contém data/docs "
        '(ex.: python scripts/enviar_anexos_storage.py "C:\\...\\Sistema Vortech").'
    )


def _db_url() -> str:
    url = (os.environ.get("SUPABASE_DB_URL") or "").strip()
    if not url:
        raise SystemExit("Defina SUPABASE_DB_URL no .env.local.")
    if "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    return url


def _caminhos_banco() -> list[tuple[str, str, int, int | None]]:
    """Retorna (tabela, caminho, id, tamanho)."""
    out: list[tuple[str, str, int, int | None]] = []
    with psycopg.connect(_db_url(), prepare_threshold=None, connect_timeout=20) as con:
        with con.cursor() as cur:
            cur.execute("SELECT set_config('app.modo', 'sistema', false)")
            cur.execute(
                """
                SELECT id, caminho, tamanho
                FROM documentos
                WHERE caminho IS NOT NULL AND btrim(caminho) <> ''
                ORDER BY id
                """
            )
            for doc_id, caminho, tamanho in cur:
                out.append(
                    (
                        "documentos",
                        str(caminho),
                        int(doc_id),
                        int(tamanho) if tamanho is not None else None,
                    )
                )
            cur.execute(
                """
                SELECT id, caminho, tamanho
                FROM financeiro_comprovantes
                WHERE caminho IS NOT NULL AND btrim(caminho) <> ''
                ORDER BY id
                """
            )
            for doc_id, caminho, tamanho in cur:
                out.append(
                    (
                        "financeiro_comprovantes",
                        str(caminho),
                        int(doc_id),
                        int(tamanho) if tamanho is not None else None,
                    )
                )
    return out


def _chave_nome(nome: str) -> str:
    """Compara nomes ignorando acento e trocando símbolos por _."""
    txt = Path(str(nome or "")).name
    ascii_txt = (
        __import__("unicodedata")
        .normalize("NFKD", txt)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    bruto = "".join(
        c if c.isalnum() or c in "._-" else "_" for c in ascii_txt.casefold()
    )
    return "_".join(p for p in bruto.replace(".", "_").split("_") if p)


def _arquivo_local(
    raiz: Path, caminho: str, tamanho: int | None = None
) -> Path | None:
    rel = str(caminho or "").replace("\\", "/").lstrip("/")
    if not rel or ".." in Path(rel).parts:
        return None
    candidato = (raiz / rel).resolve()
    try:
        candidato.relative_to(raiz.resolve())
    except ValueError:
        return None
    if candidato.is_file():
        return candidato
    # Banco pode ter nome ASCII e o disco ainda ter acento (ou o contrário).
    pasta = candidato.parent
    if not pasta.is_dir():
        return None
    alvo = _chave_nome(candidato.name)
    mesmos_nome: list[Path] = []
    mesmos_tamanho: list[Path] = []
    for arq in pasta.iterdir():
        if not arq.is_file():
            continue
        if _chave_nome(arq.name) == alvo:
            mesmos_nome.append(arq)
        if tamanho is not None and arq.stat().st_size == tamanho:
            mesmos_tamanho.append(arq)
    if len(mesmos_nome) == 1:
        return mesmos_nome[0]
    if tamanho is not None:
        cruzados = [p for p in mesmos_nome if p.stat().st_size == tamanho]
        if len(cruzados) == 1:
            return cruzados[0]
        if len(mesmos_nome) == 0 and len(mesmos_tamanho) == 1:
            return mesmos_tamanho[0]
    return None


def _precisa_renomear(caminho: str) -> bool:
    try:
        caminho.encode("ascii")
        return False
    except UnicodeEncodeError:
        return True


def _chave_unica(ocupados: set[str], desejado: str) -> str:
    if desejado not in ocupados:
        return desejado
    pasta = Path(desejado).parent.as_posix()
    stem = Path(desejado).stem
    suf = Path(desejado).suffix
    n = 1
    while True:
        candidato = f"{pasta}/{stem}_{n}{suf}" if pasta != "." else f"{stem}_{n}{suf}"
        if candidato not in ocupados:
            return candidato
        n += 1


def _atualizar_caminho(tabela: str, doc_id: int, novo: str) -> None:
    with psycopg.connect(_db_url(), prepare_threshold=None, connect_timeout=20) as con:
        with con.cursor() as cur:
            cur.execute("SELECT set_config('app.modo', 'sistema', false)")
            cur.execute(
                f"UPDATE {tabela} SET caminho = %s WHERE id = %s",
                (novo, doc_id),
            )
        con.commit()


def main() -> None:
    _carregar_env_local()
    if hasattr(config_ambiente, "carregar_env_local"):
        config_ambiente.carregar_env_local()
    if not armazenamento.ativo():
        raise SystemExit(
            "SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY ausentes. "
            "Rode vercel env pull .env.local."
        )
    args = [a for a in sys.argv[1:] if a]
    checar_remoto = "--sem-checagem" not in args
    args = [a for a in args if a != "--sem-checagem"]
    origem = _escolher_origem(args[0] if args else None)
    print(f"Origem local: {origem}")
    print(f"Checar Storage antes: {checar_remoto}")
    caminhos = _caminhos_banco()
    print(f"Registros no banco: {len(caminhos)}")
    ocupados = {c for _, c, _, _ in caminhos}

    ok = 0
    ja = 0
    renomeados = 0
    faltando = 0
    falha = 0
    for i, (tabela, caminho, doc_id, tamanho) in enumerate(caminhos, 1):
        local = _arquivo_local(origem, caminho, tamanho)
        if local is None:
            faltando += 1
            print(f"[{i}/{len(caminhos)}] FALTANDO local: {caminho}")
            continue
        if tamanho is not None and local.stat().st_size != tamanho:
            print(
                f"[{i}/{len(caminhos)}] aviso tamanho "
                f"local={local.stat().st_size} banco={tamanho}: {caminho}"
            )

        destino = caminho
        if _precisa_renomear(caminho):
            destino = _chave_unica(ocupados, banco.caminho_storage_seguro(caminho))
            ocupados.add(destino)

        if checar_remoto:
            remoto = armazenamento.ler(destino)
            if remoto is not None and len(remoto) == local.stat().st_size:
                if destino != caminho:
                    _atualizar_caminho(tabela, doc_id, destino)
                    renomeados += 1
                    print(
                        f"[{i}/{len(caminhos)}] caminho ajustado (já no Storage): "
                        f"{caminho} -> {destino}"
                    )
                else:
                    ja += 1
                    if i % 25 == 0 or i == len(caminhos):
                        print(f"[{i}/{len(caminhos)}] já no Storage: {destino}")
                continue

        try:
            armazenamento.guardar(destino, local.read_bytes())
            if destino != caminho:
                _atualizar_caminho(tabela, doc_id, destino)
                renomeados += 1
                print(f"[{i}/{len(caminhos)}] enviado+renomeado: {caminho} -> {destino}")
            else:
                ok += 1
                print(f"[{i}/{len(caminhos)}] enviado: {destino}")
        except Exception as exc:  # noqa: BLE001 — relatório de lote
            falha += 1
            print(f"[{i}/{len(caminhos)}] FALHA {caminho}: {exc}")

    print(
        "Concluído. "
        f"enviados={ok} ja_ok={ja} renomeados={renomeados} "
        f"faltando_local={faltando} falha={falha}"
    )
    if faltando or falha:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
