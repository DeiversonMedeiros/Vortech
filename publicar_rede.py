# -*- coding: utf-8 -*-
"""Copia o Vortech Sites para a pasta de rede (sem bagunçar o sistema local)."""
from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from atualizar_zip import _files, copiar_sem_sobrescrever_launcher, pack
from pasta_rede import destino_rede
from rede import _apagar_abridor_quebrado, atualizar_arquivos_acesso
from versao import VERSAO

# Exceção DESTA publicação: forçar overwrite dos .bat. O skip antigo deixou
# launchers de "um host / só navegador" na Y:/Z: e o colega crashava no SQLite.
# Depois desta leva o skip pode voltar (FORCAR = False).
FORCAR_LAUNCHERS_NESTA_PUBLICACAO = True

# Base viva e anexos: NUNCA sobrescrever na rede com a cópia do OneDrive.
BASE_VIVA_NAO_SOBRESCREVER = frozenset(
    {
        "data/vortech.db",
        "data/vortech.db-wal",
        "data/vortech.db-shm",
        "data/vortech.db-journal",
    }
)

LEIA_ME = f"""Vortech Sites — pasta de rede (sistema ao vivo)
===============================================

Esta pasta é o sistema da empresa. Y: e Z: são a mesma pasta
(\\\\srvestrategic\\VORTECH\\Sistema Vortech (Acesso Restrito)).

Como usar (Windows)
-------------------
1. Clique no atalho **Vortech Sites** da Área de Trabalho.
2. Nesta pasta, o único arquivo para abrir é iniciar-rede.bat (sem número).
   Não crie iniciar-rede-V03.bat. A versão está no ZIP e na tela, não no nome do .bat.
3. Deixe a janela preta aberta enquanto usar.
4. A base viva é data\\vortech.db AQUI.

Celular / Mac / tablet
----------------------
Sem um PC Windows com o sistema aberto, http://IP:5057 não funciona.
O sistema NÃO está na internet. 4G/5G sem VPN não abre.

Código x dados
--------------
Leandro publica o CÓDIGO pelo OneDrive (publicar_rede.py).
A BASE e os anexos NÃO são sobrescritos na republicação.
Backup neste PC: todo dia às 09:00 e às 18:00, rede → backup-rede\\AAAA-MM-DD-09 ou -18.
OneDrive não manda a base local por cima da rede.
OneDrive não é o sistema ao vivo — é código + backup.

Permissões de arquivo (NTFS)
----------------------------
Leandro: Controle total em tudo.
Código (py, templates, static, bats): demais só leitura/execução.
Pasta data\\ (db + anexos): demais Modificar — o SQLite precisa gravar o journal.
Quem pode incluir/editar no APP é a aba Usuários (somente leitura vs gravação).

NÃO use arquivos .url nem .html nesta pasta — o Windows pede "abrir com".

Vários Flask no mesmo SQLite da rede: pode haver espera (busy_timeout).
Não é perfeito com 10 PCs ao mesmo tempo; para o dia a dia basta.
"""


# Launchers da máquina local — NÃO copiar para Z: (confundem o colaborador).
NAO_PUBLICAR_NA_REDE = frozenset(
    {
        "iniciar-v01.bat",
        "iniciar-v02.bat",
        "abrir-sistema.bat",
        "abrir-vortech-sites-so-navegador.bat",
        "criar-atalho-desktop.bat",
        "criar-atalho-desktop.ps1",
        "criar-atalho-so-navegador.bat",
    }
)
# Aliases ocultos: atalho antigo continua achando o arquivo; Explorer padrão não mostra.
OCULTAR_NA_REDE = frozenset(
    {
        "iniciar.bat",
        "iniciar-rede-v01.bat",
        "iniciar-rede-v02.bat",
        "abrir-vortech-sites.bat",
    }
)
ALIAS_REDE_PERMITIDOS = frozenset(
    {
        "iniciar-rede-v01.bat",
        "iniciar-rede-v02.bat",
    }
)


def _nome_bat(rel: Path) -> str:
    return Path(rel).name.lower()


def _nao_publicar_rede(rel: Path) -> bool:
    nome = _nome_bat(rel)
    if nome in NAO_PUBLICAR_NA_REDE:
        return True
    if nome.startswith("iniciar-v") and nome.endswith(".bat"):
        return True
    if (
        nome.startswith("iniciar-rede-v")
        and nome.endswith(".bat")
        and nome not in ALIAS_REDE_PERMITIDOS
    ):
        return True
    return False


def _attrib(path: Path, flags: str) -> None:
    if os.name != "nt" or not path.exists():
        return
    subprocess.run(
        ["attrib", flags, str(path)],
        capture_output=True,
        check=False,
    )


def _limpar_launchers_rede(dest: Path) -> list[str]:
    """Tira da vista o que não é iniciar-rede.bat; apaga launchers só-locais."""
    avisos: list[str] = []
    visivel = dest / "iniciar-rede.bat"
    if visivel.is_file():
        _attrib(visivel, "-H")
        _attrib(visivel, "-S")
    for path in dest.iterdir():
        if not path.is_file():
            continue
        nome = path.name.lower()
        if _nao_publicar_rede(path):
            try:
                path.unlink()
                avisos.append(f"removido da rede: {path.name}")
            except OSError as exc:
                avisos.append(f"não removeu {path.name}: {exc}")
            continue
        if nome in OCULTAR_NA_REDE:
            _attrib(path, "+H")
    return avisos


def _eh_base_viva(rel: Path) -> bool:
    posix = rel.as_posix().lower()
    if posix in BASE_VIVA_NAO_SOBRESCREVER:
        return True
    if posix.startswith("data/docs/"):
        return True
    return False


def _copiar(src: Path, dest: Path) -> str:
    """Copia código. Launchers: skip se já existem, salvo força desta leva."""
    forcar = FORCAR_LAUNCHERS_NESTA_PUBLICACAO
    try:
        return copiar_sem_sobrescrever_launcher(src, dest, forcar=forcar)
    except PermissionError:
        return "pulado"


def _limpar_bytecode(dest: Path) -> None:
    """Apaga .pyc da rede. Cache mais novo que o .py faz o Flask
    continuar gerando o arquivo com o nome antigo."""
    pasta = dest / "__pycache__"
    if not pasta.is_dir():
        return
    for path in pasta.glob("*.pyc"):
        try:
            path.unlink()
            print(f"Bytecode removido: {path.name}")
        except OSError as exc:
            print(f"Não removeu {path.name}: {exc}")


def _proteger(pasta: Path) -> str:
    """DACL: Leandro Full; código RX; data\\ Modify (S-1-5-11). Sem Full para Todos."""
    if os.name != "nt":
        return "ACL só no Windows."
    script = Path(__file__).resolve().parent / "proteger_acl_rede.ps1"
    if not script.is_file():
        return "proteger_acl_rede.ps1 ausente; ACL da pasta de rede não foi reaplicada."
    cmd = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-Pasta",
        str(pasta),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        return f"PowerShell/ACL não rodou: {exc}"
    texto = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    linhas = [ln.strip() for ln in texto.splitlines() if ln.strip()]
    ok = next((ln for ln in linhas if ln.startswith("ACL_OK")), "")
    err = next((ln for ln in linhas if ln.startswith("ACL_ERRO")), "")
    if proc.returncode == 0 and ok:
        return (
            "ACL reaplicada: sua conta Controle total; demais só leitura/execução. "
            + ok
        )
    detalhe = err or (linhas[-1] if linhas else f"código {proc.returncode}")
    return (
        "Não foi possível reaplicar a ACL automaticamente "
        f"({detalhe}). Peça ao TI: sua conta Controle total; demais só RX; "
        "sem Full Control para Todos / outros SIDs."
    )


def publicar(root: Path, dest: Path) -> tuple[int, list[str], str]:
    dest.mkdir(parents=True, exist_ok=True)
    extras = [
        Path("rede.py"),
        Path("iniciar.bat"),
        Path("iniciar-rede.bat"),
        Path("iniciar-rede-V01.bat"),
        Path("iniciar-rede-V02.bat"),
        Path("Abrir-Vortech-Sites.bat"),
        Path("publicar_rede.py"),
        Path("pasta_rede.py"),
        Path("backup_rede.py"),
        Path("extrair_zip.py"),
        Path("proteger_acl_rede.ps1"),
        Path("LEIA-ME-REDE.txt"),
        Path("data") / "link-acesso.txt",
        Path("static") / "vortech-sites.ico",
    ]
    (root / "LEIA-ME-REDE.txt").write_text(LEIA_ME, encoding="utf-8")
    rels = list(_files(root))
    for extra in extras:
        if extra not in rels and (root / extra).is_file():
            rels.append(extra)
    n = 0
    pulados: list[str] = []
    for rel in rels:
        src = root / rel
        if not src.is_file():
            continue
        alvo = dest / rel
        posix = rel.as_posix().lower()
        if _nao_publicar_rede(rel):
            pulados.append(rel.as_posix() + " (só local — não vai para a pasta de rede)")
            continue
        if posix.startswith("data/docs/") or posix.startswith(
            "data/financeiro_comprovantes/"
        ):
            pulados.append(rel.as_posix() + " (anexo na rede — não copiar do OneDrive)")
            continue
        if _eh_base_viva(rel) and alvo.is_file():
            pulados.append(rel.as_posix() + " (base viva — não sobrescrever)")
            continue
        acao = _copiar(src, alvo)
        if acao == "pulado":
            pulados.append(rel.as_posix())
        else:
            n += 1
    data = dest / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "modo_rede.flag").write_text("1\n", encoding="utf-8")
    email_src = root / "data" / "email_config.json"
    if email_src.is_file():
        acao = _copiar(email_src, data / "email_config.json")
        if acao == "pulado":
            pulados.append("data/email_config.json")
        else:
            n += 1
    token_src = root / "data" / "nuvem_token.txt"
    token_dst = data / "nuvem_token.txt"
    if token_dst.is_file():
        pulados.append("data/nuvem_token.txt (acesso da internet — não sobrescrever)")
    elif token_src.is_file():
        _copiar(token_src, token_dst)
        n += 1
    (dest / "LEIA-ME-REDE.txt").write_text(LEIA_ME, encoding="utf-8")
    _apagar_abridor_quebrado(dest)
    _limpar_bytecode(dest)
    pulados.extend(_limpar_launchers_rede(dest))
    acl = _proteger(dest)
    _limpar_launchers_rede(dest)
    return n, pulados, acl


def zip_rede(root: Path) -> Path:
    dest_zip = root / f"Vortech-Sites-Rede-{VERSAO}.zip"
    packed, _ = pack(root, dest_zip)
    # Inclui o leia-me e o iniciar-rede se o pack padrão já os pegou.
    with zipfile.ZipFile(packed, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        nomes = {info.filename.replace("\\", "/") for info in zf.infolist()}
        extra = root / "LEIA-ME-REDE.txt"
        alvo = f"Vortech-Sites/LEIA-ME-REDE.txt"
        if extra.is_file() and alvo not in nomes:
            zf.write(extra, alvo)
    return packed


def main() -> int:
    root = Path(__file__).resolve().parent
    dest = destino_rede()
    if len(sys.argv) > 1 and sys.argv[1].strip():
        dest = Path(sys.argv[1])
    if not dest.parent.exists():
        print(f"Pasta de rede não encontrada: {dest.parent}")
        print("Conecte o Z: (\\\\srvestrategic\\VORTECH) e tente de novo.")
        return 1
    acesso = atualizar_arquivos_acesso()
    qtd, pulados, acl = publicar(root, dest)
    atualizar_arquivos_acesso(dest)
    packed = zip_rede(root)
    print(f"Publicado: {dest}")
    print(f"Arquivos copiados: {qtd}")
    print(f"Arquivos pulados (launchers ou base viva): {len(pulados)}")
    for nome in pulados:
        print(f"  pulado: {nome}")
    if FORCAR_LAUNCHERS_NESTA_PUBLICACAO:
        print("Launchers: overwrite forçado nesta publicação (iniciar novo).")
    print(acl)
    print(f"ZIP rede: {packed}")
    print(f"Bytes ZIP: {packed.stat().st_size}")
    print(f"Quando: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
    print(f"Uso diario (atalho): {dest / 'iniciar-rede.bat'}")
    print("Base viva: data\\vortech.db nesta pasta de rede (nao a do OneDrive).")
    print("Celular/Mac: so se algum Windows estiver com o Flask aberto.")
    print(f"Link deste PC (opcional): {acesso['url_ip']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
