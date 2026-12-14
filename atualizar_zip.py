# -*- coding: utf-8 -*-
"""Monta Vortech-Sites-{VERSAO}.zip na pasta do app (com data/vortech.db)."""
from __future__ import annotations

import os
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from versao import VERSAO
from rede import atualizar_arquivos_acesso

SKIP_DIR = {".git", ".cursor", "__pycache__", "saida", "backup-rede"}
SKIP_SUFFIX = {".pyc", ".pyo", ".zip", ".tmp", ".url", ".lnk"}
SKIP_DB_SUFFIX = {".db", ".sqlite", ".sqlite3"}
BANCO_PACOTE = Path("data") / "vortech.db"
# Manual PDF entra no ZIP (exceção à regra geral de .pdf)
KEEP_PDF = {Path("manual") / f"Manual-Vortech-Sites-{VERSAO}.pdf"}
# Launchers do atalho da Área de Trabalho: o ZIP AINDA OS CONTÉM (instalação
# nova precisa deles). Cópia/extração em pasta que já tem o arquivo NÃO
# sobrescreve — senão o atalho quebra. pack() só gera o ZIP; não apaga bats locais.
LAUNCHERS_PROTEGIDOS = frozenset(
    {
        "iniciar.bat",
        "iniciar-rede.bat",
        "iniciar-v01.bat",
        "iniciar-v02.bat",
        "iniciar-rede-v01.bat",
        "iniciar-rede-v02.bat",
        f"iniciar-{VERSAO.lower()}.bat",
        f"iniciar-rede-{VERSAO.lower()}.bat",
        "abrir-vortech-sites.bat",
        "abrir-vortech-sites-so-navegador.bat",
        "abrir-sistema.bat",
        "criar-atalho-desktop.bat",
        "criar-atalho-so-navegador.bat",
    }
)
KEEP_LAUNCHERS = frozenset(
    {
        "iniciar.bat",
        "iniciar-rede.bat",
        "iniciar-v01.bat",
        "iniciar-v02.bat",
        "iniciar-rede-v01.bat",
        "iniciar-rede-v02.bat",
        f"iniciar-{VERSAO.lower()}.bat",
        f"iniciar-rede-{VERSAO.lower()}.bat",
    }
)


def launcher_protegido(rel: Path) -> bool:
    """True se o arquivo é launcher de atalho e não deve ser sobrescrito no destino."""
    name = Path(rel).name.lower()
    if name in LAUNCHERS_PROTEGIDOS:
        return True
    if name.startswith("iniciar-v") and name.endswith(".bat"):
        return True
    if name.startswith("iniciar-rede-") and name.endswith(".bat"):
        return True
    return False


def copiar_sem_sobrescrever_launcher(
    src: Path, dest: Path, *, forcar: bool = False
) -> str:
    """Copia src→dest. Se o destino já tem um launcher protegido, pula.

    forcar=True sobrescreve o launcher (exceção desta publicação).
    Retorna 'copiado' ou 'pulado'.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    if launcher_protegido(dest) and dest.is_file() and not forcar:
        return "pulado"
    shutil.copy2(src, dest)
    return "copiado"


def _rel_no_zip(filename: str) -> Path:
    """Vortech-Sites/iniciar-Vxx.bat → iniciar-Vxx.bat (relativo à pasta do app)."""
    nome = Path(str(filename).replace("\\", "/"))
    parts = nome.parts
    if parts and parts[0].lower() == "vortech-sites":
        if len(parts) == 1:
            return Path(".")
        return Path(*parts[1:])
    return Path(*parts) if parts else Path(".")


def extrair(zip_path: Path, dest: Path) -> tuple[int, list[str]]:
    """Extrai o ZIP em dest sem sobrescrever launchers que já existem."""
    dest.mkdir(parents=True, exist_ok=True)
    pulados: list[str] = []
    n = 0
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            nome = info.filename.replace("\\", "/")
            if not nome or nome.endswith("/"):
                continue
            rel = _rel_no_zip(nome)
            if rel == Path(".") or str(rel) in {".", ""}:
                continue
            alvo = dest / rel
            if launcher_protegido(rel) and alvo.is_file():
                pulados.append(rel.as_posix())
                continue
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(alvo, "wb") as out:
                out.write(src.read())
            n += 1
    return n, pulados


def _files(root: Path) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name
            for name in dirnames
            if name.lower() not in SKIP_DIR and not name.startswith(".")
        ]
        for name in filenames:
            path = Path(dirpath) / name
            rel = path.relative_to(root)
            lower = name.lower()
            if rel in {
                Path("data") / "email_config.json",
                Path("data") / "nuvem_token.txt",
            }:
                continue
            posix = rel.as_posix().lower()
            if posix.startswith("data/docs/") or posix.startswith(
                "data/financeiro_comprovantes/"
            ):
                continue
            if rel.as_posix().lower() in {
                "data/modo_rede.flag",
                "data/servidor-rede.json",
                "data/servidor-rede.lock",
                "data/servidor-rede.url",
                "data/servidor-rede.txt",
                "abrir-vortech-sites.html",
                "abrir-vortech-sites.url",
            }:
                continue
            if path.suffix.lower() in SKIP_SUFFIX:
                continue
            if ".zip." in lower or lower.endswith(".tmp"):
                continue
            if path.suffix.lower() == ".pdf" and rel not in KEEP_PDF:
                continue
            if path.suffix.lower() in SKIP_DB_SUFFIX and rel != BANCO_PACOTE:
                continue
            if name.lower().startswith("_"):
                continue
            if name.lower().endswith(".bat") and name.lower().startswith("iniciar"):
                if name.lower() not in KEEP_LAUNCHERS:
                    continue
            if lower.endswith(("-journal", "-wal", "-shm")):
                continue
            if not path.is_file():
                continue
            out.append(rel)
    if BANCO_PACOTE not in out:
        banco = root / BANCO_PACOTE
        if banco.is_file() and banco.stat().st_size > 0:
            out.append(BANCO_PACOTE)
    for pdf in KEEP_PDF:
        if pdf not in out and (root / pdf).is_file():
            out.append(pdf)
    out.sort(key=lambda item: str(item).lower())
    return out


def pack(root: Path, dest: Path) -> tuple[Path, int]:
    """Gera o ZIP a partir da pasta canônica. Não apaga nem altera .bat locais."""
    files = _files(root)
    if not files:
        raise SystemExit("Nenhum arquivo para incluir no ZIP.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f"{dest.name}.{os.getpid()}.tmp")
    if tmp.exists():
        tmp.unlink()
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in files:
            src = root / rel
            if not src.is_file():
                continue
            stamp = src.stat().st_mtime
            try:
                dt = datetime.fromtimestamp(stamp)
            except (OSError, OverflowError, ValueError):
                dt = datetime(1980, 1, 1)
            if dt.year < 1980:
                dt = datetime(1980, 1, 1)
            info = zipfile.ZipInfo(
                filename=(Path("Vortech-Sites") / rel).as_posix(),
                date_time=(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second),
            )
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, src.read_bytes())
    if dest.exists():
        try:
            dest.unlink()
        except OSError:
            pass
    os.replace(tmp, dest)
    os.utime(dest, None)
    return dest, len(files)


def main() -> int:
    root = Path(__file__).resolve().parent
    args = [a for a in sys.argv[1:] if a.strip()]
    if args and args[0] == "--extrair":
        if len(args) < 3:
            print("Uso: py -3 atualizar_zip.py --extrair ZIP PASTA")
            return 1
        zip_path = Path(args[1]).expanduser()
        dest = Path(args[2]).expanduser()
        if not zip_path.is_file():
            print(f"ZIP não encontrado: {zip_path}")
            return 1
        n, pulados = extrair(zip_path, dest)
        print(f"Extraídos: {n}")
        print(f"Launchers pulados (já existiam): {len(pulados)}")
        for nome in pulados:
            print(f"  pulado: {nome}")
        return 0
    dest = root / f"Vortech-Sites-{VERSAO}.zip"
    if args:
        dest = Path(args[0]).expanduser()
    atualizar_arquivos_acesso()
    packed, count = pack(root, dest)
    mtime = datetime.fromtimestamp(packed.stat().st_mtime)
    print(f"Arquivos: {count}")
    print(f"ZIP: {packed}")
    print(f"Bytes: {packed.stat().st_size}")
    print(f"Modificado: {mtime.strftime('%d/%m/%Y %H:%M:%S')}")
    print("Launchers locais nao foram alterados (este script so gera o ZIP).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
