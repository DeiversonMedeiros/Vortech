# -*- coding: utf-8 -*-
"""Pasta de rede: cada Windows sobe o próprio Flask; a base viva é data/vortech.db na share."""
from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path

from versao import PORTA

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
FLAG_REDE = DATA / "modo_rede.flag"
HOST_JSON = DATA / "servidor-rede.json"
HOST_TXT = DATA / "servidor-rede.txt"
LOCK_PATH = DATA / "servidor-rede.lock"
LINK_TXT = DATA / "link-acesso.txt"
# .url e ABRIR-VORTECH-SITES.html pedem "abrir com" no Explorer — nao gerar.
ABRIDORES_QUEBRADOS = (
    "ABRIR-VORTECH-SITES.url",
    "ABRIR-VORTECH-SITES.html",
    "data/link-acesso.url",
    "data/servidor-rede.url",
)

AVISO_REDE = (
    "No Windows da empresa: clique no atalho Vortech Sites da Área de Trabalho. "
    "Cada PC abre o próprio sistema; a base fica na pasta compartilhada. "
    "Celular/Mac só abrem se ALGUM computador Windows estiver com o sistema ligado — "
    "não está na internet. 4G/5G sem VPN não funciona."
)


def modo_rede() -> bool:
    if (os.environ.get("VORTECH_REDE") or "").strip() in {"1", "true", "sim", "on"}:
        return True
    return FLAG_REDE.is_file()


def hostname_pc() -> str:
    return (socket.gethostname() or "").strip() or "localhost"


def hostname_dns_ok(host: str) -> bool:
    """Chrome/Safari recusam underline e outros caracteres fora do DNS."""
    if not host:
        return False
    for label in host.split("."):
        if not label or label.startswith("-") or label.endswith("-"):
            return False
        if not all(c.isalnum() or c == "-" for c in label):
            return False
    return True


def ip_lan() -> str:
    ignorar = ("127.", "169.254.", "192.168.137.")
    candidatos: list[str] = []
    try:
        hostname = hostname_pc()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET, socket.SOCK_STREAM):
            ip = info[4][0]
            if ip.startswith(ignorar):
                continue
            if ip not in candidatos:
                candidatos.append(ip)
    except OSError:
        pass
    if not candidatos:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                ip = s.getsockname()[0]
                if not ip.startswith(ignorar):
                    return ip
        except OSError:
            pass
        return "127.0.0.1"
    for ip in candidatos:
        if ip.startswith("192.168.") or ip.startswith("10.") or ip.startswith("172."):
            return ip
    return candidatos[0]


def url_local_rede() -> str:
    return f"http://{ip_lan()}:{PORTA}"


def dados_acesso() -> dict:
    host = hostname_pc()
    ip = ip_lan()
    url_hostname = f"http://{host}:{PORTA}"
    url_ip = f"http://{ip}:{PORTA}"
    host_ok = hostname_dns_ok(host)
    principal = url_hostname if host_ok else url_ip
    return {
        "hostname": host,
        "ip": ip,
        "porta": PORTA,
        "url": principal,
        "url_hostname": url_hostname,
        "url_ip": url_ip,
        "hostname_ok": host_ok,
        "aviso": AVISO_REDE,
        "quando": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def _url_responde(url: str) -> bool:
    alvo = url.rstrip("/") + "/login"
    try:
        with urllib.request.urlopen(alvo, timeout=1.5) as resp:
            return 200 <= getattr(resp, "status", 200) < 500
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def ler_host() -> dict:
    if not HOST_JSON.is_file():
        return {}
    try:
        dados = json.loads(HOST_JSON.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def gravar_host(url: str) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    acesso = dados_acesso()
    payload = {
        "url": url,
        "url_hostname": acesso["url_hostname"],
        "url_ip": acesso["url_ip"],
        "host": acesso["hostname"],
        "ip": acesso["ip"],
        "pid": os.getpid(),
        "quando": acesso["quando"],
    }
    HOST_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    HOST_TXT.write_text(acesso["url"].strip() + "\n", encoding="ascii", errors="replace")
    atualizar_arquivos_acesso()


def url_servidor_vivo() -> str:
    dados = ler_host()
    url = str(dados.get("url") or "").strip()
    if url and _url_responde(url):
        return url
    locais = [
        f"http://127.0.0.1:{PORTA}",
        url_local_rede(),
        str(dados.get("url_hostname") or "").strip(),
        str(dados.get("url_ip") or "").strip(),
    ]
    vistos = set()
    for candidato in locais:
        if not candidato or candidato in vistos:
            continue
        vistos.add(candidato)
        if _url_responde(candidato):
            return candidato
    return ""


def tentar_lock() -> bool:
    DATA.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(LOCK_PATH), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"{os.getpid()} {socket.gethostname()}".encode("utf-8"))
        os.close(fd)
        return True
    except FileExistsError:
        return False


def soltar_lock() -> None:
    """Encerra o lock da sessão. O link durável (link-acesso.txt) permanece."""
    try:
        if LOCK_PATH.is_file():
            LOCK_PATH.unlink()
    except OSError:
        pass
    try:
        if HOST_JSON.is_file():
            HOST_JSON.unlink()
    except OSError:
        pass


def _escrever(path: Path, texto: str, encoding: str = "utf-8") -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(texto, encoding=encoding, errors="replace", newline="\n")
    except OSError:
        pass


def _apagar_abridor_quebrado(pasta: Path) -> None:
    """Remove .url/.html que o Windows pede 'abrir com'."""
    for rel in ABRIDORES_QUEBRADOS:
        path = pasta / rel
        try:
            if path.is_file():
                path.unlink()
        except OSError:
            pass


def montar_txt_acesso(acesso: dict | None = None) -> str:
    a = acesso or dados_acesso()
    linhas = [
        "Vortech Sites — link de acesso (rede local)",
        "==========================================",
        "",
        a["url"],
        "",
        f"Nome do PC:  {a['url_hostname']}",
        f"Pelo IP:     {a['url_ip']}",
        "",
        "No Windows: clique no atalho Vortech Sites da Área de Trabalho.",
        "Celular/tablet/Mac: cole o http://... no Safari/Chrome (também na tela de login).",
        AVISO_REDE,
        "",
        "WhatsApp: envie o endereço http://... acima. Não precisa de app.",
        f"Atualizado em: {a['quando']}",
        "",
    ]
    if not a.get("hostname_ok"):
        linhas.insert(
            8,
            "Se o nome do PC não abrir no celular (alguns navegadores não aceitam "
            f"o caractere \"_\" em {a['hostname']}), use o IP.",
        )
        linhas.insert(9, "")
    return "\n".join(linhas)


def _pastas_rede() -> list[Path]:
    pastas: list[Path] = []
    try:
        from pasta_rede import destino_rede

        dest = destino_rede()
        if dest.is_dir():
            pastas.append(dest)
    except (OSError, ImportError):
        pass
    return pastas


def atualizar_arquivos_acesso(*pastas_extra: Path) -> dict:
    """Grava o último link conhecido (não apaga ao fechar o servidor)."""
    acesso = dados_acesso()
    DATA.mkdir(parents=True, exist_ok=True)
    txt = montar_txt_acesso(acesso)
    _escrever(LINK_TXT, txt)
    destinos: list[Path] = [ROOT]
    for extra in (*pastas_extra, *_pastas_rede()):
        if extra is None:
            continue
        caminho = Path(extra)
        if caminho not in destinos:
            destinos.append(caminho)
    for pasta in destinos:
        if pasta != ROOT and not pasta.is_dir():
            continue
        _apagar_abridor_quebrado(pasta)
        data_dir = pasta / "data"
        if pasta == ROOT or data_dir.is_dir():
            _escrever(data_dir / "link-acesso.txt", txt)
    return acesso


def imprimir_link_console(acesso: dict | None = None) -> None:
    a = acesso or dados_acesso()
    print("=" * 62)
    print("  Link de acesso no navegador (celular, tablet, Mac, PC)")
    print(f"  Nome do PC:  {a['url_hostname']}")
    print(f"  Pelo IP:     {a['url_ip']}")
    print(f"  Copiar este: {a['url']}")
    print("  Windows: atalho Vortech Sites da Area de Trabalho (iniciar-rede.bat).")
    print("  Celular/Mac: só enquanto ESTE Windows estiver ligado.")
    print(f"  Arquivo do link: {LINK_TXT}")
    print(f"  {AVISO_REDE}")
    print("=" * 62)
