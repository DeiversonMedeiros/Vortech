# -*- coding: utf-8 -*-
"""Ajudante do botão Atualizar programa.

Espera o processo atual soltar a porta e só então abre de novo
iniciar-rede.bat (pasta de rede) ou iniciar.bat (pasta local).
Não fecha navegador, não apaga sessão e não mexe na base.
"""
from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from pasta_rede import destino_rede

# Mesmo número lido por iniciar.bat (if "%CODIGO%"=="5").
CODIGO_SAIDA_REINICIO = 5
BATS_OK = frozenset({"iniciar.bat", "iniciar-rede.bat"})
_ESPERA_SEG = 45.0
_RECONFIRMA_SEG = 0.4


def _norm(pasta: Path) -> str:
    return os.path.normcase(os.path.normpath(str(pasta)))


def _chaves(pasta: Path) -> set[str]:
    chaves = {_norm(pasta)}
    try:
        chaves.add(_norm(pasta.resolve()))
    except OSError:
        pass
    return chaves


def eh_pasta_de_rede(pasta: Path, destino: Path | None = None) -> bool:
    """Rede = Z:\\VORTECH\\..., o texto do acesso restrito, ou data/pasta_rede.txt."""
    texto = str(pasta).replace("/", "\\").casefold()
    if "srvestrategic" in texto:
        return True
    if "sistema vortech (acesso restrito)" in texto:
        return True
    if texto.startswith("z:\\vortech\\") or texto.startswith("y:\\vortech\\"):
        return True
    alvo = destino if destino is not None else destino_rede()
    return bool(_chaves(pasta) & _chaves(alvo))


def escolher_launcher(pasta: Path, destino: Path | None = None) -> Path:
    """iniciar-rede.bat na rede; iniciar.bat na pasta local. Nenhum outro .bat."""
    nome = "iniciar-rede.bat" if eh_pasta_de_rede(pasta, destino) else "iniciar.bat"
    return pasta / nome


def porta_aceita(porta: int) -> bool:
    """True se alguém ainda responde na porta. Não usa bind (no Windows engana)."""
    try:
        with socket.create_connection(("127.0.0.1", porta), timeout=0.3):
            return True
    except OSError:
        return False


def pid_existe(pid: int) -> bool:
    if pid <= 0 or os.name != "nt":
        return False
    import ctypes

    acesso = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
    ainda = 259  # STILL_ACTIVE
    kernel = ctypes.windll.kernel32
    handle = kernel.OpenProcess(acesso, False, int(pid))
    if not handle:
        return False
    codigo = ctypes.c_ulong()
    try:
        if kernel.GetExitCodeProcess(handle, ctypes.byref(codigo)) == 0:
            return False
        return int(codigo.value) == ainda
    finally:
        kernel.CloseHandle(handle)


def esperar_porta_livre(porta: int, pid: int, prazo: float = _ESPERA_SEG) -> bool:
    """True só quando o processo antigo saiu e a porta não responde mais."""
    limite = time.time() + prazo
    while time.time() < limite:
        if not pid_existe(pid) and not porta_aceita(porta):
            time.sleep(_RECONFIRMA_SEG)
            if not porta_aceita(porta):
                return True
        time.sleep(0.25)
    return False


def bat_permitido(bat: Path) -> bool:
    if bat.name.lower() not in BATS_OK:
        return False
    pasta = bat.parent
    return bat.is_file() and (pasta / "app.py").is_file()


def abrir_launcher(bat: Path) -> None:
    """Nova janela preta pelo .bat oficial. O .bat é quem abre o navegador."""
    if not bat_permitido(bat):
        raise OSError("launcher")
    flags = 0x00000010 if os.name == "nt" else 0  # CREATE_NEW_CONSOLE
    subprocess.Popen(
        ["cmd.exe", "/c", str(bat)],
        cwd=str(bat.parent),
        creationflags=flags,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def agendar_ajudante(pasta: Path, porta: int, pid: int) -> None:
    """Solta este processo da janela atual e deixa o ajudante esperar a porta."""
    bat = escolher_launcher(pasta)
    if not bat_permitido(bat):
        raise OSError("launcher")
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--porta",
        str(porta),
        "--pid",
        str(pid),
        "--bat",
        str(bat),
    ]
    kwargs: dict = {
        "cwd": str(pasta),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        # Sem console herdada: fechar a janela atual não mata o ajudante.
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED | NEW_PROCESS_GROUP
    subprocess.Popen(cmd, **kwargs)


def _ler_args(argv: list[str]) -> tuple[int, int, Path]:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--porta", type=int, required=True)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--bat", type=Path, required=True)
    args = parser.parse_args(argv)
    return int(args.porta), int(args.pid), Path(args.bat)


def main(argv: list[str] | None = None) -> int:
    porta, pid, bat = _ler_args(list(sys.argv[1:] if argv is None else argv))
    if not bat_permitido(bat):
        return 2
    if not esperar_porta_livre(porta, pid):
        return 3
    try:
        abrir_launcher(bat)
    except OSError:
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
