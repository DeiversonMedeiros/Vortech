# -*- coding: utf-8 -*-
"""Extrai o ZIP do Vortech Sites sem sobrescrever launchers já existentes."""
from __future__ import annotations

import sys
from pathlib import Path

from atualizar_zip import extrair


def main() -> int:
    args = [a for a in sys.argv[1:] if a.strip()]
    if len(args) < 2:
        print("Uso: py -3 extrair_zip.py ZIP PASTA")
        print("Launchers que já existem no destino (iniciar.bat, iniciar-rede.bat,")
        print("Abrir-Vortech-Sites.bat, abrir-sistema.bat etc.) NÃO são sobrescritos.")
        print("Pasta vazia (1ª instalação) recebe todos os .bat.")
        return 1
    zip_path = Path(args[0]).expanduser()
    dest = Path(args[1]).expanduser()
    if not zip_path.is_file():
        print(f"ZIP não encontrado: {zip_path}")
        return 1
    n, pulados = extrair(zip_path, dest)
    print(f"Extraídos: {n}")
    print(f"Launchers pulados (já existiam): {len(pulados)}")
    for nome in pulados:
        print(f"  pulado: {nome}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
