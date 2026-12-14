# -*- coding: utf-8 -*-
"""Cópia da pasta de rede para este PC. A rede não é alterada.

Roda pela tarefa do Windows «Backup Vortech Sites Rede», às 09:00 e às 18:00.
Este PC só recebe. A base local não volta para a Z:.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from pasta_rede import destino_rede

ROOT = Path(__file__).resolve().parent
BACKUP_DIR = ROOT / "backup-rede"
LOG = BACKUP_DIR / "backup-log.txt"
GUARDAR_DIAS = 14
TAREFA = "Backup Vortech Sites Rede"
ESPERAS = 6
PAUSA_SEG = 10


def _log(texto: str) -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    linha = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {texto}\n"
    with LOG.open("a", encoding="utf-8") as arquivo:
        arquivo.write(linha)


def _slot(agora: datetime | None = None) -> str:
    momento = agora or datetime.now()
    hora = "09" if momento.hour < 14 else "18"
    return momento.strftime("%Y-%m-%d") + f"-{hora}"


def _limpar_antigos(pasta: Path) -> None:
    limite = datetime.now() - timedelta(days=GUARDAR_DIAS)
    for item in pasta.iterdir():
        if not item.is_dir():
            continue
        nome = item.name
        dia = None
        for formato in ("%Y-%m-%d-%H", "%Y-%m-%d"):
            try:
                dia = datetime.strptime(nome, formato)
                break
            except ValueError:
                continue
        if dia is None or dia >= limite:
            continue
        shutil.rmtree(item, ignore_errors=True)


def _esperar_rede() -> Path | None:
    origem = destino_rede()
    for tentativa in range(1, ESPERAS + 1):
        base = origem / "data" / "vortech.db"
        if origem.exists() and base.is_file() and base.stat().st_size > 0:
            return origem
        if tentativa < ESPERAS:
            _log(
                f"Rede ainda não apareceu ({origem}). "
                f"Tentativa {tentativa} de {ESPERAS}."
            )
            try:
                import time

                time.sleep(PAUSA_SEG)
            except Exception:
                break
    _log(f"Rede não encontrada ({origem}). Backup anterior mantido.")
    return None


def _trocar_pasta(pronta: Path, final: Path) -> None:
    if not final.exists():
        pronta.rename(final)
        return
    antigo = final.with_name(final.name + ".antigo")
    if antigo.exists():
        shutil.rmtree(antigo, ignore_errors=True)
    final.rename(antigo)
    try:
        pronta.rename(final)
    except OSError:
        if not final.exists() and antigo.exists():
            antigo.rename(final)
        raise
    shutil.rmtree(antigo, ignore_errors=True)


def _copiar_nuvem(dest: Path) -> None:
    """Cópia da base da nuvem, se der para ler sem mostrar senha. Não mexe na rede."""
    try:
        import ponte
    except Exception as exc:
        _log(f"Nuvem não copiada ({exc}).")
        return
    if not ponte.garantir_token():
        _log("Nuvem não copiada: sem acesso à loja neste PC. Ficou só a rede.")
        return
    try:
        import nuvem

        alvo = dest / "nuvem-vortech.db"
        if nuvem.baixar_banco(alvo) and alvo.is_file() and alvo.stat().st_size > 0:
            _log(f"Nuvem copiada em {alvo.name}.")
        else:
            if alvo.exists():
                alvo.unlink()
            _log("Nuvem não copiada: a loja ainda não tem a base. Ficou só a rede.")
    except Exception as exc:
        _log(f"Nuvem não copiada ({exc}). O backup da rede foi mantido.")


def copiar() -> Path | None:
    origem = _esperar_rede()
    if origem is None:
        return None
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    nome = _slot()
    final = BACKUP_DIR / nome
    parcial = BACKUP_DIR / f"{nome}.parcial"
    if parcial.exists():
        shutil.rmtree(parcial, ignore_errors=True)
    shutil.copytree(
        origem,
        parcial,
        ignore=shutil.ignore_patterns(
            "__pycache__",
            "*.pyc",
            "*-wal",
            "*-shm",
            "*-journal",
            "nuvem_token.txt",
        ),
    )
    base = parcial / "data" / "vortech.db"
    if not base.is_file() or base.stat().st_size <= 0:
        shutil.rmtree(parcial, ignore_errors=True)
        _log("Cópia incompleta. Backup anterior mantido.")
        return None
    _trocar_pasta(parcial, final)
    _copiar_nuvem(final)
    _limpar_antigos(BACKUP_DIR)
    _log(f"Backup da rede em {final}.")
    return final


def agendar() -> str:
    script = ROOT / "backup_rede.py"
    ps = f"""
$ErrorActionPreference = 'Stop'
$acao = New-ScheduledTaskAction -Execute 'py' -Argument '-3 "{script}"' -WorkingDirectory '{ROOT}'
$manha = New-ScheduledTaskTrigger -Daily -At '09:00'
$tarde = New-ScheduledTaskTrigger -Daily -At '18:00'
$cfg = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName '{TAREFA}' -Action $acao -Trigger $manha,$tarde -Settings $cfg -Force | Out-Null
"""
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True,
        text=True,
        encoding="oem",
        errors="replace",
    )
    if proc.returncode != 0:
        detalhe = (proc.stderr or proc.stdout or "").strip().splitlines()
        return (
            "Não agendei a tarefa "
            f"({proc.returncode}): {detalhe[-1] if detalhe else 'sem detalhe'}"
        )
    return f"Tarefa '{TAREFA}' às 09:00 e às 18:00."


def main() -> int:
    if "--agendar" in sys.argv:
        print(agendar())
        return 0
    dest = copiar()
    if dest is None:
        print("Backup não feito. O anterior continua na pasta.")
        return 0
    print(f"Backup: {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
