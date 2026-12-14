# -*- coding: utf-8 -*-
"""Vortech Sites — Roll-Out, Documentação e Site Book."""
from __future__ import annotations

import io
import json
import os
import queue
import sys
import traceback
from datetime import timedelta
import socket
import sqlite3
import smtplib
import subprocess
import threading
import time
import webbrowser
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    Response,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    stream_with_context,
    url_for,
)
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash

import banco
import pgcompat
from importar_planilha import importar, importar_seed_se_vazio
from relatorio_tabela_geral import (
    carregar_linhas,
    content_disposition,
    gerar as gerar_tabela_geral,
    montar_grade,
)
from relatorio_cronograma_obras import gerar as gerar_cronograma_obras
from relatorio_tim import gerar as gerar_relatorio_tim
from site_book import gerar_site_book
from versao import NOME, PORTA, VERSAO
from reiniciar_programa import CODIGO_SAIDA_REINICIO, agendar_ajudante
import rede

ROOT = Path(__file__).resolve().parent
app = Flask(__name__, static_folder="static", template_folder="templates")
if os.environ.get("VERCEL") == "1":
    from werkzeug.middleware.proxy_fix import ProxyFix

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
_reinicio_lock = threading.Lock()
_reinicio_pedido = False


def _pasta_em_execucao() -> Path:
    """Pasta do app.py em execução. O .bat faz cd para cá; a URL não escolhe a pasta."""
    return ROOT


def _eh_pasta_rede(pasta: Path) -> bool:
    texto = str(pasta).replace("/", "\\").casefold()
    if "srvestrategic" in texto:
        return True
    if "sistema vortech (acesso restrito)" in texto:
        return True
    if texto.startswith("z:\\vortech\\") or texto.startswith("y:\\vortech\\"):
        return True
    return False


def _pasta_resumida(pasta: Path) -> str:
    partes = pasta.parts
    if len(partes) <= 3:
        return str(pasta)
    return str(Path(partes[0]) / "…" / Path(*partes[-2:]))


def origem_execucao() -> dict:
    """local = OneDrive/Sistemas WEB; rede = Z: ou UNC do servidor."""
    if os.environ.get("VERCEL") == "1":
        return {
            "origem": "internet",
            "rotulo": "Internet",
            "pasta": "",
            "pasta_resumida": "Internet",
        }
    if pgcompat.ativo():
        return {
            "origem": "supabase",
            "rotulo": "Teste local -> Supabase",
            "pasta": str(_pasta_em_execucao()),
            "pasta_resumida": "Supabase",
        }
    pasta = _pasta_em_execucao()
    if _eh_pasta_rede(pasta):
        origem = "rede"
        rotulo = "Rede"
    else:
        origem = "local"
        rotulo = "Neste PC (cópia local — não é a base da equipe)"
    return {
        "origem": origem,
        "rotulo": rotulo,
        "pasta": str(pasta),
        "pasta_resumida": _pasta_resumida(pasta),
    }


app.config["MAX_CONTENT_LENGTH"] = 80 * 1024 * 1024
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
_segredo_sessao = (os.environ.get("VORTECH_SECRET") or "").strip()
if os.environ.get("VERCEL") == "1" and not _segredo_sessao:
    raise RuntimeError("VORTECH_SECRET ausente na internet.")
app.config["SECRET_KEY"] = _segredo_sessao or "vortech-sites-v01-sessao-9d8b7f4a2c6e"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("VERCEL") == "1"
app.config["SESSION_COOKIE_NAME"] = "vortech_sites_sessao"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=14)
app.config["SESSION_REFRESH_EACH_REQUEST"] = True
app.json.ensure_ascii = False


def _email_valido(email: str) -> bool:
    endereco = parseaddr((email or "").strip())[1]
    return bool(endereco and "@" in endereco and "." in endereco.rsplit("@", 1)[-1])


MSG_OUTLOOK_FECHADO = (
    "Abra o Outlook da Estrategic neste PC e tente de novo."
)
MSG_CONTA_ESTRATEGIC = (
    "Não achei a conta Estrategic no Outlook. Contas visíveis: {contas}."
)
MSG_SENDUSING_NAO_GRUDA = (
    "O Outlook não gravou a conta Estrategic como remetente. "
    "Defina essa conta como padrão no Outlook "
    "(Arquivo > Informações > Configurações de conta) e tente de novo. "
    "Não envie com a conta Gmail."
)
MSG_OUTLOOK_BLOQUEIO = (
    "O Outlook precisa estar aberto e permitir envio programático. "
    "Se aparecer um aviso de segurança, clique em Permitir."
)
MSG_ENVIO_POP3 = (
    "O Outlook não conseguiu enviar pela conta Estrategic (POP3). "
    "Se aparecer um aviso de segurança atrás da janela, clique em Permitir."
)
_HRESULT_DISP_E_EXCEPTION = -2147352567
_OL_EXCHANGE = 0
_OL_POP3 = 2
MSG_PYWIN32 = (
    "Falta o pacote pywin32 neste Python. Rode: py -3 -m pip install pywin32"
)
_outlook_sta_lock = threading.Lock()
_outlook_sta_jobs: queue.Queue | None = None
_outlook_sta_thread: threading.Thread | None = None
_MARCA_ESTRATEGIC = ("estrategicengenharia.com.br", "estrategic")
_MARCA_GMAIL = ("gmail.com", "googlemail.com")
_MARCA_LB = ("lbconsultoria", "lbconsu")
_DISPID_SEND_USING_ACCOUNT = 64209
_CAMPOS_CONTA_OUTLOOK = (
    "DisplayName",
    "SmtpAddress",
    "UserName",
)
_PLACEHOLDER_SENHA_SMTP = {
    "",
    "SENHA_OU_TOKEN_DO_SMTP",
    "PREENCHA_COM_SENHA_DE_APP_OU_TOKEN_SMTP",
}


def _carregar_email_config() -> dict:
    config_path = ROOT / "data" / "email_config.json"
    config = {}
    if config_path.is_file():
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Configuração de e-mail inválida: {exc}") from exc
    aliases = {
        "modo": "VORTECH_EMAIL_MODO",
        "host": "VORTECH_SMTP_HOST",
        "port": "VORTECH_SMTP_PORT",
        "user": "VORTECH_SMTP_USER",
        "password": "VORTECH_SMTP_PASSWORD",
        "from_email": "VORTECH_SMTP_FROM_EMAIL",
        "from_name": "VORTECH_SMTP_FROM_NAME",
        "security": "VORTECH_SMTP_SECURITY",
    }
    for chave, variavel in aliases.items():
        if os.getenv(variavel):
            config[chave] = os.environ[variavel]
    if not config.get("from_email") and config.get("from"):
        config["from_email"] = parseaddr(str(config["from"]))[1]
    config["from_name"] = str(config.get("from_name") or "VORTECH_SITES_ADM").strip()
    config["from_email"] = str(config.get("from_email") or "").strip()
    config["user"] = str(config.get("user") or "").strip()
    config["password"] = str(config.get("password") or "")
    config["host"] = str(config.get("host") or "").strip()
    modo = str(config.get("modo") or "outlook").strip().lower()
    if modo not in {"outlook", "smtp", "auto"}:
        modo = "outlook"
    config["modo"] = modo
    try:
        config["port"] = int(config.get("port") or 587)
    except (TypeError, ValueError) as exc:
        raise ValueError("A porta SMTP configurada é inválida.") from exc
    config["security"] = str(config.get("security") or "starttls").strip().lower()
    if config["security"] not in {"starttls", "ssl", "none"}:
        raise ValueError("Use starttls, ssl ou none no campo security do SMTP.")
    return config


def _senha_smtp_preenchida(config: dict) -> bool:
    senha = str(config.get("password") or "").strip()
    return bool(senha) and senha not in _PLACEHOLDER_SENHA_SMTP


def _modo_envio(config: dict) -> str:
    modo = config.get("modo") or "outlook"
    if modo == "auto":
        modo = "smtp" if _senha_smtp_preenchida(config) else "outlook"
    if modo == "smtp" and not _senha_smtp_preenchida(config):
        return "outlook"
    return modo


def _corpo_email_acesso(
    nome: str,
    login: str,
    senha: str,
    *,
    senha_provisoria: bool,
) -> str:
    orientacao = (
        "No primeiro acesso, o sistema solicitará a troca dessa senha.\n"
        if senha_provisoria
        else "Esta é a senha permanente do administrador e não foi alterada neste teste.\n"
    )
    rotulo_senha = "Senha provisória" if senha_provisoria else "Senha"
    return (
        f"Olá, {nome}.\n\n"
        "Seu acesso ao Vortech Sites foi preparado:\n"
        f"Login: {login}\n"
        f"{rotulo_senha}: {senha}\n\n"
        f"{orientacao}"
        "Por segurança, não compartilhe estas credenciais.\n"
    )


def _hresult_com(exc: BaseException):
    valor = getattr(exc, "hresult", None)
    if valor is not None:
        try:
            return int(valor)
        except (TypeError, ValueError):
            pass
    args = getattr(exc, "args", None) or ()
    if args:
        try:
            return int(args[0])
        except (TypeError, ValueError):
            return None
    return None


def _texto_com(exc: BaseException) -> str:
    texto = " ".join(str(parte) for parte in getattr(exc, "args", ()) if parte)
    return texto or str(exc)


def _trecho_tecnico(exc: BaseException) -> str:
    partes = [type(exc).__name__]
    texto = _texto_com(exc)
    if texto:
        partes.append(texto[:180])
    hresult = _hresult_com(exc)
    if hresult is not None:
        partes.append(f"HRESULT={hresult}")
    return " — ".join(partes)


def _log_outlook(contexto: str, exc: BaseException | None = None) -> None:
    if exc is None:
        print(f"[vortech-email] {contexto}", flush=True)
        return
    print(f"[vortech-email] {contexto}: {exc!r}", flush=True)
    traceback.print_exc()


def _parece_bloqueio_outlook(exc: BaseException) -> bool:
    texto_l = _texto_com(exc).lower()
    hresult = _hresult_com(exc)
    if hresult in {
        -2147467260,  # E_ABORT / usuário negou
        -2147221229,  # MAPI_E_USER_CANCEL
    }:
        return True
    return any(
        p in texto_l
        for p in (
            "programmatic access",
            "object model guard",
            "acesso programático",
            "usuário negou",
            "user denied",
            "mapi_e_user_cancel",
        )
    )


def _scode_outlook(exc: BaseException):
    args = getattr(exc, "args", None) or ()
    if len(args) >= 3 and isinstance(args[2], (tuple, list)) and args[2]:
        try:
            return int(args[2][0])
        except (TypeError, ValueError):
            return None
    return None


def _parece_erro_4096(exc: BaseException) -> bool:
    if _scode_outlook(exc) == 4096:
        return True
    if _hresult_com(exc) == _HRESULT_DISP_E_EXCEPTION:
        return True
    texto = _texto_com(exc).lower()
    return "interfaces para troca de mensagens" in texto or (
        "4096" in texto and "outlook" in texto
    )


def _msg_falha_envio(exc: BaseException) -> str:
    if _parece_bloqueio_outlook(exc):
        return MSG_OUTLOOK_BLOQUEIO
    if _parece_erro_4096(exc):
        return MSG_ENVIO_POP3
    return f"Falha no Outlook ao enviar o e-mail. ({_trecho_tecnico(exc)})"


def _msg_falha_com(frase: str, exc: BaseException) -> str:
    if _parece_bloqueio_outlook(exc):
        return MSG_OUTLOOK_BLOQUEIO
    return f"{frase} ({_trecho_tecnico(exc)})"


def _sta_worker_outlook() -> None:
    import pythoncom

    pythoncom.CoInitialize()
    try:
        while True:
            job = _outlook_sta_jobs.get()
            if job is None:
                break
            fn, reply = job
            try:
                reply.put((True, fn()))
            except Exception as exc:
                print(f"[vortech-email] STA: {exc!r}", flush=True)
                traceback.print_exc()
                reply.put((False, exc))
    finally:
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def _rodar_na_sta_outlook(fn):
    """Outlook é STA; o worker do Flask pode ser outra apartment e quebrar o COM."""
    global _outlook_sta_jobs, _outlook_sta_thread
    with _outlook_sta_lock:
        if (
            _outlook_sta_jobs is None
            or _outlook_sta_thread is None
            or not _outlook_sta_thread.is_alive()
        ):
            _outlook_sta_jobs = queue.Queue()
            _outlook_sta_thread = threading.Thread(
                target=_sta_worker_outlook,
                name="vortech-outlook-sta",
                daemon=True,
            )
            _outlook_sta_thread.start()
    reply: queue.Queue = queue.Queue()
    _outlook_sta_jobs.put((fn, reply))
    try:
        ok, resultado = reply.get(timeout=90)
    except queue.Empty as exc:
        raise ValueError(
            "O Outlook não respondeu a tempo. Confira se a janela do Outlook está aberta."
        ) from exc
    if ok:
        return resultado
    raise resultado


def _conectar_outlook():
    try:
        import win32com.client
    except ImportError as exc:
        raise ValueError(MSG_PYWIN32) from exc
    try:
        outlook = win32com.client.GetActiveObject("Outlook.Application")
        _log_outlook("anexado ao Outlook já aberto (GetActiveObject)")
    except Exception as exc_active:
        _log_outlook("GetActiveObject falhou", exc_active)
        detalhe_active = _trecho_tecnico(exc_active)
        try:
            outlook = win32com.client.Dispatch("Outlook.Application")
            _log_outlook("Dispatch após GetActiveObject falhar")
        except Exception as exc_disp:
            _log_outlook("Dispatch também falhou", exc_disp)
            raise ValueError(
                f"{MSG_OUTLOOK_FECHADO} ({_trecho_tecnico(exc_disp)})"
            ) from exc_disp
        try:
            n_contas = int(outlook.Session.Accounts.Count)
        except Exception as exc_sess:
            _log_outlook("Dispatch sem Session/Accounts", exc_sess)
            raise ValueError(
                f"{MSG_OUTLOOK_FECHADO} (GetActiveObject: {detalhe_active})"
            ) from exc_sess
        if n_contas <= 0:
            raise ValueError(
                f"{MSG_OUTLOOK_FECHADO} (GetActiveObject: {detalhe_active})"
            )
    try:
        _ = outlook.Session.Accounts.Count
    except Exception as exc:
        _log_outlook("Session após anexar", exc)
        raise ValueError(
            _msg_falha_com("Falha no Outlook ao ler as contas.", exc)
        ) from exc
    return outlook


def _str_com(valor) -> str:
    try:
        return str(valor or "").strip()
    except Exception:
        return ""


def _campos_conta_outlook(conta) -> dict[str, str]:
    """Identificação da conta (sem senha). SmtpAddress pode vir vazio em POP3."""
    campos: dict[str, str] = {}
    if conta is None:
        return campos
    for attr in _CAMPOS_CONTA_OUTLOOK:
        try:
            campos[attr] = _str_com(getattr(conta, attr, ""))
        except Exception:
            campos[attr] = ""
    try:
        campos["DeliveryStore"] = _str_com(conta.DeliveryStore.DisplayName)
    except Exception:
        campos["DeliveryStore"] = ""
    try:
        usuario = conta.CurrentUser
        campos["CurrentUser.Name"] = _str_com(getattr(usuario, "Name", ""))
        campos["CurrentUser.Address"] = _str_com(getattr(usuario, "Address", ""))
        entrada = usuario.AddressEntry
        campos["AddressEntry.Name"] = _str_com(getattr(entrada, "Name", ""))
        campos["AddressEntry.Address"] = _str_com(getattr(entrada, "Address", ""))
        try:
            exchange = entrada.GetExchangeUser()
            if exchange:
                campos["Exchange.PrimarySmtp"] = _str_com(
                    getattr(exchange, "PrimarySmtpAddress", "")
                )
        except Exception:
            pass
    except Exception:
        pass
    return campos


def _texto_conta_outlook(conta) -> str:
    return " ".join(_campos_conta_outlook(conta).values()).casefold()


def _rotulo_conta_outlook(conta) -> str:
    campos = _campos_conta_outlook(conta)
    for chave in ("DisplayName", "SmtpAddress", "UserName", "DeliveryStore"):
        valor = campos.get(chave) or ""
        if valor:
            return valor
    return "(sem nome)"


def _endereco_conta_outlook(conta, fallback: str = "") -> str:
    campos = _campos_conta_outlook(conta)
    for chave in (
        "SmtpAddress",
        "UserName",
        "CurrentUser.Address",
        "AddressEntry.Address",
        "Exchange.PrimarySmtp",
        "DisplayName",
    ):
        valor = campos.get(chave) or ""
        if "@" in valor and not valor.startswith("/"):
            return valor
    return (fallback or "").strip()


def _parece_gmail(texto: str) -> bool:
    baixo = (texto or "").casefold()
    return any(marca in baixo for marca in _MARCA_GMAIL)


def _parece_lb(texto: str) -> bool:
    baixo = (texto or "").casefold()
    return any(marca in baixo for marca in _MARCA_LB)


def _parece_estrategic(texto: str) -> bool:
    baixo = (texto or "").casefold()
    if _parece_gmail(baixo) or _parece_lb(baixo):
        return False
    return any(marca in baixo for marca in _MARCA_ESTRATEGIC)


def _listar_contas_outlook(session) -> list[tuple[object, dict[str, str]]]:
    contas = []
    accounts = session.Accounts
    for indice in range(1, int(accounts.Count) + 1):
        conta = accounts.Item(indice)
        contas.append((conta, _campos_conta_outlook(conta)))
    return contas


def _achar_conta_estrategic(session, from_email: str):
    alvo = (from_email or "").strip().casefold()
    exatas = []
    dominio = []
    visiveis = []
    for conta, campos in _listar_contas_outlook(session):
        texto = " ".join(campos.values())
        visiveis.append(_rotulo_conta_outlook(conta))
        if _parece_gmail(texto) or _parece_lb(texto):
            continue
        if not _parece_estrategic(texto):
            continue
        smtp = (campos.get("SmtpAddress") or "").strip()
        user = (campos.get("UserName") or "").strip()
        display = (campos.get("DisplayName") or "").strip()
        if alvo and alvo in (
            smtp.casefold(),
            user.casefold(),
            display.casefold(),
            texto.casefold(),
        ):
            exatas.append(conta)
        else:
            dominio.append(conta)
    if exatas:
        return exatas[0]
    if dominio:
        return dominio[0]
    detalhe = ", ".join(visiveis) if visiveis else "(nenhuma)"
    raise ValueError(MSG_CONTA_ESTRATEGIC.format(contas=detalhe))


def _grudar_send_using_account(mail, conta) -> None:
    """SendUsingAccount = conta no Python não gruda; PROPERTYPUTREF (DISPID 64209) sim."""
    import pythoncom

    try:
        mail.SendUsingAccount = conta
    except Exception:
        pass
    ole = getattr(mail, "_oleobj_", None)
    if ole is not None:
        try:
            ole.Invoke(
                _DISPID_SEND_USING_ACCOUNT,
                0,
                pythoncom.DISPATCH_PROPERTYPUTREF,
                False,
                conta,
            )
        except Exception:
            try:
                ole.Invoke(
                    *(
                        _DISPID_SEND_USING_ACCOUNT,
                        0,
                        8,
                        0,
                        conta,
                    )
                )
            except Exception:
                pass
    try:
        mail.PropertyAccessor.SetProperty(
            "http://schemas.microsoft.com/mapi/proptag/0x11100300",
            conta,
        )
    except Exception:
        pass
    try:
        mail.Application.Session.SendUsingAccount = conta
    except Exception:
        pass


def _conta_send_using(mail):
    try:
        return mail.SendUsingAccount
    except Exception:
        return None


def _tipo_conta_outlook(conta):
    try:
        return int(conta.AccountType)
    except Exception:
        return None


def _pode_on_behalf(conta) -> bool:
    """SentOnBehalfOfName em POP3/IMAP estoura Send() com Outlook 4096."""
    tipo = _tipo_conta_outlook(conta)
    if tipo == _OL_POP3:
        return False
    return tipo == _OL_EXCHANGE


def _limpar_on_behalf_outlook(mail) -> None:
    for attr in ("SentOnBehalfOfName", "SenderName"):
        try:
            setattr(mail, attr, "")
        except Exception:
            pass
    for tag in (
        "http://schemas.microsoft.com/mapi/proptag/0x0042001F",
        "http://schemas.microsoft.com/mapi/proptag/0x0C1A001F",
    ):
        try:
            mail.PropertyAccessor.SetProperty(tag, "")
        except Exception:
            pass


def _aplicar_nome_exibicao_outlook(mail, from_name: str) -> None:
    if not from_name:
        return
    try:
        mail.SentOnBehalfOfName = from_name
    except Exception:
        pass
    try:
        mail.SenderName = from_name
    except Exception:
        pass
    for tag in (
        "http://schemas.microsoft.com/mapi/proptag/0x0042001F",  # PR_SENT_REPRESENTING_NAME
        "http://schemas.microsoft.com/mapi/proptag/0x0C1A001F",  # PR_SENDER_NAME
    ):
        try:
            mail.PropertyAccessor.SetProperty(tag, from_name)
        except Exception:
            pass


def _confirmar_remetente_estrategic(mail, conta_esperada, from_email: str) -> str:
    usada = _conta_send_using(mail)
    if usada is None:
        raise ValueError(MSG_SENDUSING_NAO_GRUDA)
    texto_usada = _texto_conta_outlook(usada)
    if _parece_gmail(texto_usada) or _parece_lb(texto_usada):
        raise ValueError(MSG_SENDUSING_NAO_GRUDA)
    if _parece_estrategic(texto_usada):
        return _endereco_conta_outlook(usada, from_email)
    texto_esperada = _texto_conta_outlook(conta_esperada)
    if _parece_estrategic(texto_esperada) and not (
        _parece_gmail(texto_esperada) or _parece_lb(texto_esperada)
    ):
        # POP3: SmtpAddress do item pode vir vazio; a conta escolhida é a Estrategic.
        return _endereco_conta_outlook(conta_esperada, from_email)
    raise ValueError(MSG_SENDUSING_NAO_GRUDA)


def _aplicar_remetente_outlook(mail, from_name: str, from_email: str):
    session = mail.Application.Session
    conta = _achar_conta_estrategic(session, from_email)
    _grudar_send_using_account(mail, conta)
    if _pode_on_behalf(conta):
        _aplicar_nome_exibicao_outlook(mail, from_name)
    else:
        _limpar_on_behalf_outlook(mail)
    endereco = _confirmar_remetente_estrategic(mail, conta, from_email)
    return conta, endereco


def _preparar_item_outlook(mail, conta, from_email: str) -> None:
    _grudar_send_using_account(mail, conta)
    if not _pode_on_behalf(conta):
        _limpar_on_behalf_outlook(mail)
    _confirmar_remetente_estrategic(mail, conta, from_email)
    try:
        mail.Save()
    except Exception as exc:
        _log_outlook("Save", exc)
        raise ValueError(
            _msg_falha_com("Falha no Outlook ao gravar o rascunho.", exc)
        ) from exc
    _grudar_send_using_account(mail, conta)
    if not _pode_on_behalf(conta):
        _limpar_on_behalf_outlook(mail)
    _confirmar_remetente_estrategic(mail, conta, from_email)


def _enviar_item_outlook(mail, conta, from_email: str) -> None:
    try:
        mail.Send()
        return
    except Exception as primeiro:
        _log_outlook("Send", primeiro)
        if not _parece_erro_4096(primeiro):
            raise ValueError(_msg_falha_envio(primeiro)) from primeiro
        _log_outlook("Send 4096: tentando de novo sem SentOnBehalfOfName")
        _limpar_on_behalf_outlook(mail)
        _preparar_item_outlook(mail, conta, from_email)
        try:
            mail.Send()
        except Exception as segundo:
            _log_outlook("Send retry", segundo)
            raise ValueError(_msg_falha_envio(segundo)) from segundo


def _enviar_via_outlook(
    destinatario: str,
    assunto: str,
    corpo: str,
    *,
    from_name: str,
    from_email: str,
) -> None:
    def _job():
        outlook = _conectar_outlook()
        try:
            mail = outlook.CreateItem(0)  # olMailItem
        except Exception as exc:
            _log_outlook("CreateItem", exc)
            raise ValueError(
                _msg_falha_com("Falha no Outlook ao criar a mensagem.", exc)
            ) from exc
        try:
            conta, _endereco = _aplicar_remetente_outlook(mail, from_name, from_email)
        except ValueError:
            raise
        except Exception as exc:
            _log_outlook("SendUsingAccount", exc)
            raise ValueError(
                _msg_falha_com("Falha no Outlook ao gravar o remetente Estrategic.", exc)
            ) from exc
        mail.To = destinatario
        mail.Subject = assunto
        mail.Body = corpo
        try:
            _preparar_item_outlook(mail, conta, from_email)
        except ValueError:
            raise
        except Exception as exc:
            _log_outlook("preparar item", exc)
            raise ValueError(
                _msg_falha_com("Falha no Outlook ao gravar o remetente Estrategic.", exc)
            ) from exc
        _enviar_item_outlook(mail, conta, from_email)

    try:
        _rodar_na_sta_outlook(_job)
    except ValueError as exc:
        _log_outlook("envio ValueError", exc)
        raise
    except Exception as exc:
        _log_outlook("envio COM", exc)
        raise ValueError(_msg_falha_envio(exc)) from exc


def _enviar_via_smtp(
    destinatario: str,
    assunto: str,
    corpo: str,
    config: dict,
) -> None:
    if not config.get("host") or not config.get("from_email"):
        raise ValueError(
            "SMTP não configurado. Com senha vazia o envio usa o Outlook. "
            "Preencha password em data/email_config.json só se for usar SMTP."
        )
    if not _senha_smtp_preenchida(config):
        raise ValueError(
            "SMTP sem senha. O envio usa o Outlook; deixe modo=outlook em "
            "data/email_config.json."
        )
    msg = EmailMessage()
    msg["Subject"] = assunto
    msg["From"] = formataddr((config["from_name"], config["from_email"]))
    msg["To"] = destinatario
    msg.set_content(corpo)
    smtp_cls = smtplib.SMTP_SSL if config["security"] == "ssl" else smtplib.SMTP
    with smtp_cls(config["host"], config["port"], timeout=20) as smtp:
        if config["security"] == "starttls":
            smtp.ehlo()
            smtp.starttls()
            smtp.ehlo()
        smtp.login(config.get("user") or config["from_email"], config["password"])
        smtp.send_message(msg)


def _enviar_email_acesso(
    destinatario: str,
    nome: str,
    login: str,
    senha: str,
    *,
    senha_provisoria: bool = True,
) -> None:
    config = _carregar_email_config()
    assunto = "Acesso ao Vortech Sites"
    corpo = _corpo_email_acesso(
        nome, login, senha, senha_provisoria=senha_provisoria
    )
    if _modo_envio(config) == "smtp":
        _enviar_via_smtp(destinatario, assunto, corpo, config)
        return
    _enviar_via_outlook(
        destinatario,
        assunto,
        corpo,
        from_name=config["from_name"],
        from_email=config["from_email"],
    )


@app.context_processor
def _inject_origem():
    return {"origem_info": origem_execucao()}


@app.errorhandler(Exception)
def _erro_api(exc):
    if isinstance(exc, HTTPException):
        return exc
    traceback.print_exc()
    if request.path.startswith("/api/"):
        return jsonify(ok=False, erro="Não consegui responder agora. Clique em Atualizar."), 500
    return ("Erro interno.", 500)


@app.before_request
def _exigir_login():
    uid = session.get("usuario_id")
    if uid:
        banco.definir_contexto(usuario_id=int(uid), modo="")
    elif request.endpoint == "login":
        banco.definir_contexto(modo="login")
    else:
        banco.definir_contexto()
    if request.endpoint in {"login", "static", "api_link_acesso", "api_origem"}:
        return None
    usuario_id = session.get("usuario_id")
    usuario = banco.get_usuario(int(usuario_id)) if usuario_id else None
    if not usuario or not int(usuario.get("ativo") or 0):
        session.clear()
        if request.path.startswith("/api/"):
            return jsonify(ok=False, erro="Sessão expirada. Entre novamente."), 401
        return redirect(url_for("login"))
    g.usuario = usuario
    session.permanent = True
    deve_trocar = banco.usuario_precisa_trocar_senha(usuario)
    if deve_trocar and request.endpoint not in {"trocar_senha", "logout"}:
        if request.path.startswith("/api/"):
            return jsonify(
                ok=False,
                erro="Altere sua senha para continuar.",
                deve_trocar_senha=True,
            ), 403
        return redirect(url_for("trocar_senha"))
    negado = _resposta_permissao(usuario)
    if negado is not None:
        return negado
    return None


_ESCRITA_ENDPOINT = {
    "api_criar_usuario": "usuarios",
    "api_atualizar_usuario": "usuarios",
    "api_excluir_usuario": "usuarios",
    "api_enviar_acesso_usuario": "usuarios",
    "api_nova_linha": "sites",
    "api_excluir_site": "sites",
    "api_patch_site": "sites",
    "api_patch_celula": "sites",
    "api_salvar_etapas": "sites",
    "api_put_sla_rollout": "sites",
    "api_upload_doc": "docs",
    "api_status_doc": "docs",
    "api_email_acionamento": "docs",
    "api_del_doc": "docs",
    "api_site_book": "docs",
    "api_docs_sync_storage_pendentes": "docs",
    "api_docs_sync_storage": "docs",
    "api_put_financeiro": "financeiro",
    "api_upload_comprovante_fin": "financeiro",
    "api_del_comprovante_fin": "financeiro",
    "api_importar": "importar",
    "api_enviar_chat": "sites",
    "api_apagar_chat": "sites",
    "api_publicar_aviso": "sites",
}
_LEITURA_ENDPOINT = {
    "api_dashboard": "painel",
    "api_sites": "sites",
    "api_visao_geral": "visao-geral",
    "api_documentacao": "docs",
    "api_financeiro_lista": "financeiro",
    "api_get_financeiro": "financeiro",
    "api_rollout": "rollout",
    "api_usuarios": "usuarios",
}
_GERAR_ENDPOINT = {
    "api_relatorio_tabela_geral",
    "api_relatorio_tim",
    "api_relatorio_cronograma_obras",
}
_LEITURA_FICHA = ("sites", "docs", "financeiro")


def _erro_acesso(mensagem: str, codigo: int = 403):
    return jsonify(ok=False, erro=mensagem), codigo


def _cliente_bloqueado(site_id: int):
    cliente = banco.cliente_do_site_id(site_id)
    if cliente is None:
        return None
    if cliente not in banco.clientes_permitidos(g.usuario):
        return _erro_acesso("Site não encontrado.", 404)
    return None


def _resposta_permissao(usuario):
    endpoint = request.endpoint or ""
    if endpoint in _ESCRITA_ENDPOINT:
        item = _ESCRITA_ENDPOINT[endpoint]
        if not banco.usuario_pode_escrever(usuario, item):
            return _erro_acesso("Você não pode alterar esta parte.")
    elif endpoint in _GERAR_ENDPOINT:
        if not banco.usuario_pode_escrever(usuario, "relatorios"):
            return _erro_acesso("Você não pode alterar esta parte.")
    elif endpoint in _LEITURA_ENDPOINT:
        item = _LEITURA_ENDPOINT[endpoint]
        if not banco.usuario_pode_ler(usuario, item):
            return _erro_acesso("Você não pode abrir esta parte.")
    elif endpoint == "api_site":
        if not any(banco.usuario_pode_ler(usuario, item) for item in _LEITURA_FICHA):
            return _erro_acesso("Você não pode abrir esta parte.")
    elif endpoint == "api_arquivo":
        if not (
            banco.usuario_pode_ler(usuario, "docs")
            or banco.usuario_pode_ler(usuario, "financeiro")
        ):
            return _erro_acesso("Você não pode abrir esta parte.")
    site_id = (request.view_args or {}).get("site_id")
    if site_id is not None:
        bloqueio = _cliente_bloqueado(int(site_id))
        if bloqueio is not None:
            return bloqueio
    if endpoint == "api_del_doc":
        doc_id = (request.view_args or {}).get("doc_id")
        if doc_id is not None:
            ligado = banco.site_id_documento(int(doc_id))
            if ligado is not None:
                bloqueio = _cliente_bloqueado(ligado)
                if bloqueio is not None:
                    return bloqueio
    if endpoint == "api_arquivo":
        rel = (request.view_args or {}).get("rel") or ""
        ligado = banco.site_id_por_caminho(str(rel))
        if ligado is not None:
            bloqueio = _cliente_bloqueado(ligado)
            if bloqueio is not None:
                return bloqueio
    return None


def somente_admin(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        usuario = getattr(g, "usuario", None)
        if not usuario or usuario.get("login", "").casefold() != "adm":
            return jsonify(ok=False, erro="Acesso exclusivo do usuário adm."), 403
        return func(*args, **kwargs)

    return wrapper


@app.after_request
def _gravar_base_internet(resp):
    if pgcompat.ativo():
        return resp
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return resp
    if resp.status_code >= 400:
        return resp
    try:
        import ponte

        if os.environ.get("VERCEL") == "1":
            ponte.exportar_fila(Path(banco.DB_PATH))
        elif ponte.base_da_rede(Path(banco.DB_PATH)):
            ponte.pedir_ciclo()
    except Exception as exc:
        print(f"Ponte rede/internet: {exc}", flush=True)
    return resp


@app.after_request
def _sem_cache(resp):
    if request.path in {"/", "/login"} or request.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-store, max-age=0"
        resp.headers["Pragma"] = "no-cache"
    return resp


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("usuario_id"):
        usuario = banco.get_usuario(int(session["usuario_id"]))
        if usuario and int(usuario.get("ativo") or 0):
            if banco.usuario_precisa_trocar_senha(usuario):
                return redirect(url_for("trocar_senha"))
            return redirect(url_for("index"))
        session.clear()
    erro = ""
    login_informado = ""
    if request.method == "POST":
        login_informado = (request.form.get("login") or "").strip()
        senha = request.form.get("senha") or ""
        usuario = banco.get_usuario_por_login(login_informado)
        if (
            usuario
            and int(usuario.get("ativo") or 0)
            and check_password_hash(usuario["senha_hash"], senha)
        ):
            session.clear()
            session.permanent = True
            session["usuario_id"] = int(usuario["id"])
            banco.definir_contexto(usuario_id=int(usuario["id"]), modo="")
            if banco.usuario_precisa_trocar_senha(usuario, senha_digitada=senha):
                banco.marcar_deve_trocar_senha(int(usuario["id"]))
                return redirect(url_for("trocar_senha"))
            return redirect(url_for("index"))
        erro = "Usuário ou senha inválidos."
    return render_template("login.html", erro=erro, login=login_informado, versao=VERSAO)


@app.get("/api/link-acesso")
def api_link_acesso():
    """Hostname, IP e porta da LAN — sem senha. Usado na tela de login."""
    dados = rede.dados_acesso()
    dados["ok"] = True
    dados["rede"] = rede.modo_rede()
    dados.update(origem_execucao())
    return jsonify(dados)


@app.get("/api/origem")
def api_origem():
    """Pasta de onde o Flask subiu: local (OneDrive) ou rede (Z:/UNC)."""
    dados = origem_execucao()
    dados["ok"] = True
    return jsonify(dados)


@app.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


def _sair_para_reiniciar() -> None:
    """Dá tempo da resposta chegar e encerra só este processo (código 5)."""
    time.sleep(0.9)
    os._exit(CODIGO_SAIDA_REINICIO)


@app.post("/api/reiniciar-programa")
def api_reiniciar_programa():
    """Fecha este programa e deixa o ajudante abrir o mesmo atalho de novo.

    Não apaga sessão, usuários nem a base. Quem só lê também pode usar.
    """
    if os.environ.get("VERCEL") == "1":
        return jsonify(ok=True, recarregar=True)
    global _reinicio_pedido
    with _reinicio_lock:
        if not _reinicio_pedido:
            try:
                agendar_ajudante(ROOT, PORTA, os.getpid())
            except OSError:
                return jsonify(ok=False, erro="Não consegui abrir o sistema de novo."), 500
            _reinicio_pedido = True
    threading.Thread(
        target=_sair_para_reiniciar,
        daemon=True,
        name="reiniciar-programa",
    ).start()
    return jsonify(ok=True)


@app.route("/trocar-senha", methods=["GET", "POST"])
def trocar_senha():
    usuario = g.usuario
    if not banco.usuario_precisa_trocar_senha(usuario):
        return redirect(url_for("index"))
    erro = ""
    if request.method == "POST":
        senha_atual = request.form.get("senha_atual") or ""
        nova_senha = request.form.get("nova_senha") or ""
        confirmar_senha = request.form.get("confirmar_senha") or ""
        if nova_senha != confirmar_senha:
            erro = "A confirmação da nova senha não confere."
        else:
            try:
                banco.trocar_senha_primeiro_acesso(
                    int(usuario["id"]), senha_atual, nova_senha
                )
            except ValueError as exc:
                erro = str(exc)
            except Exception:
                app.logger.exception("Erro ao alterar senha no primeiro acesso")
                erro = "Não foi possível salvar a nova senha agora. Tente novamente."
            else:
                atualizado = banco.get_usuario(int(usuario["id"]))
                if atualizado and not banco.usuario_precisa_trocar_senha(atualizado):
                    g.usuario = atualizado
                    session["usuario_id"] = int(atualizado["id"])
                    session.modified = True
                    return redirect(url_for("index"))
                erro = "A alteração de senha não foi confirmada. Tente novamente."
    return render_template(
        "trocar_senha.html", erro=erro, usuario=usuario, versao=VERSAO
    )


@app.get("/")
def index():
    acessos = banco.acessos_de(g.usuario)
    return render_template(
        "index.html",
        versao=VERSAO,
        nome=NOME,
        usuario=g.usuario,
        is_admin=banco._eh_conta_admin(g.usuario),
        acessos=acessos,
        itens_menu=banco.ITENS_MENU,
        sem_escrita=[
            chave
            for chave, item in acessos["menu"].items()
            if not (item["leitura"] and item["escrita"])
        ],
        sem_clientes=[nome for nome in banco.CLIENTES_ACESSO if nome not in acessos["clientes"]],
    )


@app.get("/api/meta")
def api_meta():
    origem = origem_execucao()
    return jsonify(
        ok=True,
        versao=VERSAO,
        nome=NOME,
        tipos_documento=banco.TIPOS_DOCUMENTO,
        etapas=[
            {
                "chave": k,
                "nome": banco.nome_exibicao_etapa(k, n),
                "so_real": k in banco.ETAPAS_SO_REAL,
                "envio_assinatura": k in banco.ETAPAS_ENVIO_ASSINATURA,
                "rotulos": (
                    {}
                    if k in banco.ETAPAS_SO_REAL
                    else {
                        "planejado": banco.rotulo_campo_etapa(k, "planejado", nome=n),
                        "real": banco.rotulo_campo_etapa(k, "real", nome=n),
                    }
                ),
            }
            for k, n in banco.ETAPAS_KEYS
        ],
        usuario={
            "id": g.usuario["id"],
            "login": g.usuario["login"],
            "nome": g.usuario["nome"],
            "is_admin": banco._eh_conta_admin(g.usuario),
            "pode_gravar": banco.usuario_pode_gravar(g.usuario),
            "acessos": banco.acessos_de(g.usuario),
        },
        origem=origem["origem"],
        pasta=origem["pasta"],
        origem_rotulo=origem["rotulo"],
        pasta_resumida=origem["pasta_resumida"],
    )


@app.get("/api/usuarios")
def api_usuarios():
    return jsonify(ok=True, usuarios=banco.listar_usuarios())


@app.post("/api/usuarios")
def api_criar_usuario():
    body = request.get_json(silent=True) or {}
    if not _email_valido(body.get("email") or ""):
        return jsonify(ok=False, erro="Informe um e-mail válido para o usuário."), 400
    try:
        usuario = banco.criar_usuario(
            login=body.get("login") or "",
            senha=body.get("senha") or "",
            nome=body.get("nome") or "",
            email=body.get("email") or "",
            is_admin=False,
            papel="usuario",
            pode_gravar=body.get("pode_gravar", True),
            acessos=body.get("acessos") if isinstance(body.get("acessos"), dict) else None,
        )
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    publico = banco.usuario_publico(usuario) or {}
    return jsonify(ok=True, usuario=publico), 201


@app.patch("/api/usuarios/<int:usuario_id>")
def api_atualizar_usuario(usuario_id: int):
    body = request.get_json(silent=True) or {}
    body = {
        k: v
        for k, v in body.items()
        if k in {"login", "nome", "email", "senha", "ativo", "pode_gravar", "acessos"}
    }
    if "email" in body and not _email_valido(body.get("email") or ""):
        return jsonify(ok=False, erro="Informe um e-mail válido para o usuário."), 400
    atual = banco.get_usuario(usuario_id)
    if not atual:
        return jsonify(ok=False, erro="Usuário não encontrado."), 404
    if usuario_id == int(g.usuario["id"]):
        if body.get("ativo") is False:
            return jsonify(ok=False, erro="Você não pode desativar o próprio acesso."), 400
    try:
        usuario = banco.atualizar_usuario(usuario_id, body)
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    if not usuario:
        return jsonify(ok=False, erro="Usuário não encontrado."), 404
    publico = banco.usuario_publico(usuario) or {}
    return jsonify(ok=True, usuario=publico)


@app.delete("/api/usuarios/<int:usuario_id>")
def api_excluir_usuario(usuario_id: int):
    if usuario_id == int(g.usuario["id"]):
        return jsonify(ok=False, erro="Você não pode deletar o próprio acesso."), 400
    try:
        apagou = banco.excluir_usuario(usuario_id)
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    if not apagou:
        return jsonify(ok=False, erro="Usuário não encontrado."), 404
    return jsonify(ok=True)


@app.post("/api/usuarios/<int:usuario_id>/enviar-acesso")
def api_enviar_acesso_usuario(usuario_id: int):
    usuario = banco.get_usuario(usuario_id)
    if not usuario:
        return jsonify(ok=False, erro="Usuário não encontrado."), 404
    email = (usuario.get("email") or "").strip()
    is_adm = usuario["login"].casefold() == "adm"
    if not _email_valido(email):
        mensagem = (
            "Cadastre o e-mail do adm."
            if is_adm
            else "Cadastre um e-mail válido para este usuário antes de enviar."
        )
        return jsonify(ok=False, erro=mensagem), 400
    senha_envio = "adm@1111" if is_adm else banco.senha_provisoria_padrao(
        usuario["login"]
    )
    try:
        _enviar_email_acesso(
            email,
            usuario.get("nome") or usuario["login"],
            usuario["login"],
            senha_envio,
            senha_provisoria=not is_adm,
        )
        if not is_adm:
            banco.redefinir_senha_provisoria(usuario_id, senha_envio)
    except ValueError as exc:
        _log_outlook("api enviar-acesso", exc)
        return jsonify(ok=False, erro=str(exc)), 400
    except (OSError, smtplib.SMTPException) as exc:
        _log_outlook("api enviar-acesso SMTP", exc)
        return jsonify(ok=False, erro=f"Não foi possível enviar o e-mail: {exc}"), 502
    return jsonify(ok=True, mensagem=f"E-mail de acesso enviado para {email}.")


@app.get("/api/aviso")
def api_aviso():
    dados = banco.aviso_para_usuario(int(g.usuario["id"]))
    dados["ok"] = True
    return jsonify(dados)


@app.post("/api/aviso/visto")
def api_aviso_visto():
    """Grava que esta pessoa já tratou o aviso atual. Vale depois de fechar a janela."""
    corpo = request.get_json(silent=True) or {}
    try:
        aviso_id = int(corpo.get("id") or 0)
    except (TypeError, ValueError):
        aviso_id = 0
    atual = banco.ler_aviso()
    if aviso_id and aviso_id == int(atual.get("id") or 0):
        try:
            banco.marcar_aviso_visto(int(g.usuario["id"]), aviso_id)
        except sqlite3.Error:
            traceback.print_exc()
    return jsonify(ok=True)


@app.post("/api/aviso")
@somente_admin
def api_publicar_aviso():
    dados = banco.publicar_aviso(int(g.usuario["id"]))
    dados["ok"] = True
    return jsonify(dados)


@app.get("/api/chat")
def api_chat():
    dados = banco.painel_chat(int(g.usuario["id"]))
    dados["ok"] = True
    return jsonify(dados)


@app.post("/api/chat")
def api_enviar_chat():
    imagem = request.files.get("imagem") or request.files.get("arquivo")
    if not imagem:
        # multipart às vezes chega só no form; tenta nomes comuns
        for chave in request.files:
            cand = request.files.get(chave)
            if cand and (cand.mimetype or "").startswith("image/"):
                imagem = cand
                break
    if imagem and (imagem.filename or imagem.mimetype):
        texto = str(request.form.get("texto") or "")
        para = str(request.form.get("para") or "")
        blob = imagem.read()
        mime = (imagem.mimetype or "").strip()
        nome = imagem.filename or "chat.png"
    else:
        corpo = request.get_json(silent=True) or {}
        texto = str(corpo.get("texto") or request.form.get("texto") or "")
        para = str(corpo.get("para") or request.form.get("para") or "")
        blob = None
        mime = None
        nome = None
    try:
        dados = banco.enviar_chat(
            int(g.usuario["id"]),
            texto,
            para,
            imagem_blob=blob,
            imagem_mime=mime,
            imagem_nome=nome,
        )
    except ValueError as exc:
        # debug temporário do multipart
        dbg = {
            "ct": request.content_type,
            "files": list(request.files.keys()),
            "form": list(request.form.keys()),
            "tem_img": bool(imagem),
            "blob": 0 if blob is None else len(blob),
            "texto_len": len(texto or ""),
            "erro": str(exc),
        }
        return jsonify(ok=False, erro=str(exc), debug=dbg), 400
    dados["ok"] = True
    return jsonify(dados)


@app.delete("/api/chat")
def api_apagar_chat():
    corpo = request.get_json(silent=True) or {}
    try:
        dados = banco.apagar_chat(
            int(g.usuario["id"]),
            str(corpo.get("para") or ""),
        )
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    dados["ok"] = True
    return jsonify(dados)


@app.get("/api/dashboard")
def api_dashboard():
    permitidos = banco.clientes_permitidos(g.usuario)
    tem_tim = "TIM" in permitidos
    tem_claro = "Claro" in permitidos
    if tem_tim:
        base = banco.dashboard(clientes={"TIM"})
    elif tem_claro:
        base = banco.dashboard(clientes={"Claro"})
    else:
        base = banco.dashboard(clientes=set())
    payload = {"ok": True, **base}
    if tem_tim and tem_claro:
        claro = banco.dashboard(clientes={"Claro"})
        payload["claro"] = {"total": claro.get("total") or 0}
    return jsonify(payload)


@app.get("/api/sites")
def api_sites():
    rows = banco.listar_sites(
        projeto=request.args.get("projeto") or None,
        uf=request.args.get("uf") or None,
        status=request.args.get("status") or None,
        q=request.args.get("q") or None,
        clientes=banco.clientes_permitidos(g.usuario),
    )
    return jsonify(ok=True, sites=rows)


@app.get("/api/sites/projetos")
def api_projetos_sites():
    """Projetos já gravados, para a janela da Nova linha."""
    return jsonify(ok=True, projetos=banco.listar_projetos_base())


@app.post("/api/sites/nova-linha")
def api_nova_linha():
    """Cria um site em branco na Base de Dados, depois do projeto escolhido."""
    body = request.get_json(silent=True) or {}
    projeto = str(body.get("projeto") or "").strip()
    if not projeto:
        return jsonify(ok=False, erro="Escolha o projeto."), 400
    try:
        site = banco.criar_site_em_branco(projeto)
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    if not site:
        return jsonify(ok=False, erro="Não consegui criar a linha."), 500
    return jsonify(ok=True, site=site)


@app.delete("/api/sites/<int:site_id>")
def api_excluir_site(site_id: int):
    """Apaga só o site informado."""
    if not banco.excluir_site(site_id):
        return jsonify(ok=False, erro="Site não encontrado."), 404
    return jsonify(ok=True)


@app.get("/api/sites/<int:site_id>")
def api_site(site_id: int):
    site = banco.get_site(site_id)
    if not site:
        return jsonify(ok=False, erro="Site não encontrado."), 404
    return jsonify(ok=True, site=site)


@app.patch("/api/sites/<int:site_id>")
def api_patch_site(site_id: int):
    body = request.get_json(silent=True) or {}
    site = banco.atualizar_site(site_id, body)
    if not site:
        return jsonify(ok=False, erro="Site não encontrado."), 404
    return jsonify(ok=True, site=site)


@app.get("/api/sla-rollout")
def api_get_sla_rollout():
    """Retorna o molde de SLA (em dias após Acionamento do Cliente)."""
    return jsonify(
        ok=True,
        marco_zero="Início do Rollout — Acionamento do Cliente",
        itens=banco.listar_sla_rollout(),
    )


@app.put("/api/sla-rollout")
def api_put_sla_rollout():
    """Grava o molde de SLA para preenchimento automático de novos sites."""
    body = request.get_json(silent=True) or {}
    itens = body.get("itens") if isinstance(body, dict) else None
    if itens is None:
        return jsonify(ok=False, erro="Dados de SLA inválidos."), 400
    try:
        salvo = banco.salvar_sla_rollout(itens)
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    return jsonify(
        ok=True,
        marco_zero="Início do Rollout — Acionamento do Cliente",
        itens=salvo,
    )


@app.patch("/api/sites/<int:site_id>/celula")
def api_patch_celula(site_id: int):
    """Grava uma coluna de um site. Não reescreve o restante da ficha."""
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify(ok=False, erro="Corpo da requisição inválido."), 400
    try:
        info = banco.salvar_celula(
            site_id,
            tipo=body.get("tipo"),
            chave=body.get("chave"),
            campo=body.get("campo"),
            valor=body.get("valor", ""),
        )
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    return jsonify(ok=True, **info)


@app.get("/api/financeiro")
def api_financeiro_lista():
    """Lista da aba Financeiro: só sites ativos (cancelado=0), como Painel e Docs."""
    rows = banco.listar_sites(
        projeto=request.args.get("projeto") or None,
        uf=request.args.get("uf") or None,
        status=request.args.get("status") or None,
        q=request.args.get("q") or None,
        incluir_cancelados=False,
        clientes=banco.clientes_permitidos(g.usuario),
    )
    return jsonify(ok=True, sites=rows)


@app.get("/api/sites/<int:site_id>/financeiro")
def api_get_financeiro(site_id: int):
    dados = banco.get_financeiro(site_id)
    if not dados:
        return jsonify(ok=False, erro="Site não encontrado."), 404
    return jsonify(ok=True, **dados)


@app.put("/api/sites/<int:site_id>/financeiro")
def api_put_financeiro(site_id: int):
    if not banco.get_site(site_id):
        return jsonify(ok=False, erro="Site não encontrado."), 404
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify(ok=False, erro="Corpo da requisição inválido."), 400
    bloco = str(body.get("bloco") or "").strip().casefold()
    locacao = body.get("locacao") if isinstance(body.get("locacao"), dict) else {}
    cliente = body.get("cliente") if isinstance(body.get("cliente"), dict) else {}
    entrantes = body.get("entrantes") if isinstance(body.get("entrantes"), list) else []
    faturamentos = (
        body.get("faturamentos") if isinstance(body.get("faturamentos"), list) else []
    )
    try:
        if bloco == "locacao":
            dados = banco.salvar_financeiro_locacao(site_id, locacao)
        elif bloco == "cliente":
            dados = banco.salvar_financeiro_cliente(site_id, cliente)
        elif bloco == "entrantes":
            dados = banco.salvar_financeiro_entrantes(site_id, entrantes)
        elif bloco == "faturamentos":
            tipo_fat = str(body.get("tipo") or "").strip()
            eid = body.get("entrante_id")
            try:
                eid_n = int(eid) if eid not in (None, "") else None
            except (TypeError, ValueError):
                eid_n = None
            dados = banco.salvar_financeiro_faturamentos(
                site_id, tipo_fat, faturamentos, entrante_id=eid_n
            )
        else:
            return jsonify(
                ok=False,
                erro="Informe o bloco: locacao, cliente, entrantes ou faturamentos.",
            ), 400
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    return jsonify(ok=True, **dados)


@app.put("/api/sites/<int:site_id>/etapas")
def api_salvar_etapas(site_id: int):
    """Salva Previsto/Real das etapas oficiais na ficha do site."""
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify(ok=False, erro="Corpo da requisição inválido."), 400
    etapas = body.get("etapas")
    if not isinstance(etapas, list):
        return jsonify(ok=False, erro="Envie a lista de etapas."), 400
    atualizacoes = [
        {"site_id": site_id, **item} if isinstance(item, dict) else item
        for item in etapas
    ]
    try:
        banco.atualizar_etapas(atualizacoes)
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    site = banco.get_site(site_id)
    if not site:
        return jsonify(ok=False, erro="Site não encontrado."), 404
    return jsonify(ok=True, site=site)


@app.get("/api/documentacao")
def api_documentacao():
    return jsonify(
        ok=True,
        **banco.relatorio_documentacao(
            projeto=request.args.get("projeto") or None,
            clientes=banco.clientes_permitidos(g.usuario),
        ),
    )


@app.get("/api/documentacao/sync-storage/pendentes")
def api_docs_sync_storage_pendentes():
    import sync_docs_storage

    clientes = banco.clientes_permitidos(g.usuario)
    try:
        info = sync_docs_storage.levantar_pendentes(clientes=clientes)
    except Exception as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    return jsonify(
        ok=True,
        pendentes=info["pendentes"],
        sites=info["sites"],
        total_documentos=info["total_documentos"],
        itens=info["itens"],
    )


@app.post("/api/documentacao/sync-storage")
def api_docs_sync_storage():
    """Processa um mini-lote de documentos (orquestrado pelo frontend)."""
    import sync_docs_storage

    clientes = banco.clientes_permitidos(g.usuario)
    body = request.get_json(silent=True) or {}
    itens = body.get("itens")
    if not isinstance(itens, list) or not itens:
        return jsonify(ok=False, erro="Envie a lista itens do lote."), 400
    if len(itens) > 8:
        return jsonify(ok=False, erro="Lote máximo: 8 documentos por requisição."), 400
    try:
        out = sync_docs_storage.processar_lote(itens, clientes=clientes)
    except Exception as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    return jsonify(ok=True, **out)


def _arquivos_upload():
    arquivos = [f for f in request.files.getlist("arquivo") if f and f.filename]
    if not arquivos:
        arquivos = [f for f in request.files.getlist("arquivos") if f and f.filename]
    return arquivos


@app.post("/api/sites/<int:site_id>/documentos")
def api_upload_doc(site_id: int):
    site = banco.get_site(site_id)
    if not site:
        return jsonify(ok=False, erro="Site não encontrado."), 404
    tipo = (request.form.get("tipo") or "").strip()
    if not tipo or tipo not in {t["codigo"] for t in banco.TIPOS_DOCUMENTO}:
        return jsonify(ok=False, erro="Tipo de documento inválido."), 400
    arquivos = _arquivos_upload()
    if not arquivos:
        return jsonify(ok=False, erro="Selecione um ou mais arquivos."), 400
    if tipo == banco.TIPO_EMAIL_ACIONAMENTO:
        docs = []
        info = None
        for f in arquivos:
            nome = (f.filename or "").lower()
            if not (nome.endswith(".msg") or nome.endswith(".eml")):
                return jsonify(ok=False, erro="Use arquivo .msg ou .eml."), 400
            try:
                info = banco.anexar_email_acionamento(site_id, f.filename, f.read())
            except Exception as ext:
                return jsonify(ok=False, erro=f"Não foi possível ler o e-mail: {ext}"), 400
            docs.append(info.get("documento"))
        out = dict(info or {})
        out["ok"] = True
        out["documentos"] = docs
        out["checklist"] = banco.checklist_site(site_id)
        return jsonify(out)
    docs = [
        banco.salvar_documento(site_id, tipo, f.filename, f.read()) for f in arquivos
    ]
    return jsonify(
        ok=True,
        documento=docs[-1],
        documentos=docs,
        checklist=banco.checklist_site(site_id),
    )


@app.patch("/api/sites/<int:site_id>/documentos/status")
def api_status_doc(site_id: int):
    body = request.get_json(silent=True) or {}
    tipo = (body.get("tipo") or "").strip()
    if "ok_manual" not in body:
        return jsonify(ok=False, erro="Informe ok_manual (true/false)."), 400
    ok_manual = bool(body.get("ok_manual"))
    try:
        info = banco.definir_ok_manual(site_id, tipo, ok_manual)
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    return jsonify(ok=True, **info)


@app.post("/api/sites/<int:site_id>/email-acionamento")
def api_email_acionamento(site_id: int):
    site = banco.get_site(site_id)
    if not site:
        return jsonify(ok=False, erro="Site não encontrado."), 404
    arquivos = _arquivos_upload()
    if not arquivos:
        return jsonify(ok=False, erro="Selecione o e-mail .msg ou .eml."), 400
    info = None
    for f in arquivos:
        nome = (f.filename or "").lower()
        if not (nome.endswith(".msg") or nome.endswith(".eml")):
            return jsonify(ok=False, erro="Use arquivo .msg ou .eml."), 400
        try:
            info = banco.anexar_email_acionamento(site_id, f.filename, f.read())
        except Exception as ext:
            return jsonify(ok=False, erro=f"Não foi possível ler o e-mail: {ext}"), 400
    return jsonify(ok=True, **(info or {}))


@app.post("/api/sites/<int:site_id>/financeiro/comprovantes")
def api_upload_comprovante_fin(site_id: int):
    if not banco.get_site(site_id):
        return jsonify(ok=False, erro="Site não encontrado."), 404
    try:
        fat_id = int(request.form.get("faturamento_id") or 0)
    except (TypeError, ValueError):
        fat_id = 0
    if fat_id <= 0:
        return jsonify(ok=False, erro="Salve o histórico antes de anexar."), 400
    arquivos = _arquivos_upload()
    if not arquivos:
        return jsonify(ok=False, erro="Selecione um ou mais arquivos."), 400
    docs = []
    try:
        for f in arquivos:
            docs.append(
                banco.salvar_comprovante_faturamento(
                    site_id, fat_id, f.filename or "arquivo", f.read()
                )
            )
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    return jsonify(ok=True, comprovantes=docs, financeiro=banco.get_financeiro(site_id))


@app.delete("/api/sites/<int:site_id>/financeiro/comprovantes/<int:comp_id>")
def api_del_comprovante_fin(site_id: int, comp_id: int):
    if not banco.remover_comprovante_faturamento(comp_id, site_id):
        return jsonify(ok=False, erro="Comprovante não encontrado."), 404
    return jsonify(ok=True)


@app.delete("/api/documentos/<int:doc_id>")
def api_del_doc(doc_id: int):
    if not banco.remover_documento(doc_id):
        return jsonify(ok=False, erro="Documento não encontrado."), 404
    return jsonify(ok=True)


@app.get("/api/arquivos/<path:rel>")
def api_arquivo(rel: str):
    from urllib.parse import unquote

    import armazenamento

    caminho = unquote(str(rel or "")).replace("\\", "/").lstrip("/")
    baixar = str(request.args.get("download") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "baixar",
    }
    # Na Vercel o binário está no Storage: URL assinada evita baixar 5+ MB no /tmp.
    if os.environ.get("VERCEL") == "1" and armazenamento.ativo():
        try:
            url = armazenamento.url_assinada(caminho, baixar=baixar)
        except RuntimeError as exc:
            return jsonify(ok=False, erro=str(exc)), 502
        if url:
            return redirect(url, code=302)
        return jsonify(ok=False, erro="Arquivo não encontrado no Storage."), 404
    path = banco.arquivo_no_disco(caminho)
    if path is None or not path.is_file():
        if os.environ.get("VERCEL") == "1" and not armazenamento.ativo():
            return jsonify(
                ok=False,
                erro="Storage não configurado (SUPABASE_URL / SERVICE_ROLE).",
            ), 503
        return jsonify(ok=False, erro="Arquivo não encontrado."), 404
    return send_file(
        path,
        as_attachment=baixar,
        download_name=path.name if baixar else None,
    )


@app.post("/api/importar")
def api_importar():
    f = request.files.get("arquivo")
    if not f or not f.filename:
        return jsonify(ok=False, erro="Envie a planilha .xlsx."), 400
    nome = f.filename
    if not nome.lower().endswith(".xlsx"):
        return jsonify(ok=False, erro="Use arquivo .xlsx."), 400
    safe = "".join(c if c.isalnum() or c in "._- ()" else "_" for c in nome) or "planilha.xlsx"
    if os.environ.get("VERCEL") == "1":
        dest = Path("/tmp/vortech-sites/data/imports") / safe
    else:
        dest = ROOT / "data" / "imports" / safe
    dest.parent.mkdir(parents=True, exist_ok=True)
    f.save(dest)
    semana = (request.form.get("semana") or "").strip() or None
    forcar = (request.form.get("modo") or "").strip() or None
    if forcar not in (None, "", "tabela_geral", "cronograma_tim", "auto"):
        forcar = None
    if forcar in ("", "auto"):
        forcar = None
    try:
        info = importar(dest, semana=semana, forcar=forcar)
    except Exception as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    return jsonify(info)


@app.post("/api/sites/<int:site_id>/site-book")
def api_site_book(site_id: int):
    try:
        path = gerar_site_book(site_id)
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    return send_file(
        path,
        mimetype="application/zip",
        as_attachment=True,
        download_name=path.name,
    )


def _enviar_relatorio(dados: bytes, nome: str, mime: str):
    buffer = io.BytesIO(dados)
    buffer.seek(0)
    resp = send_file(
        buffer,
        mimetype=mime,
        as_attachment=True,
        download_name=nome,
        max_age=0,
    )
    resp.headers["Content-Type"] = mime
    resp.headers["Content-Disposition"] = content_disposition(nome)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.get("/api/visao-geral")
def api_visao_geral():
    """Grade da Tabela geral, incluindo sites CANCELADO (cockpits não usam esta API)."""
    try:
        grade = montar_grade(
            carregar_linhas(
                incluir_cancelados=True,
                clientes=banco.clientes_permitidos(g.usuario),
            )
        )
        return jsonify(ok=True, **grade)
    except Exception as exc:
        return jsonify(ok=False, erro=f"Não consegui montar a visão geral: {exc}"), 500


@app.get("/api/rollout")
def api_rollout():
    """Sites ativos e datas oficiais das etapas para a visão executiva."""
    sites = [
        s
        for s in banco.listar_sites(clientes=banco.clientes_permitidos(g.usuario))
        if not int(s.get("cancelado") or 0)
    ]
    with banco.connect() as con:
        mapa_etapas = banco.etapas_por_sites(con, [int(s["id"]) for s in sites])
    linhas = [
        {
            "id": site["id"],
            "index_site": site.get("index_site"),
            "end_id_vortech": site.get("end_id_vortech") or "",
            "id_tim": site.get("id_tim") or "",
            "end_id_tim": site.get("end_id_tim") or "",
            "projeto": site.get("projeto") or "",
            "uf": site.get("uf") or "",
            "etapas": [
                {
                    "chave": etapa["chave"],
                    "planejado": etapa["planejado"],
                    "real": etapa["real"],
                    "so_real": bool(etapa.get("so_real")),
                    "envio_assinatura": bool(etapa.get("envio_assinatura")),
                }
                for etapa in mapa_etapas.get(int(site["id"]), [])
            ],
        }
        for site in sites
    ]
    return jsonify(
        ok=True,
        etapas=[
            {
                "chave": chave,
                "nome": banco.nome_exibicao_etapa(chave, nome),
                "so_real": chave in banco.ETAPAS_SO_REAL,
                "envio_assinatura": chave in banco.ETAPAS_ENVIO_ASSINATURA,
            }
            for chave, nome in banco.ETAPAS_KEYS
        ],
        sites=linhas,
        total=len(linhas),
    )


@app.get("/api/relatorios/tabela-geral")
def api_relatorio_tabela_geral():
    formato = (request.args.get("formato") or "excel").strip().lower()
    if formato == "xlsx":
        formato = "excel"
    if formato == "pptx":
        formato = "ppt"
    try:
        dados, nome, mime = gerar_tabela_geral(
            formato, clientes=banco.clientes_permitidos(g.usuario)
        )
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    except Exception as exc:
        return jsonify(ok=False, erro=f"Não consegui gerar o relatório: {exc}"), 500
    return _enviar_relatorio(dados, nome, mime)


@app.get("/api/relatorios/tim")
def api_relatorio_tim():
    formato = (request.args.get("formato") or "excel").strip().lower()
    if formato == "xlsx":
        formato = "excel"
    if formato == "pptx":
        formato = "ppt"
    try:
        dados, nome, mime = gerar_relatorio_tim(
            formato, clientes=banco.clientes_permitidos(g.usuario)
        )
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    except Exception as exc:
        return jsonify(ok=False, erro=f"Não consegui gerar o Relatório: {exc}"), 500
    return _enviar_relatorio(dados, nome, mime)


@app.get("/api/relatorios/cronograma-obras")
def api_relatorio_cronograma_obras():
    formato = (request.args.get("formato") or "excel").strip().lower()
    if formato == "xlsx":
        formato = "excel"
    if formato == "pptx":
        formato = "ppt"
    try:
        dados, nome, mime = gerar_cronograma_obras(
            formato, clientes=banco.clientes_permitidos(g.usuario)
        )
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 400
    except Exception as exc:
        return jsonify(ok=False, erro=f"Não consegui gerar o Cronograma de Obras: {exc}"), 500
    return _enviar_relatorio(dados, nome, mime)


def _porta_livre(porta: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", porta))
            return True
        except OSError:
            return False


def _abrir_nova_janela(url: str) -> None:
    """Abre Chrome/Edge em nova janela (--new-window). Só fallback webbrowser(new=1).

    Não usa new=2 / --new-tab: o usuário pede janela nova no start, não aba extra.
    """
    candidatos = (
        Path(os.environ.get("ProgramFiles", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe",
    )
    for navegador in candidatos:
        if navegador.is_file():
            try:
                subprocess.Popen([str(navegador), "--new-window", url])
                return
            except OSError:
                continue
    webbrowser.open(url, new=1)


def _abrir_navegador_quando_pronto(url: str, porta: int) -> None:
    """Abre uma nova janela somente depois que o Flask estiver aceitando conexões."""
    for _ in range(40):
        time.sleep(0.25)
        try:
            with socket.create_connection(("127.0.0.1", porta), timeout=0.5):
                _abrir_nova_janela(url)
                return
        except OSError:
            continue
    print(f"Navegador: abra manualmente {url}")


def main() -> None:
    origem = origem_execucao()
    try:
        banco.init_db()
    except banco.BancoSomenteLeitura as exc:
        print(str(exc))
        print("Não reinicia em loop. TI: Modificar na pasta data\\ da rede.")
        sys.exit(3)
    if banco.pasta_data_gravavel():
        seed = importar_seed_se_vazio()
        if seed:
            print(f"Base inicial: {seed['total']} sites importados ({seed['arquivo']})")
    print(f"{NOME} {VERSAO}")
    print(f"Pasta: {origem['rotulo']} — {origem['pasta']}")
    if origem["origem"] == "supabase":
        print("=" * 62)
        print("  TESTE LOCAL ligado no Supabase (.env.local).")
        print("  Gravação aqui vai para o mesmo banco da internet.")
        print("  Produção continua em https://vortech-sites.vercel.app")
        print("=" * 62)
        bind_host = "127.0.0.1"
    elif origem["origem"] != "rede":
        print("=" * 62)
        print("  AVISO: pasta LOCAL (OneDrive). NÃO é a base da equipe.")
        print("  Uso diario: atalho Vortech Sites da Area de Trabalho (iniciar-rede.bat na pasta de rede).")
        print("  O que você gravar aqui NÃO vai para a Z: na publicação.")
        print("=" * 62)
        bind_host = "127.0.0.1"
    else:
        bind_host = "0.0.0.0"
        print("Base viva: data\\vortech.db desta pasta de rede.")
        print("Deixe esta janela aberta neste PC. Celular/Mac usam o IP abaixo.")
        rede.imprimir_link_console()
        import ponte

        ponte.iniciar_na_rede(Path(banco.DB_PATH))
    url = f"http://127.0.0.1:{PORTA}"
    print(url)
    if not _porta_livre(PORTA):
        print(f"Porta {PORTA} ja esta em uso neste PC.")
        print("Feche a outra janela preta do Vortech Sites e tente de novo.")
        print(f"Ou abra {url} (pode ser a copia antiga).")
        sys.exit(4)
    sem_browser = (os.environ.get("VORTECH_SEM_BROWSER") or "").strip().lower()
    if sem_browser not in {"1", "true", "sim", "on"}:
        threading.Thread(
            target=_abrir_navegador_quando_pronto,
            args=(url, PORTA),
            daemon=True,
            name="abrir-navegador",
        ).start()
    # debug/reloader desligados: edição do agente não dispara Chrome extra.
    app.run(host=bind_host, port=PORTA, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
