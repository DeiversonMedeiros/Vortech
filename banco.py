# -*- coding: utf-8 -*-
"""SQLite — sites, etapas, checklist documental e anexos."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from werkzeug.security import check_password_hash, generate_password_hash

import armazenamento
import config_ambiente
import pgcompat

from datas import (
    MSG_DATA_DIGITADA,
    adicionar_meses,
    br_para_iso,
    data_digitada_para_iso,
    iso_para_br,
    parse_data,
)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DB_PATH = DATA / "vortech.db"
DOCS_DIR = DATA / "docs"
FIN_COMPROVANTES_DIR = DATA / "financeiro_comprovantes"

# Tipos esperados no Site Book (ordem de apresentação na aba Documentação).
# Códigos internos estáveis; rótulo visível segue o DE-PARA da aba.
TIPOS_DOCUMENTO: list[dict[str, str]] = [
    {
        "codigo": "email_acionamento",
        "nome": "Acionamento",
        "grupo": "Acionamento",
    },
    {"codigo": "sarf", "nome": "SARF", "grupo": "Aquisição"},
    {"codigo": "sar", "nome": "SAR", "grupo": "Aquisição"},
    {"codigo": "contrato", "nome": "Contrato\nLocador\nAssinado", "grupo": "Aquisição"},
    {
        "codigo": "art",
        "nome": "ART",
        "grupo": "Projeto",
    },
    {"codigo": "sondagem", "nome": "Sondagem", "grupo": "Projeto"},
    {
        "codigo": "executivo",
        "nome": "Projeto\nExecutivo",
        "grupo": "Projeto",
    },
    {
        "codigo": "aprov_tim",
        "nome": "Aprovação do Projeto Executivo (TIM)",
        "grupo": "Projeto",
    },
    {
        "codigo": "lic_urb",
        "nome": "Licenciamento\nUrbanístico",
        "grupo": "Licenças",
    },
    {
        "codigo": "lic_amb",
        "nome": "Licenciamento\nAmbiental",
        "grupo": "Licenças",
    },
    {"codigo": "comar", "nome": "COMAR", "grupo": "Licenças"},
    {"codigo": "cuos", "nome": "CUOS", "grupo": "Licenças"},
    {"codigo": "rcu", "nome": "RCU\nAssinada", "grupo": "Liberação"},
    {"codigo": "rcu_concluido", "nome": "RCU\nConcluído", "grupo": "Liberação"},
    {"codigo": "ntp", "nome": "NTP\nAssinada", "grupo": "Liberação"},
    {"codigo": "ntp_concluido", "nome": "NTP\nConcluído", "grupo": "Liberação"},
    {"codigo": "ndd", "nome": "NDD\nAssinada", "grupo": "Liberação"},
    {"codigo": "ndd_concluido", "nome": "NDD\nConcluído", "grupo": "Liberação"},
    {"codigo": "obra_fotos", "nome": "Fotos / evidências de obra", "grupo": "Obra"},
    {
        "codigo": "energia_prov_prev",
        "nome": "Energia Provisória - Previsão",
        "grupo": "Energia",
    },
    {
        "codigo": "energia_prov_real",
        "nome": "Energia Provisória - Real",
        "grupo": "Energia",
    },
    {
        "codigo": "energia_def_prev",
        "nome": "Energia Definitiva - Previsão",
        "grupo": "Energia",
    },
    {
        "codigo": "energia_def_real",
        "nome": "Foto\nMedidor de Energia",
        "grupo": "Energia",
    },
    {"codigo": "rfi", "nome": "RFI\nRelatório", "grupo": "Obra"},
    {"codigo": "outros", "nome": "Outros documentos", "grupo": "Geral"},
]

# Fora da grade Documentação e do cálculo OK/Pend. Arquivos no banco permanecem.
TIPOS_OPCIONAIS = {
    "outros",
    "aprov_tim",
    "obra_fotos",
    "energia_prov_prev",
    "energia_prov_real",
    "energia_def_prev",
}
# Colunas da aba Documentação que não entram nos 16 obrigatórios nem no %.
# Anexar marca OK na própria coluna; não marca RCU/NTP/NDD Assinada.
TIPOS_FORA_PERCENTUAL = {
    "rcu_concluido",
    "ntp_concluido",
    "ndd_concluido",
}
TIPO_EMAIL_ACIONAMENTO = "email_acionamento"


def tipos_visiveis_documentacao() -> list[dict[str, str]]:
    """Colunas da aba Documentação: 16 obrigatórios + Concluído."""
    return [t for t in TIPOS_DOCUMENTO if t["codigo"] not in TIPOS_OPCIONAIS]


def tipos_obrigatorios_documentacao() -> list[dict[str, str]]:
    """Os 16 tipos que entram em OK, Pend. e % documentação OK."""
    return [
        t
        for t in tipos_visiveis_documentacao()
        if t["codigo"] not in TIPOS_FORA_PERCENTUAL
    ]


def eh_status_rfi(status: str | None) -> bool:
    """Status Geral que conta como RFI no Painel (RFI, RFI Relatório, etc.)."""
    u = " ".join((status or "").strip().upper().split())
    if not u:
        return False
    if u == "RFI" or u.startswith("RFI ") or u.startswith("RFI-") or u.startswith("RFI_"):
        return True
    return bool(re.search(r"(^|[^A-Z0-9])RFI([^A-Z0-9]|$)", u))


def pct_ok_inteiro(ok_n: int, total: int) -> int:
    """Percentual OK/total com 0 casas. Arredonda 0,5 para cima. Sem divisão por zero."""
    if total <= 0:
        return 0
    return int(
        (Decimal(100) * Decimal(ok_n) / Decimal(total)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


ETAPAS_KEYS: list[tuple[str, str]] = [
    ("acionamento_cliente", "Acionamento\ndo\nCliente"),
    ("recebimento_sarf", "SARF\nRecebimento"),
    ("acionamento_sar", "SAR\nAcionamento"),
    ("recebimento_sar1", "SAR1\nRecebimento"),
    ("recebimento_sar2", "SAR2\nRecebimento"),
    ("qualificacao_tim", "Qualificação TIM"),
    ("contrato", "Contrato\nLocador\nAssinado"),
    ("sondagem", "Sondagem"),
    ("executivo", "Projeto Executivo\nENVIO"),
    ("executivo_tim", "Projeto Executivo\nAPROVAÇÃO"),
    ("prot_urb", "Licenciamento\nUrbanístico\nPROTOCOLO"),
    ("lic_urb", "Licenciamento\nUrbanístico"),
    ("prot_amb", "Licenciamento\nAmbiental\nPROTOCOLO"),
    ("lic_amb", "Licenciamento\nAmbiental"),
    ("comar", "COMAR"),
    ("cuos", "CUOS"),
    ("rcu", "RCU"),
    ("ntp", "NTP"),
    ("ndd", "NDD"),
    ("inicio_obra", "Início de obra"),
    ("energia_provisoria", "Energia Provisória"),
    ("energia_definitiva", "Energia Definitiva"),
    ("rfi", "RFI"),
    ("habite_se", "Habite-se"),
]

# Nomes DE (planilha antiga / TIM de origem) — só alias de importação.
ETAPAS_NOMES_DE: dict[str, str] = {
    "acionamento_sar": "Acionamento do SAR",
    "recebimento_sar1": "Recebimento do SAR1",
    "recebimento_sar2": "Recebimento do SAR2",
    "executivo": "Envio Projeto Executivo (Vortech)",
    "executivo_tim": "Aprovação do Projeto Executivo (TIM)",
    "prot_urb": "Protocolo de Licenciamento Urbanístico",
    "lic_urb": "Licenciamento Urbanístico",
    "prot_amb": "Protocolo de Licenciamento Ambiental",
    "lic_amb": "Licenciamento Ambiental",
    "comar": "Emissão COMAR",
    "cuos": "Emissão CUOS",
    "contrato": "Contrato assinado",
}

# Etapas que no relatório/ficha só exibem data real (sem previsto).
ETAPAS_SO_REAL: set[str] = {
    "acionamento_cliente",
    "recebimento_sarf",
    "comar",
    "cuos",
    "habite_se",
}

# Rótulos oficiais de pares (TIM, cadastro e Visão Geral).
# Assunto (1+ linhas) + status sozinho na última linha; sem traço.
# SQL continua planejado/real.
ETAPAS_ROTULOS_CAMPOS: dict[str, dict[str, str]] = {
    "rcu": {"planejado": "RCU\nEnviada", "real": "RCU\nAssinada"},
    "ntp": {"planejado": "NTP\nEnviada", "real": "NTP\nAssinada"},
    "ndd": {"planejado": "NDD\nEnviada", "real": "NDD\nAssinada"},
}

# Fato de envio, não previsão. Fora da regra de atraso (Enviada e Assinada).
ETAPAS_ENVIO_ASSINATURA: set[str] = set(ETAPAS_ROTULOS_CAMPOS)

# Colunas de datas previstas elegíveis para o molde de SLA (a partir de Acionamento do Cliente).
SLA_COLUNAS_PREVISTAS: list[dict[str, str]] = [
    {"chave": "acionamento_sar", "tipo": "etapa", "campo": "planejado", "rotulo": "SAR Acionamento Previsto"},
    {"chave": "recebimento_sar1", "tipo": "etapa", "campo": "planejado", "rotulo": "SAR1 Recebimento Previsto"},
    {"chave": "recebimento_sar2", "tipo": "etapa", "campo": "planejado", "rotulo": "SAR2 Recebimento Previsto"},
    {"chave": "qualificacao_tim", "tipo": "etapa", "campo": "planejado", "rotulo": "Qualificação TIM Previsto"},
    {"chave": "contrato", "tipo": "etapa", "campo": "planejado", "rotulo": "Contrato Locador Assinado Previsto"},
    {"chave": "sondagem", "tipo": "etapa", "campo": "planejado", "rotulo": "Sondagem Previsto"},
    {"chave": "executivo", "tipo": "etapa", "campo": "planejado", "rotulo": "Projeto Executivo ENVIO Previsto"},
    {"chave": "executivo_tim", "tipo": "etapa", "campo": "planejado", "rotulo": "Projeto Executivo APROVAÇÃO Previsto"},
    {"chave": "prot_urb", "tipo": "etapa", "campo": "planejado", "rotulo": "Licenciamento Urbanístico PROTOCOLO Previsto"},
    {"chave": "lic_urb", "tipo": "etapa", "campo": "planejado", "rotulo": "Licenciamento Urbanístico Previsto"},
    {"chave": "prot_amb", "tipo": "etapa", "campo": "planejado", "rotulo": "Licenciamento Ambiental PROTOCOLO Previsto"},
    {"chave": "lic_amb", "tipo": "etapa", "campo": "planejado", "rotulo": "Licenciamento Ambiental Previsto"},
    {"chave": "mobilizacao_previsto", "tipo": "cadastro", "campo": "", "rotulo": "Mobilização Previsto"},
    {"chave": "inicio_obra", "tipo": "etapa", "campo": "planejado", "rotulo": "Início de obra Previsto"},
    {"chave": "estrutura_vertical_previsto", "tipo": "cadastro", "campo": "", "rotulo": "Estrutura Vertical Previsto"},
    {"chave": "energia_provisoria", "tipo": "etapa", "campo": "planejado", "rotulo": "Energia Provisória Previsto"},
    {"chave": "energia_definitiva", "tipo": "etapa", "campo": "planejado", "rotulo": "Energia Definitiva Previsto"},
    {"chave": "rfi", "tipo": "etapa", "campo": "planejado", "rotulo": "RFI Previsto"},
]

# Nome visível da etapa (so_real / cadastro) quando difere de ETAPAS_KEYS.
ETAPAS_ROTULO_ETAPA: dict[str, str] = {
    "recebimento_sarf": "SARF\nRecebimento",
    "comar": "COMAR\nEmissão",
    "cuos": "CUOS\nEmissão",
}

# Só estes dois projetos existem hoje. Filtro VG / Relatório TIM não inventam outros.
PROJETOS_OFICIAIS: tuple[str, ...] = (
    "ULTRA LOW COST",
    "B2C REMANEJAMENTO",
)

# Aba Financeiro — listas nativas (primeira versão).
FIN_PERIODICIDADE_LOCACAO: tuple[str, ...] = ("Mensal", "Trimestral", "Anual")
FIN_FORMA_PAGAMENTO: tuple[str, ...] = (
    "PIX",
    "Transferência (TED)",
    "Depósito em conta",
    "Boleto",
    "Cheque",
    "Dinheiro",
    "Outro",
)
FIN_PIX_TIPO: tuple[str, ...] = ("CPF/CNPJ", "Celular", "E-mail", "Aleatória")
FIN_TIPO_CONTA: tuple[str, ...] = ("Corrente", "Poupança")
# COMPE (3 dígitos) + nome. Gravado como "001 — Banco do Brasil".
FIN_BANCOS: tuple[tuple[str, str], ...] = (
    ("001", "Banco do Brasil"),
    ("004", "Banco do Nordeste"),
    ("021", "Banestes"),
    ("033", "Santander"),
    ("041", "Banrisul"),
    ("047", "Banese"),
    ("070", "BRB"),
    ("077", "Inter"),
    ("085", "Ailos"),
    ("104", "Caixa Econômica Federal"),
    ("121", "Agibank"),
    ("133", "Cresol"),
    ("197", "Stone"),
    ("208", "BTG Pactual"),
    ("212", "Original"),
    ("237", "Bradesco"),
    ("260", "Nubank"),
    ("290", "PagSeguro"),
    ("318", "BMG"),
    ("336", "C6 Bank"),
    ("341", "Itaú Unibanco"),
    ("380", "PicPay"),
    ("389", "Mercantil do Brasil"),
    ("422", "Safra"),
    ("623", "Banco Pan"),
    ("637", "Sofisa"),
    ("655", "BV"),
    ("745", "Citibank"),
    ("748", "Sicredi"),
    ("756", "Sicoob"),
)
FIN_INDICE_REAJUSTE: tuple[str, ...] = (
    "IGP-M",
    "IPCA",
    "INPC",
    "IGP-DI",
    "IPC-FIPE",
    "Percentual fixo ao ano",
    "Sem reajuste",
    "Outro",
)
FIN_REAJUSTE_PERIODICIDADE: tuple[str, ...] = ("Anual", "Semestral", "Trimestral")
FIN_STATUS_PAGAMENTO: tuple[str, ...] = ("Pendente", "Pago")
FIN_STATUS_CLIENTE_FAT: tuple[str, ...] = ("Pendente", "Faturado", "Pago")
FIN_TIPOS_FATURAMENTO: tuple[str, ...] = ("locador", "cliente", "entrante")
FIN_OPERADORAS_ENTRANTE: tuple[str, ...] = (
    "Vivo",
    "Claro",
    "TIM",
    "Algar",
    "Brisanet",
    "Outra",
)
FIN_STATUS_ENTRANTE: tuple[str, ...] = ("Proposta", "Contrato", "Ativo", "Encerrado")
FIN_MESES: tuple[tuple[int, str], ...] = (
    (1, "Janeiro"),
    (2, "Fevereiro"),
    (3, "Março"),
    (4, "Abril"),
    (5, "Maio"),
    (6, "Junho"),
    (7, "Julho"),
    (8, "Agosto"),
    (9, "Setembro"),
    (10, "Outubro"),
    (11, "Novembro"),
    (12, "Dezembro"),
)

# INDEX oficial (print END_ID → número fixo). SQL: index_site (nunca "index").
# Grafias do PNG conferidas na base: RJRSD_001T, ESBDI, ESVPV, MGDMT, MGJNT.
INDEX_SITES_OFICIAL: dict[str, int] = {
    "RJRSD_001T": 1,
    "ESIOH_0001T": 2,
    "RJRCL_0001T": 3,
    "RJCOL_0001T": 4,
    "ESCNA_0001T": 5,
    "ESCNA_0002T": 6,
    "MGIAN_0001T": 7,
    "MGANA_0001T": 8,
    "ESBDI_0001T": 9,
    "ESNVI_0001T": 10,
    "ESVPV_0001T": 11,
    "RJVAS_0001T": 12,
    "MGCAD_0001T": 13,
    "MGATA_0001T": 14,
    "MGDMT_0001T": 15,
    "MGOUF_0001T": 16,
    "MGRPC_0001T": 17,
    "MGJNT_0001T": 18,
    "MGSVX_0001T": 19,
    "MGPPR_0001T": 20,
    "RJCGY_0001T": 21,
    "MGNQE_0001T": 22,
    "MGAMN_0001T": 23,
    "MGBUD_0001T": 24,
    "RSVAO_0001T": 25,
    "SCIPX_0001T": 26,
    "RSBCD_0001T": 27,
    "MGOUF_0002T": 28,
    "SCTAO_0001T": 29,
    "PRJQA_0001T": 30,
    "RSSAF_0001T": 31,
    "PRTAM_0001T": 32,
    "PRCBL_0001T": 33,
    "SCACE_0001T": 34,
    # B2C REMANEJAMENTO — INDEX próprio (pode repetir 1,2,3 do ULC).
    "MGPNV_0001T": 1,
    "CEFLA_0001T": 2,
    "RJRJO_0001T": 3,
}


_STATUS_CAB = ("Previsto", "Real", "Enviada", "Assinada", "Assinado", "Previsão")
_STATUS_CAB_CI = {s.casefold(): s for s in _STATUS_CAB}
_RE_STATUS_ALVO = (
    r"Previsto|Real|Enviada|Assinada|Assinado|enviada|assinada|assinado|Previsão"
)
_LINHAS_CONTRATO_LOCADOR = ("Contrato", "Locador", "Assinado")
_RE_CONTRATO_LOCADOR = re.compile(
    r"^contrato(?:(?:\s+locador)?\s+assinado|\s+locador)$",
    re.IGNORECASE,
)
_RE_HIFEN_STATUS = re.compile(
    rf"^(.*?)\s*[-–—]\s*({_RE_STATUS_ALVO})\s*$",
    re.IGNORECASE,
)
_RE_SUFIXO_STATUS = re.compile(
    rf"^(.*?)\s+({_RE_STATUS_ALVO})\s*$",
    re.IGNORECASE,
)


def nome_exibicao_etapa(chave: str, nome: str | None = None) -> str:
    if chave in ETAPAS_ROTULO_ETAPA:
        return ETAPAS_ROTULO_ETAPA[chave]
    return nome or next((n for k, n in ETAPAS_KEYS if k == chave), chave)


def _forcar_tres_linhas_energia(partes: list[str]) -> list[str] | None:
    """Energia / Provisória|Definitiva / Previsto|Real. Uma palavra por linha."""
    limpas = [str(p).strip() for p in partes if str(p or "").strip()]
    if not limpas:
        return None
    if (
        len(limpas) == 3
        and limpas[0].casefold() == "energia"
        and limpas[1].casefold() in {"provisória", "provisoria", "definitiva"}
        and limpas[2].casefold() in {"previsto", "real"}
    ):
        meio = "Definitiva" if limpas[1].casefold().startswith("d") else "Provisória"
        status = "Real" if limpas[2].casefold() == "real" else "Previsto"
        return ["Energia", meio, status]
    if len(limpas) < 2 or limpas[-1].casefold() not in {"previsto", "real"}:
        return None
    nome = " ".join(limpas[:-1]).casefold()
    if nome in {"energia provisória", "energia provisoria"}:
        meio = "Provisória"
    elif nome == "energia definitiva":
        meio = "Definitiva"
    else:
        return None
    status = "Real" if limpas[-1].casefold() == "real" else "Previsto"
    return ["Energia", meio, status]


def linhas_rotulo_cab(texto: str | None) -> list[str]:
    """Assunto (pode ter várias linhas) + status sozinho na última, sem hífen.

    Só Previsto/Real/Enviada/Assinada/Assinado vão para a última linha.
    "Contrato assinado" vira Contrato / Locador / Assinado (três linhas,
    uma palavra cada) — nunca hífen e nunca duas colunas.
    Energia Provisória e Energia Definitiva também ficam em três linhas.
    """
    t = str(texto or "").strip()
    if not t:
        return []
    partes = [p.strip() for p in t.splitlines() if p.strip()]
    partes = _expandir_contrato_locador(partes)
    if len(partes) == 1:
        partes = _expandir_contrato_locador(_split_hifen_status(partes[0]))
    energia = _forcar_tres_linhas_energia(partes)
    if energia:
        return energia
    return _garantir_status_ultima(partes)


def _plano_cab(partes: list[str]) -> str:
    plano = " ".join(str(p or "").strip() for p in partes if str(p or "").strip())
    plano = re.sub(r"[-–—]+", " ", plano)
    return " ".join(plano.split())


def _expandir_contrato_locador(partes: list[str]) -> list[str]:
    """Garante Contrato / Locador / Assinado na mesma célula, sem cortar Locador."""
    limpas = [str(p).strip() for p in partes if str(p or "").strip()]
    if not limpas:
        return []
    status = None
    nome = limpas
    ultimo = limpas[-1]
    if ultimo.casefold() in _STATUS_CAB_CI and len(limpas) >= 2:
        status = _STATUS_CAB_CI[ultimo.casefold()]
        nome = limpas[:-1]
    plano = _plano_cab(nome)
    nome_contrato_assinado = (
        plano.casefold() == "contrato" and str(status or "").casefold() == "assinado"
    )
    if _RE_CONTRATO_LOCADOR.match(plano) or nome_contrato_assinado:
        base = list(_LINHAS_CONTRATO_LOCADOR)
        if status and status.casefold() != "assinado":
            base.append(status)
        return base
    return limpas


def _split_hifen_status(t: str) -> list[str]:
    m = _RE_HIFEN_STATUS.match(t) or _RE_SUFIXO_STATUS.match(t)
    if m and m.group(1).strip():
        status = _STATUS_CAB_CI[m.group(2).casefold()]
        return [m.group(1).strip(), status]
    return [t]


def _garantir_status_ultima(partes: list[str]) -> list[str]:
    if not partes:
        return []
    ultimo = partes[-1]
    if ultimo.casefold() in _STATUS_CAB_CI:
        status = _STATUS_CAB_CI[ultimo.casefold()]
        resto = [p.strip() for p in partes[:-1] if str(p).strip()]
        return [*resto, status] if resto else [status]
    split_ultimo = _split_hifen_status(ultimo)
    if len(split_ultimo) == 2:
        resto = [p.strip() for p in partes[:-1] if str(p).strip()]
        if split_ultimo[0].strip():
            resto.append(split_ultimo[0].strip())
        return [*resto, split_ultimo[1]] if resto else [split_ultimo[1]]
    if len(partes) == 1:
        return _split_hifen_status(partes[0])
    return partes


def rotulo_campo_etapa(chave: str, campo: str, *, nome: str | None = None) -> str:
    """Título visível da subcoluna (VG, cadastro e Relatório TIM).

    Pares: assunto (1+ linhas) + status sozinho na última, sem traço.
    """
    spec = ETAPAS_ROTULOS_CAMPOS.get(chave) or {}
    if campo in spec:
        bruto = spec[campo]
    else:
        nome_et = nome_exibicao_etapa(chave, nome)
        if chave in ETAPAS_SO_REAL:
            bruto = nome_et
        elif campo == "planejado":
            bruto = f"{nome_et}\nPrevisto"
        elif campo == "real":
            bruto = f"{nome_et}\nReal"
        else:
            bruto = nome_et
    linhas = linhas_rotulo_cab(bruto)
    return "\n".join(linhas) if linhas else bruto


def linhas_rotulo_campo_etapa(
    chave: str, campo: str, *, nome: str | None = None
) -> list[str]:
    return linhas_rotulo_cab(rotulo_campo_etapa(chave, campo, nome=nome))


def rotulo_campo_etapa_plano(chave: str, campo: str, *, nome: str | None = None) -> str:
    """Mesmo rótulo em uma linha (mensagens / title / import). Sem hífen."""
    return " ".join(rotulo_campo_etapa(chave, campo, nome=nome).split())


def etapa_usa_regra_atraso(chave: str | None, *, so_real: bool = False) -> bool:
    """Atraso só existe em pares Previsto/Real.

    so_real (só Real) e Enviada/Assinada (fato de envio) nunca atrasam.
    """
    k = str(chave or "")
    if so_real or k in ETAPAS_SO_REAL:
        return False
    if k in ETAPAS_ENVIO_ASSINATURA:
        return False
    return True


def etapa_atrasada(
    etapa: dict[str, Any] | None,
    *,
    hoje: str | None = None,
    so_real: bool = False,
    chave: str | None = None,
) -> bool:
    """Atrasada = data de Previsto já vencida (anterior a hoje) E Real vazio.

    Hoje não conta. so_real e pares Enviada/Assinada nunca pintam atraso.
    """
    et = etapa or {}
    k = str(chave if chave is not None else et.get("chave") or "")
    so = bool(
        so_real
        or et.get("so_real")
        or et.get("envio_assinatura")
    )
    if not etapa_usa_regra_atraso(k, so_real=so):
        return False
    if str(et.get("real") or "").strip():
        return False
    previsto = parse_data(et.get("planejado"))
    if not previsto:
        return False
    ref = parse_data(hoje) if hoje else datetime.combine(date.today(), datetime.min.time())
    if ref is None:
        ref = datetime.combine(date.today(), datetime.min.time())
    return ref.date() > previsto.date()

# Chaves legadas / planilha antiga — não entram em ETAPAS_KEYS nem no relatório.
ETAPAS_OBSOLETAS: set[str] = {
    "aprovacao_valor",
    "kit",
    "kit_aprovado",
    "energia",
    "envio_sar",
    "acionamento_forn",
    "executivo_ultimo",
    "executivo_ultimo_envio",
    "real_entrega_executivo_ultimo",
}


class BancoSomenteLeitura(Exception):
    """Pasta data\\ sem permissão NTFS de gravação (SQLite precisa do journal)."""


def pasta_data_gravavel() -> bool:
    """True se este Windows consegue criar arquivo em data\\ (SQLite/journal)."""
    if os.environ.get("VERCEL") == "1":
        return True
    teste = DATA / "._escrita.tmp"
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        teste.write_text("ok", encoding="utf-8")
        teste.unlink(missing_ok=True)
        return True
    except OSError:
        try:
            if teste.is_file():
                teste.unlink()
        except OSError:
            pass
        return False


# Abas da tela, na ordem do quadro de permissões.
ITENS_MENU: tuple[tuple[str, str], ...] = (
    ("painel", "Cockpit Executivo"),
    ("visao-geral", "Visão Geral"),
    ("docs", "Documentação"),
    ("sites", "Base de Dados"),
    ("financeiro", "Financeiro"),
    ("relatorios", "Relatórios"),
    ("rollout", "Rollout"),
    ("importar", "Importar"),
    ("usuarios", "Usuários"),
)
CLIENTES_ACESSO: tuple[str, ...] = ("TIM", "Claro")


def _eh_conta_admin(usuario: dict[str, Any] | None) -> bool:
    """Conta que hoje entra em Usuários e no botão Avisar. Não muda o que está gravado."""
    if not usuario:
        return False
    if str(usuario.get("login") or "").casefold() == "adm":
        return True
    return int(usuario.get("is_admin") or 0) == 1


def acessos_completo() -> dict[str, Any]:
    return {
        "clientes": list(CLIENTES_ACESSO),
        "menu": {chave: {"leitura": True, "escrita": True} for chave, _rotulo in ITENS_MENU},
    }


def acessos_padrao_comum(pode_gravar: bool) -> dict[str, Any]:
    """O que a tela já liberava para quem não é a conta principal."""
    menu: dict[str, dict[str, bool]] = {}
    for chave, _rotulo in ITENS_MENU:
        if chave == "usuarios":
            menu[chave] = {"leitura": False, "escrita": False}
        elif chave == "importar" and not pode_gravar:
            menu[chave] = {"leitura": False, "escrita": False}
        else:
            menu[chave] = {"leitura": True, "escrita": bool(pode_gravar)}
    return {"clientes": list(CLIENTES_ACESSO), "menu": menu}


def normalizar_acessos(bruto: Any, *, completo: bool = False) -> dict[str, Any]:
    if completo:
        return acessos_completo()
    if not isinstance(bruto, dict):
        bruto = {}
    nomes_in = bruto.get("clientes")
    escolhidos: set[str] = set()
    if isinstance(nomes_in, dict):
        for chave, marcado in nomes_in.items():
            if marcado:
                escolhidos.add(str(chave).casefold())
    elif isinstance(nomes_in, (list, tuple, set)):
        escolhidos = {str(item).strip().casefold() for item in nomes_in}
    clientes = [nome for nome in CLIENTES_ACESSO if nome.casefold() in escolhidos]
    menu_in = bruto.get("menu") if isinstance(bruto.get("menu"), dict) else {}
    menu: dict[str, dict[str, bool]] = {}
    for chave, _rotulo in ITENS_MENU:
        item = menu_in.get(chave) if isinstance(menu_in.get(chave), dict) else {}
        leitura = bool(item.get("leitura"))
        escrita = bool(item.get("escrita"))
        if escrita:
            leitura = True
        if not leitura:
            escrita = False
        menu[chave] = {"leitura": leitura, "escrita": escrita}
    return {"clientes": clientes, "menu": menu}


def acessos_de(usuario: dict[str, Any] | None) -> dict[str, Any]:
    if not usuario:
        return acessos_padrao_comum(False)
    if _eh_conta_admin(usuario):
        return acessos_completo()
    bruto = usuario.get("acessos")
    if isinstance(bruto, dict):
        return normalizar_acessos(bruto)
    if isinstance(bruto, str) and bruto.strip():
        try:
            return normalizar_acessos(json.loads(bruto))
        except json.JSONDecodeError:
            pass
    pode = usuario.get("pode_gravar")
    gravar = True if pode is None else int(pode or 0) != 0
    return acessos_padrao_comum(gravar)


def usuario_pode_gravar(usuario: dict[str, Any] | None) -> bool:
    """True se a pessoa pode alterar alguma aba. Independente da pasta de rede."""
    if not usuario:
        return False
    if _eh_conta_admin(usuario):
        return True
    menu = acessos_de(usuario)["menu"]
    return any(bool(item.get("escrita")) for item in menu.values())


def usuario_pode_ler(usuario: dict[str, Any] | None, item: str) -> bool:
    menu = acessos_de(usuario)["menu"]
    return bool((menu.get(item) or {}).get("leitura"))


def usuario_pode_escrever(usuario: dict[str, Any] | None, item: str) -> bool:
    menu = acessos_de(usuario)["menu"]
    alvo = menu.get(item) or {}
    return bool(alvo.get("leitura") and alvo.get("escrita"))


def clientes_permitidos(usuario: dict[str, Any] | None) -> set[str]:
    return set(acessos_de(usuario)["clientes"])


def clausula_clientes(clientes: set[str] | None, coluna: str = "projeto") -> str:
    """None não filtra. Conjunto vazio não devolve site."""
    if clientes is None:
        return ""
    if coluna != "projeto":
        coluna = "projeto"
    tem_tim = "TIM" in clientes
    tem_claro = "Claro" in clientes
    if tem_tim and tem_claro:
        return ""
    if tem_claro and not tem_tim:
        return f" AND INSTR(LOWER(COALESCE({coluna}, '')), 'claro') > 0"
    if tem_tim and not tem_claro:
        return f" AND INSTR(LOWER(COALESCE({coluna}, '')), 'claro') = 0"
    return " AND 0"


def usuario_publico(usuario: dict[str, Any] | None) -> dict[str, Any] | None:
    if not usuario:
        return None
    item = dict(usuario)
    item.pop("senha_hash", None)
    item["acessos"] = acessos_de(usuario)
    return item


def ler_aviso() -> dict[str, int]:
    with connect(leitura=True) as con:
        id_row = con.execute(
            "SELECT valor FROM meta WHERE chave='aviso_versao_id'"
        ).fetchone()
        autor = con.execute(
            "SELECT valor FROM meta WHERE chave='aviso_versao_autor'"
        ).fetchone()

    def _int(row: sqlite3.Row | None) -> int:
        if not row or row["valor"] in (None, ""):
            return 0
        try:
            return int(row["valor"])
        except (TypeError, ValueError):
            return 0

    return {"id": _int(id_row), "autor_id": _int(autor)}


def publicar_aviso(autor_id: int) -> dict[str, int]:
    novo = ler_aviso()["id"] + 1
    with connect() as con:
        for chave, valor in (
            ("aviso_versao_id", str(novo)),
            ("aviso_versao_autor", str(int(autor_id))),
        ):
            con.execute(
                """
                INSERT INTO meta (chave, valor) VALUES (?, ?)
                ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor
                """,
                (chave, valor),
            )
    return {"id": novo, "autor_id": int(autor_id)}


def _garantir_aviso_visto(con: sqlite3.Connection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS aviso_visto (
          usuario_id INTEGER NOT NULL,
          aviso_id INTEGER NOT NULL,
          PRIMARY KEY (usuario_id, aviso_id)
        )
        """
    )


def aviso_para_usuario(usuario_id: int) -> dict[str, int]:
    """Cada pessoa vê o aviso atual uma vez. Quem avisou não vê o próprio."""
    dados = ler_aviso()
    aviso_id = int(dados.get("id") or 0)
    autor = int(dados.get("autor_id") or 0)
    if not aviso_id or autor == int(usuario_id):
        return {"id": 0, "autor_id": autor}
    with connect(leitura=True) as con:
        try:
            row = con.execute(
                "SELECT 1 FROM aviso_visto WHERE usuario_id=? AND aviso_id=?",
                (int(usuario_id), aviso_id),
            ).fetchone()
        except sqlite3.OperationalError:
            row = None
    if row:
        return {"id": 0, "autor_id": autor}
    return {"id": aviso_id, "autor_id": autor}


def marcar_aviso_visto(usuario_id: int, aviso_id: int) -> None:
    if not usuario_id or not aviso_id:
        return
    with connect() as con:
        _garantir_aviso_visto(con)
        con.execute(
            "INSERT OR IGNORE INTO aviso_visto (usuario_id, aviso_id) VALUES (?, ?)",
            (int(usuario_id), int(aviso_id)),
        )


def _garantir_recado(con: sqlite3.Connection) -> None:
    # No Supabase o schema vem da migration; a role da app não cria tabela.
    if pgcompat.ativo():
        return
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS recado (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          texto TEXT NOT NULL,
          autor_id INTEGER NOT NULL,
          criado_em TEXT DEFAULT (datetime('now','localtime'))
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS recado_visto (
          recado_id INTEGER NOT NULL,
          usuario_id INTEGER NOT NULL,
          resposta TEXT NOT NULL DEFAULT '',
          visto_em TEXT DEFAULT (datetime('now','localtime')),
          PRIMARY KEY (recado_id, usuario_id)
        )
        """
    )


_CHAT_MAX = 500
_CHAT_HISTORICO = 80
_CHAT_IMG_MAX = 2 * 1024 * 1024
_CHAT_IMG_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
}


def _garantir_chat(con: sqlite3.Connection) -> None:
    # No Supabase o schema vem da migration; a role da app não cria tabela.
    if pgcompat.ativo():
        return
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_conversa (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          tipo TEXT NOT NULL,
          usuario_a INTEGER,
          usuario_b INTEGER,
          criado_em TEXT DEFAULT (datetime('now','localtime'))
        )
        """
    )
    con.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_chat_par
        ON chat_conversa (usuario_a, usuario_b)
        WHERE tipo = 'pessoa'
        """
    )
    con.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_chat_todos
        ON chat_conversa (tipo)
        WHERE tipo = 'todos'
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_mensagem (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          conversa_id INTEGER NOT NULL,
          autor_id INTEGER NOT NULL,
          texto TEXT NOT NULL,
          imagem TEXT NOT NULL DEFAULT '',
          criado_em TEXT DEFAULT (datetime('now','localtime'))
        )
        """
    )
    _garantir_coluna_tabela(con, "chat_mensagem", "imagem", "TEXT NOT NULL DEFAULT ''")


def _nome_pessoa(row: sqlite3.Row | None) -> str:
    if not row:
        return "Pessoa"
    nome = str(row["nome"] or "").strip()
    if nome:
        return nome
    login = str(row["login"] or "").strip()
    return login or "Pessoa"


def _texto_chat(texto: str, *, exige: bool = True) -> str:
    bruto = (texto or "").replace("\r\n", "\n").replace("\r", "\n")
    linhas = [re.sub(r"[ \t\f\v]+", " ", linha).strip() for linha in bruto.split("\n")]
    limpo = "\n".join(linhas).strip()
    if not limpo:
        if exige:
            raise ValueError("Escreva a mensagem.")
        return ""
    if len(limpo) > _CHAT_MAX:
        raise ValueError("O texto está longo demais. Encurte.")
    return limpo


def _imagem_chat(blob: bytes | None, mime: str | None, nome: str | None) -> tuple[str, str]:
    """Valida a imagem colada e devolve (mime, extensão)."""
    if not blob:
        return "", ""
    if len(blob) > _CHAT_IMG_MAX:
        raise ValueError("A imagem passa de 2 MB. Use outra menor.")
    tipo = (mime or "").strip().lower()
    if tipo not in _CHAT_IMG_MIME:
        nome_l = (nome or "").lower()
        if nome_l.endswith(".png"):
            tipo = "image/png"
        elif nome_l.endswith(".jpg") or nome_l.endswith(".jpeg"):
            tipo = "image/jpeg"
        elif nome_l.endswith(".webp"):
            tipo = "image/webp"
    if tipo not in _CHAT_IMG_MIME:
        raise ValueError("Use imagem PNG, JPEG ou WebP.")
    return tipo, _CHAT_IMG_MIME[tipo]


def _conversa_todos(con: sqlite3.Connection) -> int:
    row = con.execute(
        "SELECT id FROM chat_conversa WHERE tipo='todos'"
    ).fetchone()
    if row:
        return int(row["id"])
    try:
        cur = con.execute("INSERT INTO chat_conversa (tipo) VALUES ('todos')")
        return int(cur.lastrowid)
    except sqlite3.IntegrityError:
        row = con.execute(
            "SELECT id FROM chat_conversa WHERE tipo='todos'"
        ).fetchone()
        if not row:
            raise
        return int(row["id"])


def _conversa_pessoa(con: sqlite3.Connection, eu: int, outro: int) -> int:
    a, b = sorted((int(eu), int(outro)))
    row = con.execute(
        """
        SELECT id FROM chat_conversa
        WHERE tipo='pessoa' AND usuario_a=? AND usuario_b=?
        """,
        (a, b),
    ).fetchone()
    if row:
        return int(row["id"])
    try:
        cur = con.execute(
            """
            INSERT INTO chat_conversa (tipo, usuario_a, usuario_b)
            VALUES ('pessoa', ?, ?)
            """,
            (a, b),
        )
        return int(cur.lastrowid)
    except sqlite3.IntegrityError:
        row = con.execute(
            """
            SELECT id FROM chat_conversa
            WHERE tipo='pessoa' AND usuario_a=? AND usuario_b=?
            """,
            (a, b),
        ).fetchone()
        if not row:
            raise
        return int(row["id"])


def enviar_chat(
    autor_id: int,
    texto: str,
    para: str,
    *,
    imagem_blob: bytes | None = None,
    imagem_mime: str | None = None,
    imagem_nome: str | None = None,
) -> dict[str, Any]:
    tem_img = bool(imagem_blob)
    limpo = _texto_chat(texto, exige=not tem_img)
    mime, ext = _imagem_chat(imagem_blob, imagem_mime, imagem_nome)
    destino = str(para or "").strip()
    with connect() as con:
        _garantir_chat(con)
        if destino.casefold() == "todos":
            conversa_id = _conversa_todos(con)
            tipo = "todos"
        else:
            try:
                outro_id = int(destino)
            except (TypeError, ValueError):
                raise ValueError("Escolha para quem enviar.") from None
            if outro_id == int(autor_id):
                raise ValueError("Escolha outra pessoa.")
            pessoa = con.execute(
                "SELECT id, ativo FROM usuarios WHERE id=?",
                (outro_id,),
            ).fetchone()
            if not pessoa or not int(pessoa["ativo"] or 0):
                raise ValueError("Escolha uma pessoa da lista.")
            conversa_id = _conversa_pessoa(con, int(autor_id), outro_id)
            tipo = "pessoa"
        cur = con.execute(
            """
            INSERT INTO chat_mensagem (conversa_id, autor_id, texto, imagem)
            VALUES (?, ?, ?, '')
            """,
            (conversa_id, int(autor_id), limpo),
        )
        msg_id = int(cur.lastrowid)
        rel = ""
        if tem_img and imagem_blob is not None:
            nome = imagem_nome or f"chat{ext}"
            if not Path(nome).suffix:
                nome = f"{nome}{ext}"
            _, rel = _gravar_anexo(Path("data/chat") / str(conversa_id), nome, imagem_blob)
            con.execute(
                "UPDATE chat_mensagem SET imagem=? WHERE id=?",
                (rel, msg_id),
            )
    return {
        "id": msg_id,
        "conversa_id": conversa_id,
        "tipo": tipo,
        "para": destino.casefold() if tipo == "todos" else str(int(destino)),
        "imagem": rel,
    }


def painel_chat(usuario_id: int) -> dict[str, Any]:
    """Conversas da pessoa e a de Todos. Não inclui conversa de outros."""
    uid = int(usuario_id)
    vazio: dict[str, Any] = {"pessoas": [], "conversas": [], "ultima": 0}
    with connect(leitura=True) as con:
        try:
            usuarios = con.execute(
                "SELECT id, nome, login, ativo FROM usuarios"
            ).fetchall()
        except sqlite3.OperationalError:
            return vazio
        por_id = {int(u["id"]): u for u in usuarios}
        pessoas = []
        for u in usuarios:
            if int(u["ativo"] or 0) != 1 or int(u["id"]) == uid:
                continue
            nome = str(u["nome"] or "").strip()
            login = str(u["login"] or "").strip()
            pessoas.append(
                {
                    "id": int(u["id"]),
                    "nome": nome or login or "Pessoa",
                    "login": login,
                }
            )
        pessoas.sort(key=lambda item: item["nome"].casefold())
        try:
            convs = con.execute(
                "SELECT id, tipo, usuario_a, usuario_b FROM chat_conversa"
            ).fetchall()
        except sqlite3.OperationalError:
            return {"pessoas": pessoas, "conversas": [], "ultima": 0}
        conversas: list[dict[str, Any]] = []
        ultima = 0
        for conv in convs:
            tipo = str(conv["tipo"] or "")
            a = int(conv["usuario_a"] or 0)
            b = int(conv["usuario_b"] or 0)
            if tipo == "pessoa":
                if uid not in {a, b}:
                    continue
                outro = b if a == uid else a
                titulo = _nome_pessoa(por_id.get(outro))
                para = str(outro)
            elif tipo == "todos":
                titulo = "Todos"
                para = "todos"
            else:
                continue
            try:
                msgs = con.execute(
                    """
                    SELECT id, autor_id, texto, imagem
                    FROM chat_mensagem
                    WHERE conversa_id=?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (int(conv["id"]), _CHAT_HISTORICO),
                ).fetchall()
            except sqlite3.OperationalError:
                try:
                    msgs = con.execute(
                        """
                        SELECT id, autor_id, texto
                        FROM chat_mensagem
                        WHERE conversa_id=?
                        ORDER BY id DESC
                        LIMIT ?
                        """,
                        (int(conv["id"]), _CHAT_HISTORICO),
                    ).fetchall()
                except sqlite3.OperationalError:
                    msgs = []
            if not msgs:
                continue
            mensagens = []
            for m in reversed(list(msgs)):
                autor = int(m["autor_id"] or 0)
                ultima = max(ultima, int(m["id"]))
                imagem = ""
                try:
                    imagem = str(m["imagem"] or "").strip()
                except (KeyError, IndexError):
                    imagem = ""
                mensagens.append(
                    {
                        "id": int(m["id"]),
                        "autor": "Você" if autor == uid else _nome_pessoa(por_id.get(autor)),
                        "texto": str(m["texto"] or ""),
                        "imagem": imagem,
                        "meu": autor == uid,
                    }
                )
            conversas.append(
                {
                    "id": int(conv["id"]),
                    "tipo": tipo,
                    "para": para,
                    "titulo": titulo,
                    "mensagens": mensagens,
                }
            )
    conversas.sort(key=lambda item: (0 if item["tipo"] == "todos" else 1, item["titulo"].casefold()))
    return {"pessoas": pessoas, "conversas": conversas, "ultima": ultima}


def _imagens_da_conversa(con: sqlite3.Connection, conv_id: int) -> list[str]:
    try:
        rows = con.execute(
            "SELECT imagem FROM chat_mensagem WHERE conversa_id=? AND imagem<>''",
            (conv_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    saida: list[str] = []
    for row in rows:
        caminho = str(row["imagem"] or "").strip()
        if caminho:
            saida.append(caminho)
    return saida


def apagar_chat(usuario_id: int, para: str) -> dict[str, Any]:
    """Apaga só a conversa aberta. Todos perde as mensagens e fica a linha. Pessoa some."""
    destino = str(para or "").strip()
    uid = int(usuario_id)
    imagens: list[str] = []
    with connect() as con:
        _garantir_chat(con)
        if destino.casefold() == "todos":
            row = con.execute(
                "SELECT id FROM chat_conversa WHERE tipo='todos'"
            ).fetchone()
            if not row:
                return {"apagadas": 0, "para": "todos"}
            conv_id = int(row["id"])
            imagens = _imagens_da_conversa(con, conv_id)
            cur = con.execute(
                "DELETE FROM chat_mensagem WHERE conversa_id=?",
                (conv_id,),
            )
            apagadas = int(cur.rowcount or 0)
            para_sai = "todos"
        else:
            try:
                outro_id = int(destino)
            except (TypeError, ValueError):
                raise ValueError("Escolha a conversa.") from None
            if outro_id == uid:
                raise ValueError("Escolha outra pessoa.")
            a, b = sorted((uid, outro_id))
            row = con.execute(
                """
                SELECT id FROM chat_conversa
                WHERE tipo='pessoa' AND usuario_a=? AND usuario_b=?
                """,
                (a, b),
            ).fetchone()
            if not row:
                return {"apagadas": 0, "para": str(outro_id)}
            conv_id = int(row["id"])
            imagens = _imagens_da_conversa(con, conv_id)
            cur = con.execute(
                "DELETE FROM chat_mensagem WHERE conversa_id=?",
                (conv_id,),
            )
            con.execute("DELETE FROM chat_conversa WHERE id=?", (conv_id,))
            apagadas = int(cur.rowcount or 0)
            para_sai = str(outro_id)
    for rel in imagens:
        _apagar_arquivo_rel(rel)
    return {"apagadas": apagadas, "para": para_sai}




class _ConexaoFecha(sqlite3.Connection):
    """Fecha o arquivo ao sair do `with`. O context manager do sqlite3 só dá commit."""

    def __exit__(self, exc_type, exc, tb):
        leitura = bool(getattr(self, "_leitura", False))
        try:
            if leitura:
                try:
                    self.rollback()
                except sqlite3.Error:
                    pass
            else:
                super().__exit__(exc_type, exc, tb)
        except sqlite3.Error:
            if not leitura:
                raise
        finally:
            try:
                self.close()
            except sqlite3.Error:
                pass
        return False


def _uri_somente_leitura(caminho: Path) -> str:
    """Endereço que o SQLite aceita para ler sem gravar.

    Resolver Z: vira \\\\servidor\\... e o endereço antigo era recusado
    (invalid uri authority). Aí toda leitura abria a base para gravar.
    """
    texto = str(caminho)
    if texto.startswith("\\\\"):
        resto = texto[2:].replace("\\", "/")
        partes = [quote(p, safe="") for p in resto.split("/") if p]
        return "file:////" + "/".join(partes) + "?mode=ro&nolock=1"
    unidade = caminho.drive or ""
    resto = texto[len(unidade):].replace("\\", "/").lstrip("/")
    partes = [quote(p, safe="") for p in resto.split("/") if p]
    prefixo = unidade + "/" if unidade else ""
    rede = texto.startswith("\\\\") or unidade[:1].upper() not in {"", "C"}
    params = "mode=ro&nolock=1" if rede else "mode=ro"
    return "file:" + prefixo + "/".join(partes) + "?" + params


def _connect_leitura() -> sqlite3.Connection:
    """Lê sem criar journal e sem trocar o modo do arquivo. Na rede isso evita derrubar o processo."""
    caminho = Path(DB_PATH)
    uri = _uri_somente_leitura(caminho)
    con = sqlite3.connect(uri, uri=True, timeout=20, factory=_ConexaoFecha)
    con.row_factory = sqlite3.Row
    con._leitura = True
    con.execute("PRAGMA busy_timeout = 20000")
    con.execute("PRAGMA query_only = ON")
    return con


def definir_contexto(*, usuario_id: int | None = None, modo: str = "") -> None:
    pgcompat.definir_contexto(usuario_id=usuario_id, modo=modo)


def limpar_contexto() -> None:
    pgcompat.limpar_contexto()


def connect(*, leitura: bool = False) -> sqlite3.Connection:
    if pgcompat.ativo():
        config_ambiente.validar_internet()
        return pgcompat.conectar(leitura=leitura)
    if leitura:
        try:
            return _connect_leitura()
        except sqlite3.Error:
            pass
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        DOCS_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    con = sqlite3.connect(str(DB_PATH), timeout=30, factory=_ConexaoFecha)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 30000")
    # WAL não é confiável em pasta de rede (UNC / Y: / Z:); DELETE + timeout.
    # Só troca o journal se ainda não estiver no modo certo (a troca trava o arquivo).
    try:
        db = str(DB_PATH)
        unc = db.startswith("\\\\") or str(ROOT).startswith("\\\\")
        unidade_db = Path(db).drive[:1].upper() if Path(db).drive else ""
        unidade_root = ROOT.drive[:1].upper() if ROOT.drive else ""
        desejado = (
            "DELETE"
            if unc or unidade_db not in {"", "C"} or unidade_root not in {"", "C"}
            else "WAL"
        )
        atual = con.execute("PRAGMA journal_mode").fetchone()
        modo = str(atual[0] if atual else "").upper()
        if modo != desejado:
            con.execute(f"PRAGMA journal_mode = {desejado}").fetchone()
    except sqlite3.Error:
        pass
    return con


def _schema_pronto(con: sqlite3.Connection) -> bool:
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='usuarios'"
    ).fetchone()
    return bool(row)


def init_db() -> None:
    if pgcompat.ativo():
        config_ambiente.validar_internet()
        with pgcompat.contexto_banco(modo="sistema"):
            con = connect()
        try:
            if not _schema_pronto(con):
                raise BancoSomenteLeitura(
                    "O Supabase ainda não tem as tabelas deste sistema. "
                    "Aplique a migration do repositório antes de publicar."
                )
        finally:
            con.close()
        return
    gravavel = pasta_data_gravavel()
    try:
        con = connect()
    except sqlite3.Error as exc:
        raise BancoSomenteLeitura(
            "Não abri data\\vortech.db. Confira se a pasta de rede está acessível "
            "e se data\ tem permissão Modificar."
        ) from exc
    try:
        if not gravavel:
            if _schema_pronto(con):
                print(
                    "Aviso: data\ está somente leitura neste PC. "
                    "Abrindo a base sem migrar. Peça ao TI Modificar em data\ "
                    "para gravar (SQLite precisa criar o journal)."
                )
                return
            raise BancoSomenteLeitura(
                "A pasta data\ na rede está somente leitura e a base ainda não existe. "
                "Peça ao TI: Modificar em data\ (Usuários autenticados / S-1-5-11)."
            )
        _init_db_migrar(con)
    except sqlite3.OperationalError as exc:
        texto = str(exc).lower()
        if "readonly" in texto or "read-only" in texto or "attempt to write" in texto:
            if _schema_pronto(con):
                print(
                    "Aviso: não migrei a base (somente leitura). "
                    "Seguindo com o schema atual. TI: Modificar em data\."
                )
                return
            raise BancoSomenteLeitura(
                "Não foi possível gravar em data\\vortech.db (somente leitura). "
                "Peça ao TI: permissão Modificar na pasta data\ da rede."
            ) from exc
        raise
    finally:
        con.close()


def _init_db_migrar(con: sqlite3.Connection) -> None:
    con.executescript(
            """
            CREATE TABLE IF NOT EXISTS sites (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              end_id_vortech TEXT NOT NULL UNIQUE,
              index_site INTEGER,
              id_tim TEXT,
              end_id_tim TEXT,
              oc TEXT,
              projeto TEXT NOT NULL,
              regional TEXT,
              uf TEXT,
              municipio TEXT,
              lat REAL,
              long REAL,
              altura_ev REAL,
              rf_azimute TEXT,
              tx TEXT,
              atendimento TEXT,
              focal TEXT,
              lote TEXT,
              cand_sarf TEXT,
              candidato_aprovado TEXT,
              valor_aluguel TEXT,
              status_geral TEXT,
              status_detalhado TEXT,
              status_licenciamento TEXT,
              numero_medidor TEXT,
              observacao TEXT,
              acionamento TEXT,
              prioridade TEXT,
              cancelado INTEGER NOT NULL DEFAULT 0,
              site_book_ok INTEGER NOT NULL DEFAULT 0,
              atualizado_em TEXT,
              criado_em TEXT DEFAULT (datetime('now','localtime'))
            );

            CREATE TABLE IF NOT EXISTS etapas (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
              chave TEXT NOT NULL,
              planejado TEXT,
              real TEXT,
              UNIQUE(site_id, chave)
            );

            CREATE TABLE IF NOT EXISTS documentos (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
              tipo TEXT NOT NULL,
              nome_arquivo TEXT NOT NULL,
              caminho TEXT NOT NULL,
              tamanho INTEGER,
              enviado_em TEXT DEFAULT (datetime('now','localtime')),
              UNIQUE(site_id, tipo, nome_arquivo)
            );

            CREATE TABLE IF NOT EXISTS doc_ok (
              site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
              tipo TEXT NOT NULL,
              ok_manual INTEGER NOT NULL DEFAULT 0,
              atualizado_em TEXT DEFAULT (datetime('now','localtime')),
              PRIMARY KEY (site_id, tipo)
            );

            CREATE TABLE IF NOT EXISTS meta (
              chave TEXT PRIMARY KEY,
              valor TEXT
            );

            CREATE TABLE IF NOT EXISTS imports (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              arquivo TEXT,
              semana TEXT,
              total_sites INTEGER,
              criado_em TEXT DEFAULT (datetime('now','localtime'))
            );

            CREATE TABLE IF NOT EXISTS usuarios (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              login TEXT NOT NULL UNIQUE COLLATE NOCASE,
              senha_hash TEXT NOT NULL,
              nome TEXT NOT NULL,
              email TEXT NOT NULL DEFAULT '',
              ativo INTEGER NOT NULL DEFAULT 1,
              is_admin INTEGER NOT NULL DEFAULT 0,
              papel TEXT NOT NULL DEFAULT 'usuario',
              deve_trocar_senha INTEGER NOT NULL DEFAULT 0,
              criado_em TEXT DEFAULT (datetime('now','localtime')),
              atualizado_em TEXT DEFAULT (datetime('now','localtime'))
            );
            """
    )
    _garantir_coluna_usuarios(
        con, "deve_trocar_senha", "INTEGER NOT NULL DEFAULT 0"
    )
    _garantir_coluna_usuarios(con, "email", "TEXT NOT NULL DEFAULT ''")
    _garantir_coluna_usuarios(con, "pode_gravar", "INTEGER NOT NULL DEFAULT 1")
    con.execute(
        "UPDATE usuarios SET pode_gravar=1 WHERE login='adm' COLLATE NOCASE"
    )
    _migrar_admin_principal(con)
    _migrar_troca_senha_provisoria(con)
    _migrar_doc_ok_legado(con)
    _limpar_ok_sem_anexo(con)
    _garantir_colunas_sites_todas(con)
    _garantir_tabelas_financeiro(con)
    aplicar_index_sites_oficial(con)
    _migrar_energia_para_cadastro(con)
    _migrar_medidor_vs_concessionaria_v1(con)
    _migrar_etapas_sar_v1(con)
    _limpar_etapas_obsoletas(con)
    _migrar_acessos_v1(con)
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS aviso_visto (
          usuario_id INTEGER NOT NULL,
          aviso_id INTEGER NOT NULL,
          PRIMARY KEY (usuario_id, aviso_id)
        )
        """
    )
    _garantir_recado(con)
    _garantir_chat(con)
    con.commit()


def _migrar_acessos_v1(con: sqlite3.Connection) -> None:
    """Marca inicial: conta principal com tudo; as outras com o que a tela já liberava."""
    _garantir_coluna_usuarios(con, "acessos", "TEXT NOT NULL DEFAULT ''")
    rows = con.execute(
        "SELECT id, login, is_admin, pode_gravar, acessos FROM usuarios"
    ).fetchall()
    for row in rows:
        if str(row["acessos"] or "").strip():
            continue
        eh_admin = str(row["login"] or "").casefold() == "adm" or int(row["is_admin"] or 0) == 1
        if eh_admin:
            dados = acessos_completo()
        else:
            pode = row["pode_gravar"]
            gravar = True if pode is None else int(pode or 0) != 0
            dados = acessos_padrao_comum(gravar)
        con.execute(
            "UPDATE usuarios SET acessos=? WHERE id=?",
            (json.dumps(dados, ensure_ascii=False), row["id"]),
        )
    con.execute(
        """
        INSERT INTO meta (chave, valor) VALUES ('acessos_menu_v1', '1')
        ON CONFLICT(chave) DO UPDATE SET valor='1'
        """
    )


def _migrar_admin_principal(con: sqlite3.Connection) -> None:
    """Garante o administrador principal e migra o seed legado."""
    migrado = con.execute(
        "SELECT 1 FROM meta WHERE chave='admin_principal_adm_v1'"
    ).fetchone()
    if not migrado:
        adm = con.execute(
            "SELECT id FROM usuarios WHERE login='adm' COLLATE NOCASE"
        ).fetchone()
        legado = con.execute(
            "SELECT id FROM usuarios WHERE login='leandro' COLLATE NOCASE"
        ).fetchone()
        senha_hash = generate_password_hash("adm@1111")

        if adm:
            con.execute(
                """
                UPDATE usuarios
                SET senha_hash=?, nome='Administrador', ativo=1,
                    is_admin=1, papel='admin',
                    atualizado_em=datetime('now','localtime')
                WHERE id=?
                """,
                (senha_hash, adm["id"]),
            )
            if legado and legado["id"] != adm["id"]:
                con.execute(
                    """
                    UPDATE usuarios
                    SET ativo=0, is_admin=0, papel='usuario',
                        atualizado_em=datetime('now','localtime')
                    WHERE id=?
                    """,
                    (legado["id"],),
                )
        elif legado:
            con.execute(
                """
                UPDATE usuarios
                SET login='adm', senha_hash=?, nome='Administrador', ativo=1,
                    is_admin=1, papel='admin',
                    atualizado_em=datetime('now','localtime')
                WHERE id=?
                """,
                (senha_hash, legado["id"]),
            )
        else:
            con.execute(
                """
                INSERT INTO usuarios (login, senha_hash, nome, ativo, is_admin, papel)
                VALUES ('adm', ?, 'Administrador', 1, 1, 'admin')
                """,
                (senha_hash,),
            )

        con.execute(
            """
            INSERT INTO meta (chave, valor) VALUES ('admin_principal_adm_v1', '1')
            ON CONFLICT(chave) DO UPDATE SET valor='1'
            """
        )

    con.execute(
        """
        UPDATE usuarios
        SET is_admin=CASE WHEN login='adm' COLLATE NOCASE THEN 1 ELSE 0 END,
            papel=CASE WHEN login='adm' COLLATE NOCASE THEN 'admin' ELSE 'usuario' END,
            ativo=CASE WHEN login='adm' COLLATE NOCASE THEN 1 ELSE ativo END,
            deve_trocar_senha=CASE
                WHEN login='adm' COLLATE NOCASE THEN 0
                ELSE deve_trocar_senha
            END
        """
    )


def senha_provisoria_padrao(login: str) -> str:
    return f"{(login or '').strip()}@123"


def senha_e_provisoria_padrao(login: str, senha: str) -> bool:
    login = (login or "").strip()
    if not login or login.casefold() == "adm":
        return False
    return (senha or "") == senha_provisoria_padrao(login)


def hash_ainda_provisorio(login: str, senha_hash: str) -> bool:
    login = (login or "").strip()
    if not login or login.casefold() == "adm" or not senha_hash:
        return False
    try:
        return check_password_hash(senha_hash, senha_provisoria_padrao(login))
    except (ValueError, TypeError):
        return False


def usuario_precisa_trocar_senha(
    usuario: dict[str, Any] | None,
    senha_digitada: str | None = None,
) -> bool:
    """Adm nunca. Demais: flag OU senha ainda no padrão login@123."""
    if not usuario:
        return False
    login = usuario.get("login") or ""
    if login.casefold() == "adm":
        return False
    if bool(usuario.get("deve_trocar_senha")):
        return True
    if senha_digitada is not None:
        return senha_e_provisoria_padrao(login, senha_digitada)
    return False


def marcar_deve_trocar_senha(usuario_id: int) -> None:
    with pgcompat.contexto_banco(modo="sistema"):
        with connect() as con:
            con.execute(
                """
                UPDATE usuarios
                SET deve_trocar_senha=1,
                    atualizado_em=datetime('now','localtime')
                WHERE id=? AND login<>'adm' COLLATE NOCASE
                """,
                (usuario_id,),
            )


def _migrar_troca_senha_provisoria(con: sqlite3.Connection) -> None:
    """Quem ainda está com senha login@123 passa a ser obrigado a trocar."""
    try:
        rows = con.execute(
            "SELECT id, login, senha_hash, deve_trocar_senha FROM usuarios"
        ).fetchall()
    except sqlite3.Error:
        return
    for row in rows:
        login = row["login"] or ""
        if login.casefold() == "adm":
            continue
        if int(row["deve_trocar_senha"] or 0):
            continue
        if hash_ainda_provisorio(login, row["senha_hash"] or ""):
            con.execute(
                """
                UPDATE usuarios
                SET deve_trocar_senha=1,
                    atualizado_em=datetime('now','localtime')
                WHERE id=?
                """,
                (row["id"],),
            )


def get_usuario_por_login(login: str) -> dict[str, Any] | None:
    with connect() as con:
        row = con.execute(
            "SELECT * FROM usuarios WHERE login=? COLLATE NOCASE",
            ((login or "").strip(),),
        ).fetchone()
    return _row(row)


def get_usuario(usuario_id: int) -> dict[str, Any] | None:
    with connect(leitura=True) as con:
        row = con.execute("SELECT * FROM usuarios WHERE id=?", (usuario_id,)).fetchone()
    return _row(row)


def listar_usuarios() -> list[dict[str, Any]]:
    with connect() as con:
        rows = con.execute(
            """
            SELECT * FROM usuarios
            ORDER BY nome COLLATE NOCASE, login COLLATE NOCASE
            """
        ).fetchall()
    saida: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item.pop("senha_hash", None)
        if "pode_gravar" not in item:
            item["pode_gravar"] = 1
        publico = usuario_publico(item)
        if publico:
            saida.append(publico)
    return saida


def criar_usuario(
    *,
    login: str,
    senha: str,
    nome: str,
    email: str = "",
    is_admin: bool = False,
    papel: str = "usuario",
    pode_gravar: bool = True,
    acessos: dict[str, Any] | None = None,
) -> dict[str, Any]:
    login = (login or "").strip()
    nome = (nome or "").strip()
    email = (email or "").strip()
    senha = senha or ""
    if not login or not nome:
        raise ValueError("Informe logon e nome.")
    if len(login) < 3 or any(c.isspace() for c in login):
        raise ValueError("O logon deve ter ao menos 3 caracteres e não pode conter espaços.")
    if len(senha) < 8:
        raise ValueError("A senha deve ter ao menos 8 caracteres.")
    papel = "admin" if is_admin else ((papel or "usuario").strip() or "usuario")
    eh_admin = login.casefold() == "adm" or is_admin
    if eh_admin:
        dados = acessos_completo()
    elif acessos is None:
        dados = acessos_padrao_comum(bool(pode_gravar))
    else:
        dados = normalizar_acessos(acessos)
    gravar = 1 if eh_admin or any(item["escrita"] for item in dados["menu"].values()) else 0
    try:
        with connect() as con:
            cur = con.execute(
                """
                INSERT INTO usuarios (
                    login, senha_hash, nome, email, ativo, is_admin, papel,
                    deve_trocar_senha, pode_gravar, acessos
                )
                VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
                """,
                (
                    login,
                    generate_password_hash(senha),
                    nome,
                    email,
                    1 if is_admin else 0,
                    papel,
                    0 if login.casefold() == "adm" else 1,
                    gravar,
                    json.dumps(dados, ensure_ascii=False),
                ),
            )
            usuario_id = int(cur.lastrowid)
    except sqlite3.IntegrityError as exc:
        raise ValueError("Este logon já está em uso.") from exc
    return get_usuario(usuario_id) or {}


def atualizar_usuario(usuario_id: int, campos: dict[str, Any]) -> dict[str, Any] | None:
    atual = get_usuario(usuario_id)
    if not atual:
        return None
    sets: list[str] = []
    params: list[Any] = []
    if "login" in campos:
        login = str(campos.get("login") or "").strip()
        if len(login) < 3 or any(c.isspace() for c in login):
            raise ValueError("O logon deve ter ao menos 3 caracteres e não pode conter espaços.")
        sets.append("login=?")
        params.append(login)
    if "nome" in campos:
        nome = str(campos.get("nome") or "").strip()
        if not nome:
            raise ValueError("Informe o nome.")
        sets.append("nome=?")
        params.append(nome)
    if "email" in campos:
        sets.append("email=?")
        params.append(str(campos.get("email") or "").strip())
    if "senha" in campos and campos.get("senha"):
        senha = str(campos["senha"])
        if len(senha) < 8:
            raise ValueError("A senha deve ter ao menos 8 caracteres.")
        sets.append("senha_hash=?")
        params.append(generate_password_hash(senha))
        if atual["login"].casefold() != "adm":
            sets.append("deve_trocar_senha=?")
            params.append(1)
    is_admin = bool(campos.get("is_admin", atual["is_admin"]))
    if "is_admin" in campos:
        sets.append("is_admin=?")
        params.append(1 if is_admin else 0)
    if "papel" in campos or "is_admin" in campos:
        papel = "admin" if is_admin else str(campos.get("papel") or "usuario").strip()
        sets.append("papel=?")
        params.append(papel or "usuario")
    if "ativo" in campos:
        sets.append("ativo=?")
        params.append(1 if bool(campos["ativo"]) else 0)
    if "pode_gravar" in campos and "acessos" not in campos:
        if _eh_conta_admin(atual):
            sets.append("pode_gravar=?")
            params.append(1)
        else:
            sets.append("pode_gravar=?")
            params.append(1 if bool(campos["pode_gravar"]) else 0)
    if "acessos" in campos:
        completo = _eh_conta_admin(atual)
        dados = normalizar_acessos(campos.get("acessos"), completo=completo)
        sets.append("acessos=?")
        params.append(json.dumps(dados, ensure_ascii=False))
        sets.append("pode_gravar=?")
        params.append(
            1 if completo or any(item["escrita"] for item in dados["menu"].values()) else 0
        )
    if not sets:
        return atual
    sets.append("atualizado_em=datetime('now','localtime')")
    params.append(usuario_id)
    try:
        with connect() as con:
            con.execute(f"UPDATE usuarios SET {', '.join(sets)} WHERE id=?", params)
    except sqlite3.IntegrityError as exc:
        raise ValueError("Este logon já está em uso.") from exc
    return get_usuario(usuario_id)


def excluir_usuario(usuario_id: int) -> bool:
    """Remove a pessoa e os rastros só dela. A conta principal permanece."""
    usuario = get_usuario(usuario_id)
    if not usuario:
        return False
    if str(usuario.get("login") or "").casefold() == "adm":
        raise ValueError("A conta principal não pode ser deletada.")
    uid = int(usuario_id)
    with connect() as con:
        def _tem(nome: str) -> bool:
            row = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='"
                + nome
                + "'"
            ).fetchone()
            return row is not None

        if _tem("aviso_visto"):
            con.execute("DELETE FROM aviso_visto WHERE usuario_id=?", (uid,))
        if _tem("recado_visto"):
            con.execute("DELETE FROM recado_visto WHERE usuario_id=?", (uid,))
        if _tem("chat_conversa") and _tem("chat_mensagem"):
            conversas = con.execute(
                """
                SELECT id FROM chat_conversa
                WHERE tipo='pessoa' AND (usuario_a=? OR usuario_b=?)
                """,
                (uid, uid),
            ).fetchall()
            for conversa in conversas:
                conv_id = int(conversa["id"])
                con.execute(
                    "DELETE FROM chat_mensagem WHERE conversa_id=?", (conv_id,)
                )
                con.execute("DELETE FROM chat_conversa WHERE id=?", (conv_id,))
        apagados = con.execute("DELETE FROM usuarios WHERE id=?", (uid,))
        if int(getattr(apagados, "rowcount", 0) or 0) < 1:
            return False
    return True


def redefinir_senha_provisoria(usuario_id: int, senha: str) -> None:
    usuario = get_usuario(usuario_id)
    if not usuario:
        raise ValueError("Usuário não encontrado.")
    if usuario["login"].casefold() == "adm":
        raise ValueError("A senha do adm não pode ser redefinida por e-mail.")
    with connect() as con:
        con.execute(
            """
            UPDATE usuarios
            SET senha_hash=?, deve_trocar_senha=1,
                atualizado_em=datetime('now','localtime')
            WHERE id=?
            """,
            (generate_password_hash(senha), usuario_id),
        )


def trocar_senha_primeiro_acesso(usuario_id: int, senha_atual: str, nova_senha: str) -> None:
    usuario = get_usuario(usuario_id)
    if not usuario:
        raise ValueError("Usuário não encontrado.")
    if not check_password_hash(usuario["senha_hash"], senha_atual or ""):
        raise ValueError("A senha atual está incorreta.")
    if len(nova_senha or "") < 8:
        raise ValueError("A nova senha deve ter ao menos 8 caracteres.")
    if check_password_hash(usuario["senha_hash"], nova_senha):
        raise ValueError("A nova senha deve ser diferente da senha atual.")
    novo_hash = generate_password_hash(nova_senha)
    # Usa modo='sistema' porque colaboradores sem pode_gravar=1 têm UPDATE
    # bloqueado silenciosamente pelo RLS (usuarios_update -> liberado_gravacao).
    with pgcompat.contexto_banco(modo="sistema"):
        with connect() as con:
            cur = con.execute(
                """
                UPDATE usuarios
                SET senha_hash=?, deve_trocar_senha=0,
                    atualizado_em=datetime('now','localtime')
                WHERE id=?
                """,
                (novo_hash, usuario_id),
            )
            if cur.rowcount < 1:
                raise ValueError(
                    "Não foi possível salvar a nova senha. Tente novamente."
                )
        atualizado = get_usuario(usuario_id)
    if (
        not atualizado
        or int(atualizado.get("deve_trocar_senha") or 0) != 0
        or not check_password_hash(atualizado.get("senha_hash") or "", nova_senha)
    ):
        raise ValueError(
            "A alteração de senha não foi confirmada no banco. Tente novamente."
        )


def _row(r: sqlite3.Row | None) -> dict[str, Any] | None:
    if r is None:
        return None
    return dict(r)


COLUNAS_SITES_GARANTIR: tuple[tuple[str, str], ...] = (
    ("altura_ev", "REAL"),
    ("rf_azimute", "TEXT"),
    ("tx", "TEXT"),
    ("concessionaria_energia", "TEXT"),
    ("fornecedor_aquisicao", "TEXT"),
    ("fornecedor_licenciamento", "TEXT"),
    ("fornecedor_construcao", "TEXT"),
    ("numero_medidor", "TEXT"),
    ("candidato_aprovado", "TEXT"),
    ("valor_aluguel", "TEXT"),
    ("status_geral", "TEXT"),
    ("status_detalhado", "TEXT"),
    ("status_licenciamento", "TEXT"),
    ("observacao", "TEXT"),
    ("cand_sarf", "TEXT"),
    ("atendimento", "TEXT"),
    ("focal", "TEXT"),
    ("oc", "TEXT"),
    ("id_tim", "TEXT"),
    ("end_id_tim", "TEXT"),
    ("regional", "TEXT"),
    ("uf", "TEXT"),
    ("municipio", "TEXT"),
    ("lat", "REAL"),
    ("long", "REAL"),
    ("index_site", "INTEGER"),
    ("mobilizacao_previsto", "TEXT"),
    ("mobilizacao_real", "TEXT"),
    ("estrutura_vertical_previsto", "TEXT"),
    ("estrutura_vertical_real", "TEXT"),
)


def _garantir_coluna_tabela(
    con: sqlite3.Connection, tabela: str, coluna: str, tipo: str
) -> bool:
    """ADD COLUMN se faltar. Não apaga nem faz UPDATE destrutivo."""
    cols = {r[1] for r in con.execute(f"PRAGMA table_info({tabela})").fetchall()}
    if coluna not in cols:
        con.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")
        return True
    return False


def _garantir_coluna_sites(con: sqlite3.Connection, coluna: str, tipo: str) -> bool:
    return _garantir_coluna_tabela(con, "sites", coluna, tipo)


def _garantir_colunas_sites_todas(con: sqlite3.Connection) -> list[str]:
    added: list[str] = []
    for coluna, tipo in COLUNAS_SITES_GARANTIR:
        if _garantir_coluna_sites(con, coluna, tipo):
            added.append(coluna)
    return added


# Locação + cliente atual (1:1 por site). Valor da locação fica em sites.valor_aluguel.
COLUNAS_FIN_LOCACAO: tuple[tuple[str, str], ...] = (
    ("locador_contato", "TEXT"),
    ("locador_proprietario", "TEXT"),
    ("locador_cpf_cnpj", "TEXT"),
    ("locador_telefone1", "TEXT"),
    ("locador_telefone2", "TEXT"),
    ("locador_email1", "TEXT"),
    ("locador_email2", "TEXT"),
    ("locacao_periodicidade", "TEXT"),
    ("locacao_dia_vencimento", "INTEGER"),
    ("locacao_forma_pagamento", "TEXT"),
    ("pix_tipo_chave", "TEXT"),
    ("pix_chave", "TEXT"),
    ("banco_nome", "TEXT"),
    ("banco_agencia", "TEXT"),
    ("banco_conta", "TEXT"),
    ("banco_tipo_conta", "TEXT"),
    ("banco_titular", "TEXT"),
    ("banco_cpf_cnpj", "TEXT"),
    ("contrato_inicio", "TEXT"),
    ("contrato_fim", "TEXT"),
    ("tempo_locacao_meses", "INTEGER"),
    ("indice_reajuste", "TEXT"),
    ("reajuste_mes", "INTEGER"),
    ("reajuste_periodicidade", "TEXT"),
    ("reajuste_percentual", "TEXT"),
    ("locacao_observacao", "TEXT"),
    ("cliente_contrato_mla", "TEXT"),
    ("cliente_valor", "TEXT"),
    ("cliente_inicio", "TEXT"),
    ("cliente_fim", "TEXT"),
    ("cliente_carencia_meses", "INTEGER"),
    ("cliente_primeiro_faturamento", "TEXT"),
    ("cliente_capex", "TEXT"),
    ("cliente_dia_pagamento", "INTEGER"),
    ("cliente_indice_reajuste", "TEXT"),
    ("cliente_observacao", "TEXT"),
    ("atualizado_em", "TEXT"),
)

COLUNAS_FIN_ENTRANTES: tuple[tuple[str, str], ...] = (
    ("operadora", "TEXT"),
    ("valor", "TEXT"),
    ("data_inicio", "TEXT"),
    ("data_fim", "TEXT"),
    ("status", "TEXT"),
    ("observacao", "TEXT"),
    ("ordem", "INTEGER NOT NULL DEFAULT 0"),
)

COLUNAS_FIN_FATURAMENTOS: tuple[tuple[str, str], ...] = (
    ("tipo", "TEXT NOT NULL"),
    ("entrante_id", "INTEGER"),
    ("competencia", "TEXT"),
    ("valor", "TEXT"),
    ("data_evento", "TEXT"),
    ("situacao", "TEXT"),
    ("ordem", "INTEGER NOT NULL DEFAULT 0"),
)

COLUNAS_FIN_COMPROVANTES: tuple[tuple[str, str], ...] = (
    ("faturamento_id", "INTEGER NOT NULL"),
    ("nome_arquivo", "TEXT"),
    ("caminho", "TEXT"),
    ("tamanho", "INTEGER"),
    ("enviado_em", "TEXT"),
)

CAMPOS_FIN_LOCACAO: tuple[str, ...] = (
    "locador_contato",
    "locador_proprietario",
    "locador_cpf_cnpj",
    "locador_telefone1",
    "locador_telefone2",
    "locador_email1",
    "locador_email2",
    "locacao_periodicidade",
    "locacao_dia_vencimento",
    "locacao_forma_pagamento",
    "pix_tipo_chave",
    "pix_chave",
    "banco_nome",
    "banco_agencia",
    "banco_conta",
    "banco_tipo_conta",
    "banco_titular",
    "banco_cpf_cnpj",
    "contrato_inicio",
    "contrato_fim",
    "tempo_locacao_meses",
    "indice_reajuste",
    "reajuste_mes",
    "reajuste_periodicidade",
    "reajuste_percentual",
    "locacao_observacao",
)

CAMPOS_FIN_CLIENTE: tuple[str, ...] = (
    "cliente_contrato_mla",
    "cliente_valor",
    "cliente_inicio",
    "cliente_fim",
    "cliente_carencia_meses",
    "cliente_primeiro_faturamento",
    "cliente_capex",
    "cliente_dia_pagamento",
    "cliente_indice_reajuste",
    "cliente_observacao",
)

CAMPOS_FIN_DATAS: frozenset[str] = frozenset(
    {
        "contrato_inicio",
        "contrato_fim",
        "cliente_inicio",
        "cliente_fim",
        "cliente_primeiro_faturamento",
        "data_inicio",
        "data_fim",
    }
)


def _garantir_tabelas_financeiro(con: sqlite3.Connection) -> None:
    cols_loc = ",\n              ".join(
        f"{nome} {tipo}" for nome, tipo in COLUNAS_FIN_LOCACAO
    )
    cols_ent = ",\n              ".join(
        f"{nome} {tipo}" for nome, tipo in COLUNAS_FIN_ENTRANTES
    )
    cols_fat = ",\n              ".join(
        f"{nome} {tipo}" for nome, tipo in COLUNAS_FIN_FATURAMENTOS
    )
    cols_comp = ",\n              ".join(
        f"{nome} {tipo}" for nome, tipo in COLUNAS_FIN_COMPROVANTES
    )
    con.executescript(
        f"""
        CREATE TABLE IF NOT EXISTS financeiro_locacao (
          site_id INTEGER PRIMARY KEY REFERENCES sites(id) ON DELETE CASCADE,
          {cols_loc}
        );
        CREATE TABLE IF NOT EXISTS financeiro_entrantes (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
          {cols_ent}
        );
        CREATE INDEX IF NOT EXISTS idx_fin_entrantes_site
          ON financeiro_entrantes(site_id);
        CREATE TABLE IF NOT EXISTS financeiro_faturamentos (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
          {cols_fat}
        );
        CREATE INDEX IF NOT EXISTS idx_fin_fat_site
          ON financeiro_faturamentos(site_id, tipo);
        CREATE TABLE IF NOT EXISTS financeiro_comprovantes (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          {cols_comp}
        );
        CREATE INDEX IF NOT EXISTS idx_fin_comp_fat
          ON financeiro_comprovantes(faturamento_id);
        """
    )
    for coluna, tipo in COLUNAS_FIN_LOCACAO:
        _garantir_coluna_tabela(con, "financeiro_locacao", coluna, tipo)
    for coluna, tipo in COLUNAS_FIN_ENTRANTES:
        _garantir_coluna_tabela(con, "financeiro_entrantes", coluna, tipo)
    for coluna, tipo in COLUNAS_FIN_FATURAMENTOS:
        _garantir_coluna_tabela(con, "financeiro_faturamentos", coluna, tipo)
    for coluna, tipo in COLUNAS_FIN_COMPROVANTES:
        _garantir_coluna_tabela(con, "financeiro_comprovantes", coluna, tipo)


def exibir_index_site(valor: Any) -> str:
    """INDEX gravado (vazio se o site não está na tabela oficial)."""
    if valor is None or valor == "":
        return ""
    try:
        return str(int(valor))
    except (TypeError, ValueError):
        return str(valor).strip()


def chave_ordem_index(site: dict[str, Any]) -> tuple:
    """Projeto oficial, depois INDEX numérico (1,2,10), vazios por último."""
    proj = str(site.get("projeto") or "").strip().upper()
    if proj == "ULTRA LOW COST":
        ordem_proj = 0
    elif "B2C" in proj:
        ordem_proj = 1
    else:
        ordem_proj = 2
    bruto = site.get("index_site")
    try:
        numero = int(bruto) if bruto is not None and bruto != "" else None
    except (TypeError, ValueError):
        numero = None
    end_id = str(site.get("end_id_vortech") or "").casefold()
    return (ordem_proj, numero is None, numero if numero is not None else 0, end_id)


def ordenar_sites_por_index(sites: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """1, 2, 3… por projeto (ULC, depois B2C). Não mistura 1, 10, 2."""
    return sorted(sites, key=chave_ordem_index)


def aplicar_index_sites_oficial(con: sqlite3.Connection) -> int:
    """UPDATE index_site pelos END_ID oficiais. Não inventa número."""
    n = 0
    for end_id, indice in INDEX_SITES_OFICIAL.items():
        cur = con.execute(
            "UPDATE sites SET index_site=? WHERE end_id_vortech=? COLLATE NOCASE",
            (int(indice), end_id),
        )
        n += int(cur.rowcount or 0)
    return n


def garantir_schema_em(path: Path) -> dict[str, Any]:
    """ALTER TABLE sites nas colunas que faltarem, sem apagar dados."""
    path = Path(path)
    if not path.is_file():
        return {"ok": False, "path": str(path), "erro": "arquivo ausente", "added": []}
    con = sqlite3.connect(str(path), timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout = 30000")
    try:
        tabelas = {
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "sites" not in tabelas:
            return {"ok": False, "path": str(path), "erro": "sem tabela sites", "added": []}
        added = _garantir_colunas_sites_todas(con)
        n_idx = aplicar_index_sites_oficial(con)
        con.commit()
        return {"ok": True, "path": str(path), "added": added, "index_atualizados": n_idx}
    finally:
        con.close()


def _garantir_coluna_usuarios(con: sqlite3.Connection, coluna: str, tipo: str) -> None:
    cols = {r[1] for r in con.execute("PRAGMA table_info(usuarios)").fetchall()}
    if coluna not in cols:
        con.execute(f"ALTER TABLE usuarios ADD COLUMN {coluna} {tipo}")


def _migrar_energia_para_cadastro(con: sqlite3.Connection) -> None:
    """Leva 'Fornecimento de Energia' (etapa) para sites.concessionaria_energia."""
    row = con.execute(
        "SELECT valor FROM meta WHERE chave='concessionaria_energia_migrada_v1'"
    ).fetchone()
    if row:
        return
    for r in con.execute(
        """
        SELECT site_id, real, planejado FROM etapas
        WHERE chave IN ('energia', 'energia_definitiva', 'energia_provisoria')
        """
    ).fetchall():
        valor = (r["real"] or r["planejado"] or "").strip()
        if not valor:
            continue
        atual = con.execute(
            "SELECT concessionaria_energia FROM sites WHERE id=?",
            (r["site_id"],),
        ).fetchone()
        if atual and (atual["concessionaria_energia"] or "").strip():
            continue
        con.execute(
            "UPDATE sites SET concessionaria_energia=? WHERE id=?",
            (valor, r["site_id"]),
        )
    con.execute(
        """
        DELETE FROM etapas
        WHERE chave IN ('energia', 'energia_definitiva', 'energia_provisoria')
        """
    )
    con.execute(
        "INSERT OR REPLACE INTO meta (chave, valor) VALUES ('concessionaria_energia_migrada_v1', '1')"
    )


_RE_MEDIDOR_PREFIXO = re.compile(
    r"^\s*medidor\s*[-–—:]\s*(.+?)\s*$",
    re.IGNORECASE | re.DOTALL,
)
_RE_ENERGIA_PROVISORIA = re.compile(
    r"^\s*energia\s+provis[oó]ria\s*$",
    re.IGNORECASE,
)
_CONCESSIONARIAS = frozenset(
    {
        "CEMIG",
        "LIGHT",
        "ENEL",
        "ELFSM",
        "CPFL",
        "COELBA",
        "CELPE",
        "COSERN",
        "COELCE",
        "CELESC",
        "CEEE",
        "CEMAR",
        "CEPISA",
        "CERON",
        "ENERGISA",
        "EQUATORIAL",
        "EDP",
        "AMPLA",
        "ELEKTRO",
        "ELETROPAULO",
        "COPEL",
        "RGE",
        "ENEL RJ",
        "ENEL SP",
        "ENEL CE",
    }
)


def _txt_energia(valor: Any) -> str | None:
    texto = "" if valor is None else str(valor).strip()
    return texto or None


def _codigo_medidor_de(texto: str) -> str | None:
    achado = _RE_MEDIDOR_PREFIXO.match(texto)
    if not achado:
        return None
    codigo = (achado.group(1) or "").strip()
    return codigo or None


def _eh_energia_provisoria(texto: str) -> bool:
    return bool(_RE_ENERGIA_PROVISORIA.match(texto))


def _eh_concessionaria(texto: str) -> bool:
    nome = re.sub(r"\s+", " ", texto).strip().upper()
    return nome in _CONCESSIONARIAS


def exibir_numero_medidor(valor: Any) -> str:
    """Número/código puro — sem o prefixo 'Medidor -'."""
    texto = _txt_energia(valor)
    if not texto:
        return ""
    if _eh_energia_provisoria(texto) or _eh_concessionaria(texto):
        return ""
    return _codigo_medidor_de(texto) or texto


def exibir_concessionaria(valor: Any) -> str:
    """Só fornecedor de energia; medidor e Energia Provisória ficam vazios."""
    texto = _txt_energia(valor)
    if not texto:
        return ""
    if _codigo_medidor_de(texto) or _eh_energia_provisoria(texto):
        return ""
    return texto


def aplicar_separacao_energia(
    concessionaria: Any, medidor: Any
) -> tuple[str | None, str | None]:
    """Separa Número Medidor x Fornecedor de Energia.

    'Medidor - XXX' → numero_medidor=XXX; CEMIG/LIGHT/ENEL/ELFSM ficam no
    fornecedor; 'Energia Provisória' não vai para nenhum dos dois.
    """
    conc = _txt_energia(concessionaria)
    med = _txt_energia(medidor)

    if med:
        codigo_no_medidor = _codigo_medidor_de(med)
        if codigo_no_medidor:
            med = codigo_no_medidor
        elif _eh_energia_provisoria(med):
            med = None
        elif _eh_concessionaria(med):
            if not conc:
                conc = med
            med = None

    extraido = None
    if conc:
        extraido = _codigo_medidor_de(conc)
        if extraido:
            conc = None
        elif _eh_energia_provisoria(conc):
            conc = None

    if extraido and not med:
        med = extraido

    return conc, med


def aplicar_separacao_energia_sites(con: sqlite3.Connection) -> dict[str, Any]:
    """Corrige sites já gravados. Idempotente. Não sobrescreve medidor preenchido."""
    stats: dict[str, Any] = {
        "alterado": 0,
        "para_medidor": 0,
        "concessionaria": 0,
        "provisoria_limpa": 0,
        "medidor_preservado": 0,
        "exemplos_medidor": [],
        "exemplos_concessionaria": [],
        "exemplos_provisoria": [],
    }
    linhas = con.execute(
        """
        SELECT id, end_id_vortech, concessionaria_energia, numero_medidor
        FROM sites
        """
    ).fetchall()
    for row in linhas:
        conc_antes = _txt_energia(row["concessionaria_energia"])
        med_antes = _txt_energia(row["numero_medidor"])
        conc, med = aplicar_separacao_energia(conc_antes, med_antes)
        if conc_antes == conc and med_antes == med:
            if conc and _eh_concessionaria(conc):
                stats["concessionaria"] += 1
                if len(stats["exemplos_concessionaria"]) < 8:
                    stats["exemplos_concessionaria"].append(
                        (row["end_id_vortech"], conc)
                    )
            continue
        extraido = _codigo_medidor_de(conc_antes) if conc_antes else None
        if extraido:
            stats["para_medidor"] += 1
            if med_antes and med == med_antes and extraido.casefold() != med_antes.casefold():
                stats["medidor_preservado"] += 1
            if len(stats["exemplos_medidor"]) < 12:
                stats["exemplos_medidor"].append(
                    (row["end_id_vortech"], extraido, conc_antes)
                )
        if conc_antes and _eh_energia_provisoria(conc_antes):
            stats["provisoria_limpa"] += 1
            if len(stats["exemplos_provisoria"]) < 8:
                stats["exemplos_provisoria"].append(row["end_id_vortech"])
        if conc and _eh_concessionaria(conc):
            stats["concessionaria"] += 1
            if len(stats["exemplos_concessionaria"]) < 8:
                stats["exemplos_concessionaria"].append(
                    (row["end_id_vortech"], conc)
                )
        con.execute(
            """
            UPDATE sites
            SET concessionaria_energia=?, numero_medidor=?,
                atualizado_em=datetime('now','localtime')
            WHERE id=?
            """,
            (conc, med, row["id"]),
        )
        stats["alterado"] += 1
    return stats


def _migrar_medidor_vs_concessionaria_v1(con: sqlite3.Connection) -> None:
    """Separa 'Medidor - XXX' de concessionária na base já migrada de energia."""
    aplicar_separacao_energia_sites(con)
    con.execute(
        "INSERT OR REPLACE INTO meta (chave, valor) VALUES ('medidor_vs_concessionaria_v1', '1')"
    )


def migrar_medidor_concessionaria_arquivo(path: Path) -> dict[str, Any]:
    """Aplica a correção numa base específica (OneDrive ou pasta de rede)."""
    con = sqlite3.connect(str(path), timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout = 30000")
    try:
        stats = aplicar_separacao_energia_sites(con)
        con.execute(
            "INSERT OR REPLACE INTO meta (chave, valor) VALUES ('medidor_vs_concessionaria_v1', '1')"
        )
        con.commit()
        try:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        return stats
    finally:
        con.close()


def _migrar_etapas_sar_v1(con: sqlite3.Connection) -> None:
    """acionamento_forn → acionamento_sar; remove envio_sar (SAR1/SAR2 vêm no reimport)."""
    row = con.execute(
        "SELECT valor FROM meta WHERE chave='etapas_sar_v1'"
    ).fetchone()
    if row:
        return
    for r in con.execute(
        "SELECT id, site_id, planejado, real FROM etapas WHERE chave='acionamento_forn'"
    ).fetchall():
        existente = con.execute(
            "SELECT id, planejado, real FROM etapas WHERE site_id=? AND chave='acionamento_sar'",
            (r["site_id"],),
        ).fetchone()
        if existente:
            plan = existente["planejado"] or r["planejado"]
            real = existente["real"] or r["real"]
            con.execute(
                "UPDATE etapas SET planejado=?, real=? WHERE id=?",
                (plan, real, existente["id"]),
            )
            con.execute("DELETE FROM etapas WHERE id=?", (r["id"],))
        else:
            con.execute(
                "UPDATE etapas SET chave='acionamento_sar' WHERE id=?",
                (r["id"],),
            )
    con.execute("DELETE FROM etapas WHERE chave='envio_sar'")
    con.execute(
        "INSERT OR REPLACE INTO meta (chave, valor) VALUES ('etapas_sar_v1', '1')"
    )


def _limpar_etapas_obsoletas(con: sqlite3.Connection) -> None:
    """Remove chaves órfãs/legadas que não fazem parte do fluxo atual."""
    oficiais = {chave for chave, _nome in ETAPAS_KEYS}
    chaves = {
        r[0]
        for r in con.execute("SELECT DISTINCT chave FROM etapas").fetchall()
        if r[0]
    }
    orfas = (chaves - oficiais) | (chaves & ETAPAS_OBSOLETAS)
    if orfas:
        con.execute(
            f"DELETE FROM etapas WHERE chave IN ({','.join('?' * len(orfas))})",
            tuple(sorted(orfas)),
        )


def _migrar_doc_ok_legado(con: sqlite3.Connection) -> None:
    """Uma vez (legado): marcou ok_manual=1 onde havia anexo.

    Política atual: anexar marca OK. Apagar o último arquivo do tipo
    volta a PENDENTE. `_limpar_ok_sem_anexo` zera OK sem arquivo.
    """
    row = con.execute(
        "SELECT valor FROM meta WHERE chave='doc_ok_migrado_v1'"
    ).fetchone()
    if row:
        return
    # Não promove mais anexo → OK. Só registra que a migração legada passou.
    con.execute(
        "INSERT OR REPLACE INTO meta (chave, valor) VALUES ('doc_ok_migrado_v1', '1')"
    )


def _limpar_ok_sem_anexo(con: sqlite3.Connection) -> int:
    """Zera ok_manual onde não há documento anexado daquele tipo."""
    cur = con.execute(
        """
        UPDATE doc_ok
        SET ok_manual=0,
            atualizado_em=datetime('now','localtime')
        WHERE ok_manual=1
          AND NOT EXISTS (
            SELECT 1 FROM documentos d
            WHERE d.site_id = doc_ok.site_id AND d.tipo = doc_ok.tipo
          )
        """
    )
    return int(cur.rowcount or 0)


def mapa_ok_manual(site_id: int) -> dict[str, bool]:
    with connect(leitura=True) as con:
        rows = con.execute(
            "SELECT tipo, ok_manual FROM doc_ok WHERE site_id=?", (site_id,)
        ).fetchall()
    return {r["tipo"]: bool(r["ok_manual"]) for r in rows}


def _qtd_docs_tipo(con: sqlite3.Connection, site_id: int, tipo: str) -> int:
    return int(
        con.execute(
            "SELECT COUNT(*) FROM documentos WHERE site_id=? AND tipo=?",
            (site_id, tipo),
        ).fetchone()[0]
        or 0
    )


def definir_ok_manual(site_id: int, tipo: str, ok: bool) -> dict[str, Any]:
    tipos = {t["codigo"] for t in TIPOS_DOCUMENTO}
    if tipo not in tipos:
        raise ValueError("Tipo de documento inválido.")
    with connect() as con:
        site = con.execute("SELECT id FROM sites WHERE id=?", (site_id,)).fetchone()
        if not site:
            raise ValueError("Site não encontrado.")
        if ok and _qtd_docs_tipo(con, site_id, tipo) < 1:
            raise ValueError(
                "Anexe ao menos um arquivo deste tipo antes de marcar OK."
            )
        con.execute(
            """
            INSERT INTO doc_ok (site_id, tipo, ok_manual, atualizado_em)
            VALUES (?, ?, ?, datetime('now','localtime'))
            ON CONFLICT(site_id, tipo) DO UPDATE SET
              ok_manual=excluded.ok_manual,
              atualizado_em=datetime('now','localtime')
            """,
            (site_id, tipo, 1 if ok else 0),
        )
    return {
        "site_id": site_id,
        "tipo": tipo,
        "ok_manual": bool(ok),
        "status": "OK" if ok else "PENDENTE",
        "checklist": checklist_site(site_id),
    }


def listar_sites(
    *,
    projeto: str | None = None,
    uf: str | None = None,
    status: str | None = None,
    q: str | None = None,
    incluir_cancelados: bool = True,
    clientes: set[str] | None = None,
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM sites WHERE 1=1"
    params: list[Any] = []
    if not incluir_cancelados:
        sql += " AND cancelado=0"
    if projeto:
        sql += " AND projeto = ?"
        params.append(projeto)
    if uf:
        sql += " AND uf = ?"
        params.append(uf.upper())
    if status:
        sql += " AND status_geral = ?"
        params.append(status)
    if q:
        sql += (
            " AND (end_id_vortech LIKE ? OR id_tim LIKE ? OR municipio LIKE ?"
            " OR end_id_tim LIKE ? OR oc LIKE ?)"
        )
        like = f"%{q}%"
        params.extend([like, like, like, like, like])
    sql += clausula_clientes(clientes)
    with connect(leitura=True) as con:
        rows = con.execute(sql, params).fetchall()
    return ordenar_sites_por_index([dict(r) for r in rows])


def _montar_etapas(por_chave: dict) -> list[dict[str, Any]]:
    """Lista oficial (ETAPAS_KEYS), inclusive vazias; ignora chaves obsoletas."""
    out: list[dict[str, Any]] = []
    for chave, nome in ETAPAS_KEYS:
        row = por_chave.get(chave) or {}
        real = row.get("real") or ""
        if chave in ETAPAS_SO_REAL:
            planejado = ""
            if not real:
                real = row.get("planejado") or ""
        else:
            planejado = row.get("planejado") or ""
        so_real = chave in ETAPAS_SO_REAL
        rotulos = {} if so_real else {
            "planejado": rotulo_campo_etapa(chave, "planejado", nome=nome),
            "real": rotulo_campo_etapa(chave, "real", nome=nome),
        }
        out.append(
            {
                "chave": chave,
                "nome": nome_exibicao_etapa(chave, nome),
                "planejado": planejado,
                "real": real,
                "so_real": so_real,
                "envio_assinatura": chave in ETAPAS_ENVIO_ASSINATURA,
                "rotulos": rotulos,
            }
        )
    return out


def _etapas_ordenadas(site_id: int, con: sqlite3.Connection) -> list[dict[str, Any]]:
    por_chave = {
        r["chave"]: dict(r)
        for r in con.execute(
            "SELECT * FROM etapas WHERE site_id=?", (site_id,)
        ).fetchall()
    }
    return _montar_etapas(por_chave)


def etapas_por_sites(con: sqlite3.Connection, ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """Uma consulta para as etapas de vários sites (a grade não abre o arquivo site a site)."""
    vistos: list[int] = []
    ja: set[int] = set()
    for bruto in ids:
        n = int(bruto)
        if n not in ja:
            ja.add(n)
            vistos.append(n)
    resultado = {n: _montar_etapas({}) for n in vistos}
    passo = 400
    for inicio in range(0, len(vistos), passo):
        bloco = vistos[inicio : inicio + passo]
        marcas = ",".join("?" * len(bloco))
        rows = con.execute(
            f"SELECT * FROM etapas WHERE site_id IN ({marcas})",
            bloco,
        ).fetchall()
        agrupado: dict[int, dict] = {}
        for r in rows:
            agrupado.setdefault(int(r["site_id"]), {})[r["chave"]] = dict(r)
        for sid, por_chave in agrupado.items():
            resultado[sid] = _montar_etapas(por_chave)
    return resultado


def get_site(site_id: int) -> dict[str, Any] | None:
    with connect(leitura=True) as con:
        site = _row(con.execute("SELECT * FROM sites WHERE id=?", (site_id,)).fetchone())
        if not site:
            return None
        etapas = _etapas_ordenadas(site_id, con)
        docs = [
            dict(r)
            for r in con.execute(
                "SELECT * FROM documentos WHERE site_id=? ORDER BY tipo, id",
                (site_id,),
            ).fetchall()
        ]
    site["etapas"] = etapas
    site["documentos"] = docs
    site["checklist"] = checklist_site(site_id, docs)
    return site


def listar_projetos_base() -> list[str]:
    """Nomes já gravados na base, na grafia em que estão. Sem inventar projeto."""
    with connect(leitura=True) as con:
        rows = con.execute(
            """
            SELECT DISTINCT TRIM(projeto) AS projeto
            FROM sites
            WHERE TRIM(COALESCE(projeto, '')) <> ''
            """
        ).fetchall()
    vistos: set[str] = set()
    nomes: list[str] = []
    for row in rows:
        nome = str(row["projeto"] or "").strip()
        chave = nome.casefold()
        if not nome or chave in vistos:
            continue
        vistos.add(chave)
        nomes.append(nome)

    def _ordem(nome: str) -> tuple[int, str]:
        u = nome.upper()
        if u == "ULTRA LOW COST":
            return (0, u)
        if u == "B2C REMANEJAMENTO":
            return (1, u)
        return (2, u)

    nomes.sort(key=_ordem)
    if nomes:
        return nomes
    return list(PROJETOS_OFICIAIS)


def _projeto_escolhido(projeto: str) -> str:
    texto = (projeto or "").strip()
    if not texto:
        raise ValueError("Escolha o projeto.")
    mapa = {nome.casefold(): nome for nome in listar_projetos_base()}
    escolhido = mapa.get(texto.casefold())
    if not escolhido:
        raise ValueError("Escolha o projeto.")
    return escolhido


def criar_site_em_branco(projeto: str = "") -> dict[str, Any]:
    """Uma linha nova. O INDEX é o maior daquele projeto + 1, na hora de gravar."""
    projeto = _projeto_escolhido(projeto)
    with connect() as con:
        codigo = ""
        site_id = 0
        for _tentativa in range(8):
            codigo = ""
            for n in range(1, 10000):
                candidato = f"NOVO {n}"
                existe = con.execute(
                    "SELECT 1 FROM sites WHERE end_id_vortech=? COLLATE NOCASE",
                    (candidato,),
                ).fetchone()
                if not existe:
                    codigo = candidato
                    break
            if not codigo:
                raise ValueError("Não consegui criar a linha.")
            try:
                try:
                    cur = con.execute(
                        """
                        INSERT INTO sites (
                          end_id_vortech, projeto, index_site, cancelado, site_book_ok,
                          sla_auto_elegivel, criado_em, atualizado_em
                        )
                        SELECT ?, ?, COALESCE(MAX(index_site), 0) + 1, 0, 0,
                               1, datetime('now','localtime'), datetime('now','localtime')
                        FROM sites
                        WHERE TRIM(COALESCE(projeto, '')) = ? COLLATE NOCASE
                        """,
                        (codigo, projeto, projeto),
                    )
                except sqlite3.OperationalError:
                    cur = con.execute(
                        """
                        INSERT INTO sites (
                          end_id_vortech, projeto, index_site, cancelado, site_book_ok,
                          criado_em, atualizado_em
                        )
                        SELECT ?, ?, COALESCE(MAX(index_site), 0) + 1, 0, 0,
                               datetime('now','localtime'), datetime('now','localtime')
                        FROM sites
                        WHERE TRIM(COALESCE(projeto, '')) = ? COLLATE NOCASE
                        """,
                        (codigo, projeto, projeto),
                    )
            except sqlite3.IntegrityError:
                continue
            site_id = int(cur.lastrowid or 0)
            if site_id:
                break
        if not site_id:
            raise ValueError("Não consegui criar a linha.")
    site = get_site(site_id)
    if site:
        return site
    return {"id": site_id, "end_id_vortech": codigo, "projeto": projeto}


def excluir_site(site_id: int) -> bool:
    """Apaga um site e os arquivos só dele. Não mexe nos outros."""
    site_id = int(site_id)
    caminhos: list[str] = []
    with connect() as con:
        existe = con.execute("SELECT 1 FROM sites WHERE id=?", (site_id,)).fetchone()
        if not existe:
            return False
        for row in con.execute(
            "SELECT caminho FROM documentos WHERE site_id=?", (site_id,)
        ):
            if row["caminho"]:
                caminhos.append(str(row["caminho"]))
        for row in con.execute(
            """
            SELECT c.caminho
            FROM financeiro_comprovantes c
            JOIN financeiro_faturamentos f ON f.id = c.faturamento_id
            WHERE f.site_id=?
            """,
            (site_id,),
        ):
            if row["caminho"]:
                caminhos.append(str(row["caminho"]))
        con.execute(
            """
            DELETE FROM financeiro_comprovantes
            WHERE faturamento_id IN (
              SELECT id FROM financeiro_faturamentos WHERE site_id=?
            )
            """,
            (site_id,),
        )
        apagados = con.execute("DELETE FROM sites WHERE id=?", (site_id,))
        if int(getattr(apagados, "rowcount", 0) or 0) < 1:
            return False
    for rel in caminhos:
        _apagar_arquivo_rel(rel)
    pasta = (DOCS_DIR / str(site_id)).resolve()
    base = DOCS_DIR.resolve()
    if pasta.is_dir() and pasta.parent == base:
        import shutil

        shutil.rmtree(pasta, ignore_errors=True)
    return True


def checklist_site(
    site_id: int,
    docs: list[dict[str, Any]] | None = None,
    oks: dict[str, bool] | None = None,
) -> list[dict[str, Any]]:
    if docs is None:
        with connect(leitura=True) as con:
            docs = [
                dict(r)
                for r in con.execute(
                    "SELECT * FROM documentos WHERE site_id=?", (site_id,)
                ).fetchall()
            ]
    if oks is None:
        oks = mapa_ok_manual(site_id)
    por_tipo: dict[str, list[dict[str, Any]]] = {}
    for d in docs:
        por_tipo.setdefault(d["tipo"], []).append(d)
    out = []
    for t in TIPOS_DOCUMENTO:
        anexos = por_tipo.get(t["codigo"], [])
        ok_manual = bool(oks.get(t["codigo"], False))
        out.append(
            {
                **t,
                "ok_manual": ok_manual,
                "status": "OK" if ok_manual else "PENDENTE",
                "qtd": len(anexos),
                "anexos": anexos,
            }
        )
    return out


_MESES_ABREV = (
    "",
    "Jan",
    "Fev",
    "Mar",
    "Abr",
    "Mai",
    "Jun",
    "Jul",
    "Ago",
    "Set",
    "Out",
    "Nov",
    "Dez",
)


def evolucao_rfi_real(
    con: sqlite3.Connection, extra: str = ""
) -> list[dict[str, Any]]:
    """Contagem mensal e acumulado YTD a partir de etapas.rfi (campo Real)."""
    rows = con.execute(
        "SELECT e.real AS real FROM etapas e"
        " WHERE e.chave='rfi'"
        " AND TRIM(COALESCE(e.real, '')) != ''"
        " AND e.site_id IN ("
        f"SELECT id FROM sites WHERE cancelado=0{extra}"
        ")"
    ).fetchall()
    contagem: dict[tuple[int, int], int] = {}
    for r in rows:
        dt = parse_data(r["real"])
        if dt is None:
            continue
        chave = (dt.year, dt.month)
        contagem[chave] = contagem.get(chave, 0) + 1
    if not contagem:
        return []
    saida: list[dict[str, Any]] = []
    ano_ytd: int | None = None
    acum = 0
    for ano, mes in sorted(contagem):
        if ano_ytd != ano:
            ano_ytd = ano
            acum = 0
        n = int(contagem[(ano, mes)])
        acum += n
        saida.append(
            {
                "ano": ano,
                "mes": mes,
                "rotulo": f"{_MESES_ABREV[mes]}/{str(ano)[2:]}",
                "no_mes": n,
                "ytd": acum,
            }
        )
    return saida


def dashboard(clientes: set[str] | None = None) -> dict[str, Any]:
    extra = clausula_clientes(clientes)
    with connect(leitura=True) as con:
        total = con.execute(
            f"SELECT COUNT(*) FROM sites WHERE cancelado=0{extra}"
        ).fetchone()[0]
        por_projeto = [
            dict(r)
            for r in con.execute(
                f"SELECT projeto, COUNT(*) AS n FROM sites WHERE cancelado=0{extra}"
                " GROUP BY projeto ORDER BY projeto"
            ).fetchall()
        ]
        por_status_rows = [
            dict(r)
            for r in con.execute(
                "SELECT projeto,"
                " CASE"
                "   WHEN cancelado=1 AND TRIM(COALESCE(status_geral,''))='' THEN 'CANCELADO'"
                "   ELSE COALESCE(NULLIF(TRIM(status_geral),''), '(sem status)')"
                " END AS status,"
                " COUNT(*) AS n"
                f" FROM sites WHERE 1=1{extra}"
                " GROUP BY projeto,"
                " CASE"
                "   WHEN cancelado=1 AND TRIM(COALESCE(status_geral,''))='' THEN 'CANCELADO'"
                "   ELSE COALESCE(NULLIF(TRIM(status_geral),''), '(sem status)')"
                " END"
                " ORDER BY projeto, n DESC"
            ).fetchall()
        ]
        _mapa_proj_norm: dict[str, dict[str, dict[str, Any]]] = {}
        for r in por_status_rows:
            proj = (r["projeto"] or "").strip() or "(sem projeto)"
            st_raw = " ".join(str(r["status"] or "").split()) or "(sem status)"
            chave_st = st_raw.upper()
            rotulo_st = "CANCELADO" if chave_st == "CANCELADO" else st_raw
            bucket = _mapa_proj_norm.setdefault(proj, {})
            if chave_st not in bucket:
                bucket[chave_st] = {"status": rotulo_st, "n": 0}
            bucket[chave_st]["n"] += int(r["n"] or 0)
        _mapa_proj: dict[str, list[dict[str, Any]]] = {
            proj: sorted(
                itens.values(),
                key=lambda x: (-int(x["n"] or 0), str(x["status"]).upper()),
            )
            for proj, itens in _mapa_proj_norm.items()
        }
        # ULTRA LOW COST primeiro; demais em ordem alfabética
        def _ordem_projeto(nome: str) -> tuple[int, str]:
            u = nome.upper()
            if u == "ULTRA LOW COST":
                return (0, u)
            if u == "B2C REMANEJAMENTO":
                return (1, u)
            return (2, u)

        por_status_projeto = [
            {
                "projeto": proj,
                "total": sum(int(x["n"] or 0) for x in itens),
                "itens": itens,
            }
            for proj, itens in sorted(
                _mapa_proj.items(), key=lambda kv: _ordem_projeto(kv[0])
            )
        ]
        # Lista plana (filtro Sites): status únicos, maior total primeiro
        _tot_status_norm: dict[str, dict[str, Any]] = {}
        for itens in _mapa_proj.values():
            for item in itens:
                st = str(item["status"])
                chave_st = st.upper()
                if chave_st not in _tot_status_norm:
                    _tot_status_norm[chave_st] = {"status": st, "n": 0}
                _tot_status_norm[chave_st]["n"] += int(item["n"] or 0)
        por_status = sorted(
            _tot_status_norm.values(), key=lambda x: (-int(x["n"]), str(x["status"]).upper())
        )
        por_uf = [
            dict(r)
            for r in con.execute(
                "SELECT COALESCE(uf,'?') AS uf, COUNT(*) AS n FROM sites"
                f" WHERE cancelado=0{extra} GROUP BY uf ORDER BY n DESC"
            ).fetchall()
        ]
        # Pendências documentais (tipos obrigatórios da aba Documentação)
        obrigatorios = [t["codigo"] for t in tipos_obrigatorios_documentacao()]
        sites = con.execute(
            "SELECT id, end_id_vortech, projeto, municipio, uf, status_geral"
            f" FROM sites WHERE cancelado=0{extra}"
            " ORDER BY end_id_vortech COLLATE NOCASE"
        ).fetchall()
        ok_rows = con.execute(
            "SELECT site_id, tipo FROM doc_ok WHERE ok_manual=1"
        ).fetchall()
        sites_rfi = [s for s in sites if eh_status_rfi(s["status_geral"])]
        ids_rfi = [int(s["id"]) for s in sites_rfi]
        docs_rfi_rows = []
        oks_rfi_rows = []
        if ids_rfi:
            marcadores = ",".join("?" for _ in ids_rfi)
            docs_rfi_rows = con.execute(
                f"SELECT * FROM documentos WHERE site_id IN ({marcadores})",
                ids_rfi,
            ).fetchall()
            oks_rfi_rows = con.execute(
                f"SELECT site_id, tipo, ok_manual FROM doc_ok"
                f" WHERE site_id IN ({marcadores})",
                ids_rfi,
            ).fetchall()
        rfi_evolucao = evolucao_rfi_real(con, extra)
    tem_ok: dict[int, set[str]] = {}
    for r in ok_rows:
        tem_ok.setdefault(r["site_id"], set()).add(r["tipo"])
    faltando = []
    ok_full = 0
    for s in sites:
        possui = tem_ok.get(s["id"], set())
        miss = [c for c in obrigatorios if c not in possui]
        if not miss:
            ok_full += 1
        else:
            faltando.append(
                {
                    "id": s["id"],
                    "end_id_vortech": s["end_id_vortech"],
                    "projeto": s["projeto"],
                    "municipio": s["municipio"],
                    "uf": s["uf"],
                    "status_geral": s["status_geral"],
                    "pendentes": len(miss),
                    "ok": len(obrigatorios) - len(miss),
                    "total_obrig": len(obrigatorios),
                }
            )
    faltando.sort(key=lambda x: (x["end_id_vortech"] or "").casefold())
    docs_por_site: dict[int, list[dict[str, Any]]] = {}
    for r in docs_rfi_rows:
        docs_por_site.setdefault(int(r["site_id"]), []).append(dict(r))
    oks_por_site: dict[int, dict[str, bool]] = {}
    for r in oks_rfi_rows:
        oks_por_site.setdefault(int(r["site_id"]), {})[r["tipo"]] = bool(
            r["ok_manual"]
        )
    docs_rfi_sites = []
    for s in sites_rfi:
        site_id = int(s["id"])
        check = checklist_site(
            site_id,
            docs_por_site.get(site_id, []),
            oks_por_site.get(site_id, {}),
        )
        codigos_obrig = set(obrigatorios)
        obrig_check = [c for c in check if c["codigo"] in codigos_obrig]
        ok_n = sum(1 for c in obrig_check if c["status"] == "OK")
        total_obrig = len(obrig_check)
        docs_rfi_sites.append(
            {
                "id": site_id,
                "end_id_vortech": s["end_id_vortech"],
                "projeto": s["projeto"],
                "ok": ok_n,
                "total": total_obrig,
                "pct": round(100 * ok_n / total_obrig) if total_obrig else 0,
            }
        )
    docs_rfi_mapa: dict[str, list[dict[str, Any]]] = {}
    for site in docs_rfi_sites:
        projeto = (site["projeto"] or "").strip() or "(sem projeto)"
        docs_rfi_mapa.setdefault(projeto, []).append(site)
    docs_rfi_projetos = []
    for projeto, itens in sorted(
        docs_rfi_mapa.items(), key=lambda kv: _ordem_projeto(kv[0])
    ):
        ok_n = sum(int(item["ok"]) for item in itens)
        total_obrig = sum(int(item["total"]) for item in itens)
        docs_rfi_projetos.append(
            {
                "projeto": projeto,
                "sites": len(itens),
                "ok": ok_n,
                "total": total_obrig,
                "pct": round(100 * ok_n / total_obrig) if total_obrig else 0,
                "itens": itens,
            }
        )
    n_rfi = len(docs_rfi_sites)
    n_tipos = len(obrigatorios)
    ok_rfi = sum(int(site["ok"]) for site in docs_rfi_sites)
    docs_total_rfi = n_rfi * n_tipos
    # Agregado = soma dos OK dos sites RFI / (N_RFI × 16 tipos). 0% é válido; sem RFI → None ("—").
    pct_doc_sites_rfi = (
        pct_ok_inteiro(ok_rfi, docs_total_rfi) if n_rfi and n_tipos else None
    )
    return {
        "total": total,
        "por_projeto": por_projeto,
        "por_status": por_status,
        "por_status_projeto": por_status_projeto,
        "por_uf": por_uf,
        "docs_completos": ok_full,
        "docs_incompletos": len(faltando),
        "faltando": faltando,
        "tipos_documento": TIPOS_DOCUMENTO,
        "obrigatorios": n_tipos,
        "n_sites_rfi": n_rfi,
        "docs_ok_rfi": ok_rfi,
        "docs_total_rfi": docs_total_rfi,
        "pct_doc_sites_rfi": pct_doc_sites_rfi,
        "docs_rfi": {
            "sites": n_rfi,
            "ok": ok_rfi,
            "total": docs_total_rfi,
            "pct": pct_doc_sites_rfi,
            "projetos": docs_rfi_projetos,
        },
        "rfi_evolucao": rfi_evolucao,
    }


# Campos de cadastro editáveis na ficha (sem end_id_vortech — chave).
CAMPOS_CADASTRO = (
    "id_tim",
    "end_id_tim",
    "oc",
    "projeto",
    "regional",
    "uf",
    "municipio",
    "lat",
    "long",
    "altura_ev",
    "rf_azimute",
    "tx",
    "status_geral",
    "status_detalhado",
    "atendimento",
    "focal",
    "lote",
    "cand_sarf",
    "candidato_aprovado",
    "valor_aluguel",
    "status_licenciamento",
    "prioridade",
    "concessionaria_energia",
    "numero_medidor",
    "fornecedor_aquisicao",
    "fornecedor_licenciamento",
    "fornecedor_construcao",
    "mobilizacao_previsto",
    "mobilizacao_real",
    "estrutura_vertical_previsto",
    "estrutura_vertical_real",
)

# Importados da planilha SEM comprovação — limpos para o usuário preencher certo.
CAMPOS_CADASTRO_LIMPAR = (
    "id_tim",
    "end_id_tim",
    "oc",
    "regional",
    "altura_ev",
    "atendimento",
    "focal",
    "lote",
    "cand_sarf",
    "candidato_aprovado",
    "valor_aluguel",
    "status_licenciamento",
    "prioridade",
)


def limpar_cadastro_importado() -> int:
    """Zera campos cadastrais importados errados; mantém chave, docs, etapas, obs."""
    sets = ", ".join(f"{c}=NULL" for c in CAMPOS_CADASTRO_LIMPAR)
    with connect() as con:
        cur = con.execute(
            f"UPDATE sites SET {sets}, atualizado_em=datetime('now','localtime')"
        )
        return int(cur.rowcount or 0)


def _normalizar_campo_cadastro(chave: str, valor: Any) -> Any:
    if valor is None:
        return None if chave != "projeto" else ""
    if isinstance(valor, str):
        txt = valor.strip()
        if not txt:
            return "" if chave == "projeto" else None
        if chave in {"altura_ev", "lat", "long"}:
            try:
                return float(txt.replace(",", "."))
            except ValueError:
                return None
        if chave == "numero_medidor":
            return exibir_numero_medidor(txt) or None
        if chave == "concessionaria_energia":
            return exibir_concessionaria(txt) or None
        return txt
    if chave in {"altura_ev", "lat", "long"}:
        try:
            return float(valor)
        except (TypeError, ValueError):
            return None
    return valor


def atualizar_site(site_id: int, campos: dict[str, Any]) -> dict[str, Any] | None:
    permitidos = {
        "observacao",
        "acionamento",
        "status_geral",
        "status_detalhado",
        "site_book_ok",
        *CAMPOS_CADASTRO,
    }
    dados = dict(campos)
    if "concessionaria_energia" in dados or "numero_medidor" in dados:
        atual = get_site(site_id) or {}
        conc = (
            dados["concessionaria_energia"]
            if "concessionaria_energia" in dados
            else atual.get("concessionaria_energia")
        )
        med = (
            dados["numero_medidor"]
            if "numero_medidor" in dados
            else atual.get("numero_medidor")
        )
        conc, med = aplicar_separacao_energia(conc, med)
        dados["concessionaria_energia"] = conc
        dados["numero_medidor"] = med
    sets = []
    params: list[Any] = []
    for k, v in dados.items():
        if k not in permitidos:
            continue
        if k in CAMPOS_CADASTRO:
            v = _normalizar_campo_cadastro(k, v)
        if k == "acionamento" and v:
            try:
                v = br_para_iso(v)
            except ValueError:
                v = str(v).strip()
        sets.append(f"{k}=?")
        params.append(v)
    if not sets:
        return get_site(site_id)
    sets.append("atualizado_em=datetime('now','localtime')")
    params.append(site_id)
    with connect() as con:
        con.execute(f"UPDATE sites SET {', '.join(sets)} WHERE id=?", params)
    return get_site(site_id)


MSG_DATA_OU_NA = "Use a data no formato dd/mm/aaaa ou N/A"
_RE_DATA_NA = re.compile(r"^n\s*/\s*a$", re.IGNORECASE)


def normalizar_data_ou_na(valor: Any) -> str:
    """Entrada nova em coluna de data: vazio, N/A ou dd/mm/aaaa → ISO / 'N/A'."""
    if valor is None:
        return ""
    texto = str(valor).strip()
    if not texto:
        return ""
    if _RE_DATA_NA.fullmatch(texto):
        return "N/A"
    try:
        return data_digitada_para_iso(texto)
    except ValueError:
        raise ValueError(MSG_DATA_OU_NA) from None


def _parse_index_celula(texto: str) -> int | None:
    if not texto:
        return None
    t = texto.strip().replace(" ", "")
    if re.fullmatch(r"-?\d+", t):
        return int(t)
    if re.fullmatch(r"-?\d+[.,]0+", t):
        return int(float(t.replace(",", ".")))
    raise ValueError("INDEX precisa ser um número.")


def _exibir_aluguel_celula(texto: str) -> str:
    if not texto:
        return ""
    from relatorio_tabela_geral import formatar_moeda_br

    return formatar_moeda_br(texto)


def salvar_celula(
    site_id: int,
    *,
    tipo: Any,
    chave: Any,
    campo: Any = "",
    valor: Any = "",
) -> dict[str, Any]:
    """Grava só uma coluna (cadastro ou previsto/real). Não mexe nas outras."""
    with connect() as con:
        existe = con.execute("SELECT 1 FROM sites WHERE id=?", (site_id,)).fetchone()
    if not existe:
        raise ValueError("Site não encontrado.")
    tipo_n = str(tipo or "").strip().casefold()
    chave_n = str(chave or "").strip()
    if tipo_n == "etapa":
        return _salvar_celula_etapa(site_id, chave_n, str(campo or "").strip(), valor)
    if tipo_n == "cadastro":
        return _salvar_celula_cadastro(site_id, chave_n, valor)
    raise ValueError("Coluna inválida.")


def listar_sla_rollout() -> list[dict[str, Any]]:
    """Retorna o molde de SLA (dias após Acionamento do Cliente) por coluna prevista."""
    salvos: dict[str, int | None] = {}
    try:
        with connect(leitura=True) as con:
            rows = con.execute(
                "SELECT chave, dias FROM sla_rollout_config"
            ).fetchall()
            for r in rows:
                chave = str(r["chave"] or "").strip()
                if not chave:
                    continue
                val = r["dias"]
                salvos[chave] = int(val) if val is not None else None
    except sqlite3.OperationalError:
        salvos = {}
    saida: list[dict[str, Any]] = []
    for item in SLA_COLUNAS_PREVISTAS:
        chave = item["chave"]
        saida.append(
            {
                "chave": chave,
                "tipo": item["tipo"],
                "campo": item["campo"],
                "rotulo": item["rotulo"],
                "dias": salvos.get(chave),
            }
        )
    return saida


def salvar_sla_rollout(itens: dict[str, Any] | list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Grava o molde de SLA (em dias) na tabela sla_rollout_config."""
    validos = {item["chave"] for item in SLA_COLUNAS_PREVISTAS}
    pares: dict[str, int | None] = {}
    if isinstance(itens, dict):
        fonte = list(itens.items())
    elif isinstance(itens, list):
        fonte = [
            (str(x.get("chave") or "").strip(), x.get("dias"))
            for x in itens
            if isinstance(x, dict)
        ]
    else:
        raise ValueError("Formato de SLA inválido.")
    for chave_raw, bruto in fonte:
        chave = str(chave_raw or "").strip()
        if chave not in validos:
            continue
        if bruto is None or str(bruto).strip() == "":
            pares[chave] = None
            continue
        txt = str(bruto).strip()
        if not re.fullmatch(r"\d+", txt):
            raise ValueError("Informe apenas números inteiros positivos de dias (ou deixe vazio).")
        dias = int(txt)
        if dias < 0 or dias > 3650:
            raise ValueError("O prazo em dias deve ficar entre 0 e 3650.")
        pares[chave] = dias
    try:
        with connect() as con:
            for item in SLA_COLUNAS_PREVISTAS:
                chave = item["chave"]
                if chave not in pares:
                    continue
                dias = pares[chave]
                con.execute(
                    """
                    INSERT INTO sla_rollout_config (chave, dias, atualizado_em)
                    VALUES (?, ?, datetime('now','localtime'))
                    ON CONFLICT(chave) DO UPDATE SET
                      dias=excluded.dias,
                      atualizado_em=excluded.atualizado_em
                    """,
                    (chave, dias),
                )
    except sqlite3.OperationalError as exc:
        raise ValueError(
            "A tabela sla_rollout_config ainda não foi criada no banco. "
            "Execute a migration 20261124120500_sla_rollout_config.sql no Supabase."
        ) from exc
    return listar_sla_rollout()


def _aplicar_sla_novo_site(
    con: sqlite3.Connection, site_id: int, data_acionamento_iso: str
) -> list[dict[str, Any]]:
    """Preenche datas previstas vazias APENAS em novos sites (sla_auto_elegivel=1)."""
    dt_base = parse_data(data_acionamento_iso)
    if dt_base is None:
        return []
    try:
        row_site = con.execute(
            "SELECT COALESCE(sla_auto_elegivel, 0) AS elegivel,"
            " mobilizacao_previsto, estrutura_vertical_previsto"
            " FROM sites WHERE id=?",
            (site_id,),
        ).fetchone()
    except sqlite3.OperationalError:
        return []
    if not row_site or int(row_site["elegivel"] or 0) != 1:
        return []
    try:
        sla_rows = con.execute(
            "SELECT chave, dias FROM sla_rollout_config WHERE dias IS NOT NULL AND dias >= 0"
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    mapa_sla = {
        str(r["chave"] or "").strip(): int(r["dias"])
        for r in sla_rows
        if r["dias"] is not None
    }
    if not mapa_sla:
        return []
    etapas_atuais = {
        str(r["chave"] or "").strip(): str(r["planejado"] or "").strip()
        for r in con.execute(
            "SELECT chave, planejado FROM etapas WHERE site_id=?",
            (site_id,),
        ).fetchall()
    }
    aplicados: list[dict[str, Any]] = []
    for item in SLA_COLUNAS_PREVISTAS:
        chave = item["chave"]
        if chave not in mapa_sla:
            continue
        dias = mapa_sla[chave]
        iso_prev = (dt_base + timedelta(days=dias)).strftime("%Y-%m-%d")
        if item["tipo"] == "etapa":
            if etapas_atuais.get(chave):
                continue
            atual = con.execute(
                "SELECT planejado, real FROM etapas WHERE site_id=? AND chave=?",
                (site_id, chave),
            ).fetchone()
            if atual:
                if str(atual["planejado"] or "").strip():
                    continue
                con.execute(
                    "UPDATE etapas SET planejado=? WHERE site_id=? AND chave=?",
                    (iso_prev, site_id, chave),
                )
            else:
                con.execute(
                    "INSERT INTO etapas (site_id, chave, planejado, real) VALUES (?, ?, ?, '')",
                    (site_id, chave, iso_prev),
                )
            aplicados.append(
                {
                    "tipo": "etapa",
                    "chave": chave,
                    "campo": "planejado",
                    "valor": iso_para_br(iso_prev),
                    "valor_gravado": iso_prev,
                }
            )
        elif item["tipo"] == "cadastro" and chave in {
            "mobilizacao_previsto",
            "estrutura_vertical_previsto",
        }:
            if str(row_site[chave] or "").strip():
                continue
            con.execute(
                f"UPDATE sites SET {chave}=? WHERE id=?",
                (iso_prev, site_id),
            )
            aplicados.append(
                {
                    "tipo": "cadastro",
                    "chave": chave,
                    "campo": "",
                    "valor": iso_para_br(iso_prev),
                    "valor_gravado": iso_prev,
                }
            )
    con.execute("UPDATE sites SET sla_auto_elegivel=0 WHERE id=?", (site_id,))
    return aplicados


def _salvar_celula_etapa(site_id: int, chave: str, campo: str, valor: Any) -> dict[str, Any]:
    oficiais = {item[0] for item in ETAPAS_KEYS}
    if chave not in oficiais:
        raise ValueError("Etapa inválida.")
    if campo not in {"planejado", "real"}:
        raise ValueError("Campo inválido.")
    if chave in ETAPAS_SO_REAL and campo == "planejado":
        raise ValueError("Esta etapa só tem a data Real.")
    try:
        gravado = normalizar_data_ou_na(valor)
    except ValueError:
        raise ValueError(MSG_DATA_OU_NA) from None
    sla_aplicados: list[dict[str, Any]] = []
    with connect() as con:
        atual = con.execute(
            "SELECT planejado, real FROM etapas WHERE site_id=? AND chave=?",
            (site_id, chave),
        ).fetchone()
        if atual:
            con.execute(
                f"UPDATE etapas SET {campo}=? WHERE site_id=? AND chave=?",
                (gravado, site_id, chave),
            )
        else:
            planejado = gravado if campo == "planejado" else ""
            real = gravado if campo == "real" else ""
            con.execute(
                """
                INSERT INTO etapas (site_id, chave, planejado, real)
                VALUES (?, ?, ?, ?)
                """,
                (site_id, chave, planejado, real),
            )
        if chave == "acionamento_cliente" and campo == "real" and gravado and gravado != "N/A":
            sla_aplicados = _aplicar_sla_novo_site(con, site_id, gravado)
        con.execute(
            "UPDATE sites SET atualizado_em=datetime('now','localtime') WHERE id=?",
            (site_id,),
        )
    resp: dict[str, Any] = {
        "tipo": "etapa",
        "chave": chave,
        "campo": campo,
        "valor": iso_para_br(gravado),
        "valor_gravado": gravado,
    }
    if sla_aplicados:
        resp["sla_aplicados"] = sla_aplicados
    return resp


def _salvar_celula_cadastro(site_id: int, chave: str, valor: Any) -> dict[str, Any]:
    permitidos = set(CAMPOS_CADASTRO) | {"observacao", "index_site", "end_id_vortech"}
    if chave not in permitidos:
        raise ValueError("Esta coluna não pode ser editada.")
    texto = "" if valor is None else str(valor).strip()
    if chave == "end_id_vortech":
        if not texto:
            raise ValueError("END_ID Vortech não pode ficar vazio.")
        with connect() as con:
            outro = con.execute(
                """
                SELECT id FROM sites
                WHERE end_id_vortech = ? COLLATE NOCASE AND id <> ?
                """,
                (texto, site_id),
            ).fetchone()
            if outro:
                raise ValueError("Já existe um site com este END_ID Vortech.")
            try:
                con.execute(
                    """
                    UPDATE sites
                    SET end_id_vortech=?, atualizado_em=datetime('now','localtime')
                    WHERE id=?
                    """,
                    (texto, site_id),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(
                    "Já existe um site com este END_ID Vortech."
                ) from exc
        return {
            "tipo": "cadastro",
            "chave": chave,
            "campo": "",
            "valor": texto,
            "valor_gravado": texto,
        }
    if chave == "index_site":
        return _salvar_index_site(site_id, texto)
    if chave == "projeto":
        if not texto:
            raise ValueError("Projeto não pode ficar vazio.")
        gravado = texto
        exibir = texto
    elif chave in {"altura_ev", "lat", "long"}:
        if not texto:
            gravado = None
            exibir = ""
        else:
            try:
                gravado = float(texto.replace(",", "."))
            except ValueError:
                rotulo = {
                    "altura_ev": "Altura (EV)",
                    "lat": "LAT",
                    "long": "LONG",
                }[chave]
                raise ValueError(f"{rotulo} precisa ser um número.") from None
            exibir = (
                str(int(gravado))
                if float(gravado) == int(gravado)
                else str(gravado).replace(".", ",")
            )
    elif chave == "valor_aluguel":
        exibir = _exibir_aluguel_celula(texto)
        gravado = exibir or None
    elif chave == "numero_medidor":
        exibir = exibir_numero_medidor(texto)
        gravado = exibir or None
    elif chave == "concessionaria_energia":
        exibir = exibir_concessionaria(texto)
        gravado = exibir or None
    elif chave == "observacao":
        gravado = texto
        exibir = texto
    elif chave in {
        "mobilizacao_previsto",
        "mobilizacao_real",
        "estrutura_vertical_previsto",
        "estrutura_vertical_real",
    }:
        try:
            gravado = normalizar_data_ou_na(texto)
        except ValueError:
            raise ValueError(MSG_DATA_OU_NA) from None
        exibir = iso_para_br(gravado) if gravado else ""
    else:
        gravado = _normalizar_campo_cadastro(chave, texto)
        exibir = "" if gravado is None else str(gravado)
    with connect() as con:
        if chave == "projeto":
            cur = con.execute(
                """
                UPDATE sites
                SET projeto=?, atualizado_em=datetime('now','localtime')
                WHERE id=?
                  AND (
                    index_site IS NULL
                    OR NOT EXISTS (
                      SELECT 1 FROM sites AS outro
                      WHERE outro.id <> sites.id
                        AND TRIM(COALESCE(outro.projeto, '')) = ? COLLATE NOCASE
                        AND outro.index_site = sites.index_site
                    )
                  )
                """,
                (gravado, site_id, str(gravado).strip()),
            )
            if cur.rowcount == 0:
                row = con.execute(
                    "SELECT projeto FROM sites WHERE id=?",
                    (site_id,),
                ).fetchone()
                if not row:
                    raise ValueError("Site não encontrado.")
                if str(row["projeto"] or "").strip().casefold() != str(gravado).strip().casefold():
                    raise ValueError("Este índice já está em uso neste projeto.")
        elif chave == "status_geral":
            eh_cancelado = (
                1 if str(gravado or "").strip().upper().startswith("CANCELAD") else 0
            )
            con.execute(
                "UPDATE sites SET status_geral=?, cancelado=?, atualizado_em=datetime('now','localtime') WHERE id=?",
                (gravado, eh_cancelado, site_id),
            )
        else:
            con.execute(
                f"UPDATE sites SET {chave}=?, atualizado_em=datetime('now','localtime') WHERE id=?",
                (gravado, site_id),
            )
    return {
        "tipo": "cadastro",
        "chave": chave,
        "campo": "",
        "valor": exibir,
        "valor_gravado": "" if gravado is None else gravado,
    }


def _salvar_index_site(site_id: int, texto: str) -> dict[str, Any]:
    """Grava o índice se nenhum outro site do mesmo projeto já usa esse número."""
    try:
        gravado = _parse_index_celula(texto)
    except ValueError:
        raise ValueError("O índice precisa ser um número.") from None
    exibir = "" if gravado is None else str(gravado)
    with connect() as con:
        if gravado is None:
            con.execute(
                """
                UPDATE sites
                SET index_site=NULL, atualizado_em=datetime('now','localtime')
                WHERE id=?
                """,
                (site_id,),
            )
        else:
            cur = con.execute(
                """
                UPDATE sites
                SET index_site=?, atualizado_em=datetime('now','localtime')
                WHERE id=?
                  AND NOT EXISTS (
                    SELECT 1 FROM sites AS outro
                    WHERE outro.id <> sites.id
                      AND TRIM(COALESCE(outro.projeto, ''))
                          = TRIM(COALESCE(sites.projeto, '')) COLLATE NOCASE
                      AND outro.index_site = ?
                  )
                """,
                (gravado, site_id, gravado),
            )
            if cur.rowcount == 0:
                row = con.execute(
                    "SELECT index_site FROM sites WHERE id=?",
                    (site_id,),
                ).fetchone()
                if not row:
                    raise ValueError("Site não encontrado.")
                atual = row["index_site"]
                mesmo = atual is not None and int(atual) == int(gravado)
                if not mesmo:
                    raise ValueError("Este índice já está em uso neste projeto.")
    return {
        "tipo": "cadastro",
        "chave": "index_site",
        "campo": "",
        "valor": exibir,
        "valor_gravado": "" if gravado is None else gravado,
    }


def upsert_etapa(
    site_id: int, chave: str, *, planejado: str | None = None, real: str | None = None
) -> None:
    if planejado:
        planejado = br_para_iso(planejado)
    if real:
        real = br_para_iso(real)
    with connect() as con:
        con.execute(
            """
            INSERT INTO etapas (site_id, chave, planejado, real)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(site_id, chave) DO UPDATE SET
              planejado=COALESCE(excluded.planejado, etapas.planejado),
              real=COALESCE(excluded.real, etapas.real)
            """,
            (site_id, chave, planejado, real),
        )


def atualizar_etapas(atualizacoes: list[dict[str, Any]]) -> int:
    """Salva Previsto/Real de etapas oficiais em uma única transação."""
    if not isinstance(atualizacoes, list):
        raise ValueError("Envie a lista de alterações.")

    chaves_oficiais = {chave for chave, _nome in ETAPAS_KEYS}
    normalizadas: list[tuple[int, str, dict[str, str]]] = []
    for item in atualizacoes:
        if not isinstance(item, dict):
            raise ValueError("Alteração de etapa inválida.")
        try:
            site_id = int(item.get("site_id"))
        except (TypeError, ValueError):
            raise ValueError("Site inválido.") from None
        chave = str(item.get("chave") or "").strip()
        if chave not in chaves_oficiais:
            raise ValueError(f"Etapa inválida: {chave or '(vazia)'}.")

        campos: dict[str, str] = {}
        for campo in ("planejado", "real"):
            if campo in item:
                valor = item[campo]
                bruto = "" if valor is None else str(valor).strip()
                try:
                    campos[campo] = normalizar_data_ou_na(bruto)
                except ValueError:
                    raise ValueError(MSG_DATA_OU_NA) from None
        if not campos:
            continue
        if chave in ETAPAS_SO_REAL and "planejado" in campos:
            raise ValueError(f"A etapa {chave} possui somente data Real.")
        normalizadas.append((site_id, chave, campos))

    if not normalizadas:
        return 0

    with connect() as con:
        site_ids = sorted({site_id for site_id, _chave, _campos in normalizadas})
        placeholders = ",".join("?" for _ in site_ids)
        existentes = {
            int(r["id"])
            for r in con.execute(
                f"SELECT id FROM sites WHERE id IN ({placeholders})", site_ids
            ).fetchall()
        }
        ausentes = [site_id for site_id in site_ids if site_id not in existentes]
        if ausentes:
            raise ValueError(f"Site não encontrado: {ausentes[0]}.")

        for site_id, chave, campos in normalizadas:
            atual = con.execute(
                "SELECT planejado, real FROM etapas WHERE site_id=? AND chave=?",
                (site_id, chave),
            ).fetchone()
            planejado = campos.get(
                "planejado", (atual["planejado"] if atual else "") or ""
            )
            real = campos.get("real", (atual["real"] if atual else "") or "")
            con.execute(
                """
                INSERT INTO etapas (site_id, chave, planejado, real)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(site_id, chave) DO UPDATE SET
                  planejado=excluded.planejado,
                  real=excluded.real
                """,
                (site_id, chave, planejado, real),
            )
        con.executemany(
            "UPDATE sites SET atualizado_em=datetime('now','localtime') WHERE id=?",
            [(site_id,) for site_id in site_ids],
        )
    return len(normalizadas)


def arquivo_no_disco(rel: str) -> Path | None:
    """Acha o anexo no disco local ou, na internet, na loja privada."""
    # Na Vercel o path pode chegar com %20; no Storage a chave usa espaço.
    texto = unquote(str(rel or "")).replace("\\", "/").lstrip("/")
    if not texto or ".." in Path(texto).parts:
        return None
    local = (ROOT / texto).resolve()
    if str(local).startswith(str(ROOT.resolve())) and local.is_file():
        return local
    if armazenamento.ativo():
        return armazenamento.materializar(texto)
    return None


def nome_arquivo_seguro(nome: str) -> str:
    """Nome só com ASCII — o Storage do Supabase rejeita acento na chave."""
    base = Path(str(nome or "")).name
    ascii_txt = (
        unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode("ascii")
    )
    safe = "".join(c if c.isalnum() or c in "._- ()" else "_" for c in ascii_txt)
    safe = re.sub(r" +", " ", safe).strip(" ._") or "arquivo"
    if "." not in Path(safe).name and Path(base).suffix:
        safe = f"{safe}{Path(base).suffix}"
    return safe


def caminho_storage_seguro(caminho: str) -> str:
    """Mantém a pasta do caminho e sanitiza só o nome do arquivo."""
    texto = str(caminho or "").replace("\\", "/").lstrip("/")
    if not texto or ".." in Path(texto).parts:
        return ""
    partes = Path(texto)
    return (partes.parent / nome_arquivo_seguro(partes.name)).as_posix()


def atualizar_caminho_documento_sem_status(
    doc_id: int, novo_caminho: str, tamanho: int | None = None
) -> bool:
    """Atualiza só caminho/tamanho do anexo. Não mexe em doc_ok nem status dos painéis."""
    caminho = str(novo_caminho or "").replace("\\", "/").lstrip("/")
    if not caminho or ".." in Path(caminho).parts:
        return False
    with connect() as con:
        row = con.execute(
            "SELECT id FROM documentos WHERE id=?", (int(doc_id),)
        ).fetchone()
        if not row:
            return False
        if tamanho is None:
            con.execute(
                "UPDATE documentos SET caminho=? WHERE id=?",
                (caminho, int(doc_id)),
            )
        else:
            con.execute(
                "UPDATE documentos SET caminho=?, tamanho=? WHERE id=?",
                (caminho, int(tamanho), int(doc_id)),
            )
    return True


def _gravar_anexo(rel_dir: Path, nome: str, blob: bytes) -> tuple[Path, str]:
    """Grava o arquivo. Na internet o anexo vai para o Supabase Storage."""
    if armazenamento.ativo():
        pasta = Path("/tmp/vortech-sites") / rel_dir
    else:
        pasta = ROOT / rel_dir
    pasta.mkdir(parents=True, exist_ok=True)
    safe = nome_arquivo_seguro(nome)
    dest = pasta / safe
    n = 1
    while dest.exists():
        dest = pasta / f"{Path(safe).stem}_{n}{Path(safe).suffix}"
        n += 1
    dest.write_bytes(blob)
    rel = (rel_dir / dest.name).as_posix()
    if armazenamento.ativo():
        armazenamento.guardar(rel, blob)
    return dest, rel


def salvar_documento(
    site_id: int, tipo: str, nome: str, blob: bytes
) -> dict[str, Any]:
    dest, rel = _gravar_anexo(Path("data/docs") / str(site_id) / tipo, nome, blob)
    with connect() as con:
        con.execute(
            """
            INSERT INTO documentos (site_id, tipo, nome_arquivo, caminho, tamanho)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(site_id, tipo, nome_arquivo) DO UPDATE SET
              caminho=excluded.caminho,
              tamanho=excluded.tamanho,
              enviado_em=datetime('now','localtime')
            """,
            (site_id, tipo, dest.name, rel, len(blob)),
        )
        row = con.execute(
            "SELECT * FROM documentos WHERE site_id=? AND tipo=? AND nome_arquivo=?",
            (site_id, tipo, dest.name),
        ).fetchone()
        # Anexar já é OK. Sem arquivo, remover_documento volta a PENDENTE.
        con.execute(
            """
            INSERT INTO doc_ok (site_id, tipo, ok_manual, atualizado_em)
            VALUES (?, ?, 1, datetime('now','localtime'))
            ON CONFLICT(site_id, tipo) DO UPDATE SET
              ok_manual=1,
              atualizado_em=datetime('now','localtime')
            """,
            (site_id, tipo),
        )
    return dict(row)


def anexar_email_acionamento(
    site_id: int, nome: str, blob: bytes
) -> dict[str, Any]:
    """Salva .msg/.eml. Data do e-mail pode preencher sites.acionamento (VG/ficha)."""
    from msg_acionamento import ler_email, montar_obs_email

    site = get_site(site_id)
    if not site:
        raise ValueError("Site não encontrado.")
    meta = ler_email(blob, nome)
    doc = salvar_documento(site_id, TIPO_EMAIL_ACIONAMENTO, nome, blob)

    campos: dict[str, Any] = {}
    data_email = (meta.get("data") or "").strip()
    # Data do e-mail → acionamento (preenche vazio ou atualiza ao anexar)
    if data_email:
        campos["acionamento"] = data_email

    bloco = montar_obs_email(meta)
    obs_atual = (site.get("observacao") or "").strip()
    if bloco and bloco not in obs_atual:
        campos["observacao"] = f"{obs_atual}\n{bloco}".strip() if obs_atual else bloco

    if campos:
        atualizar_site(site_id, campos)

    site_novo = get_site(site_id)
    return {
        "documento": doc,
        "meta": meta,
        "campos_atualizados": list(campos.keys()),
        "site": site_novo,
        "checklist": (site_novo or {}).get("checklist") or checklist_site(site_id),
    }


def remover_documento(doc_id: int) -> bool:
    with connect() as con:
        row = con.execute(
            "SELECT * FROM documentos WHERE id=?", (doc_id,)
        ).fetchone()
        if not row:
            return False
        caminho = str(row["caminho"] or "")
        site_id = int(row["site_id"])
        tipo = row["tipo"]
        con.execute("DELETE FROM documentos WHERE id=?", (doc_id,))
        # Sem arquivo do tipo → OK manual não permanece
        if _qtd_docs_tipo(con, site_id, tipo) < 1:
            con.execute(
                """
                UPDATE doc_ok
                SET ok_manual=0, atualizado_em=datetime('now','localtime')
                WHERE site_id=? AND tipo=? AND ok_manual=1
                """,
                (site_id, tipo),
            )
    _apagar_arquivo_rel(caminho)
    return True


def relatorio_documentacao(
    *, projeto: str | None = None, clientes: set[str] | None = None
) -> dict[str, Any]:
    """Visão clara: por site, OK vs PENDENTE em cada tipo."""
    sites = listar_sites(projeto=projeto, clientes=clientes)
    sites = [s for s in sites if not int(s.get("cancelado") or 0)]
    obrigatorios = tipos_obrigatorios_documentacao()
    visiveis = tipos_visiveis_documentacao()
    codigos_obrig = {t["codigo"] for t in obrigatorios}
    linhas = []
    with connect(leitura=True) as con:
        for s in sites:
            docs = [
                dict(r)
                for r in con.execute(
                    "SELECT * FROM documentos WHERE site_id=?", (s["id"],)
                ).fetchall()
            ]
            oks = {
                r["tipo"]: bool(r["ok_manual"])
                for r in con.execute(
                    "SELECT tipo, ok_manual FROM doc_ok WHERE site_id=?", (s["id"],)
                ).fetchall()
            }
            check = checklist_site(s["id"], docs, oks)
            mapa = {c["codigo"]: c for c in check}
            pend = [
                " ".join(str(c["nome"] or "").split())
                for c in check
                if c["codigo"] in codigos_obrig and c["status"] == "PENDENTE"
            ]
            ok_n = sum(
                1
                for c in check
                if c["codigo"] in codigos_obrig and c["status"] == "OK"
            )
            email_anexado = (mapa.get(TIPO_EMAIL_ACIONAMENTO, {}).get("qtd") or 0) > 0
            linhas.append(
                {
                    "id": s["id"],
                    "index_site": s.get("index_site"),
                    "end_id_vortech": s["end_id_vortech"],
                    "id_tim": s["id_tim"],
                    "end_id_tim": s["end_id_tim"],
                    "projeto": s["projeto"],
                    "uf": s["uf"],
                    "municipio": s["municipio"],
                    "status_geral": s["status_geral"],
                    "ok": ok_n,
                    "pendentes": len(pend),
                    "acionamento": s.get("acionamento") or "",
                    "email_acionamento_ok": email_anexado,
                    "total": len(obrigatorios),
                    "pct": pct_ok_inteiro(ok_n, len(obrigatorios)),
                    "lista_pendentes": pend,
                    "itens": [
                        {
                            "codigo": t["codigo"],
                            "nome": t["nome"],
                            "status": mapa[t["codigo"]]["status"],
                            "ok_manual": mapa[t["codigo"]]["ok_manual"],
                            "qtd": mapa[t["codigo"]]["qtd"],
                        }
                        for t in visiveis
                    ],
                }
            )
    linhas.sort(key=chave_ordem_index)
    return {
        "tipos": visiveis,
        "linhas": linhas,
        "resumo": {
            "sites": len(linhas),
            "completos": sum(1 for L in linhas if L["pendentes"] == 0),
            "incompletos": sum(1 for L in linhas if L["pendentes"] > 0),
        },
    }


def count_sites() -> int:
    with connect(leitura=True) as con:
        return int(con.execute("SELECT COUNT(*) FROM sites").fetchone()[0])


def listas_financeiro() -> dict[str, Any]:
    return {
        "periodicidade_locacao": list(FIN_PERIODICIDADE_LOCACAO),
        "forma_pagamento": list(FIN_FORMA_PAGAMENTO),
        "pix_tipo": list(FIN_PIX_TIPO),
        "tipo_conta": list(FIN_TIPO_CONTA),
        "bancos": [
            {"valor": f"{cod} — {nome}", "rotulo": f"{cod} — {nome}"}
            for cod, nome in FIN_BANCOS
        ],
        "indice_reajuste": list(FIN_INDICE_REAJUSTE),
        "reajuste_periodicidade": list(FIN_REAJUSTE_PERIODICIDADE),
        "operadoras_entrante": list(FIN_OPERADORAS_ENTRANTE),
        "status_entrante": list(FIN_STATUS_ENTRANTE),
        "status_pagamento": list(FIN_STATUS_PAGAMENTO),
        "status_cliente_fat": list(FIN_STATUS_CLIENTE_FAT),
        "meses": [{"valor": n, "rotulo": nome} for n, nome in FIN_MESES],
        "dias_vencimento": list(range(1, 32)),
    }


def cliente_operadora_site(site: dict[str, Any] | None) -> str:
    """Cliente atual vem do projeto do site. Hoje só TIM; Claro se o projeto disser."""
    proj = str((site or {}).get("projeto") or "").casefold()
    if "claro" in proj:
        return "Claro"
    return "TIM"


def cliente_do_site_id(site_id: int) -> str | None:
    with connect(leitura=True) as con:
        row = con.execute(
            "SELECT projeto FROM sites WHERE id=?", (int(site_id),)
        ).fetchone()
    if not row:
        return None
    return cliente_operadora_site({"projeto": row["projeto"]})


def site_id_documento(doc_id: int) -> int | None:
    with connect(leitura=True) as con:
        row = con.execute(
            "SELECT site_id FROM documentos WHERE id=?", (int(doc_id),)
        ).fetchone()
    if not row:
        return None
    return int(row["site_id"])


def site_id_por_caminho(rel: str) -> int | None:
    texto = unquote(rel or "").replace("\\", "/").lstrip("/")
    if not texto:
        return None
    with connect(leitura=True) as con:
        row = con.execute(
            "SELECT site_id FROM documentos WHERE caminho=?", (texto,)
        ).fetchone()
        if row:
            return int(row["site_id"])
        row = con.execute(
            """
            SELECT f.site_id
            FROM financeiro_comprovantes c
            JOIN financeiro_faturamentos f ON f.id = c.faturamento_id
            WHERE c.caminho=?
            """,
            (texto,),
        ).fetchone()
        if row:
            return int(row["site_id"])
    partes = texto.split("/")
    if len(partes) >= 3 and partes[0] == "data" and partes[1] == "docs":
        try:
            return int(partes[2])
        except ValueError:
            return None
    return None


def meses_locacao(inicio: Any, fim: Any) -> int | None:
    """Meses entre as datas (dias / 30,4375, arredonda 0,5 para cima)."""
    a = parse_data(inicio)
    b = parse_data(fim)
    if not a or not b or b < a:
        return None
    dias = (b.date() - a.date()).days
    return int(
        (Decimal(dias) / Decimal("30.4375")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


def _txt_fin(valor: Any) -> str:
    if valor is None:
        return ""
    return str(valor).strip()


def _int_fin(valor: Any, *, minimo: int | None = None, maximo: int | None = None):
    texto = _txt_fin(valor)
    if not texto:
        return None
    try:
        n = int(float(str(texto).replace(",", ".")))
    except (TypeError, ValueError):
        raise ValueError("Número inválido.") from None
    if minimo is not None and n < minimo:
        raise ValueError(f"Informe um valor entre {minimo} e {maximo}.")
    if maximo is not None and n > maximo:
        raise ValueError(f"Informe um valor entre {minimo} e {maximo}.")
    return n


def _data_fin(valor: Any) -> str:
    try:
        return data_digitada_para_iso(valor)
    except ValueError:
        raise ValueError(MSG_DATA_DIGITADA) from None


def _normalizar_campo_fin(chave: str, valor: Any) -> Any:
    if chave in CAMPOS_FIN_DATAS:
        return _data_fin(valor)
    if chave == "locacao_dia_vencimento":
        return _int_fin(valor, minimo=1, maximo=31)
    if chave == "reajuste_mes":
        return _int_fin(valor, minimo=1, maximo=12)
    if chave == "tempo_locacao_meses":
        n = _int_fin(valor, minimo=0, maximo=1200)
        return n
    if chave == "cliente_carencia_meses":
        return _int_fin(valor, minimo=0, maximo=1200)
    if chave == "cliente_dia_pagamento":
        return _int_fin(valor, minimo=1, maximo=31)
    if chave == "reajuste_periodicidade":
        texto = _txt_fin(valor)
        return texto or "Anual"
    return _txt_fin(valor)


def _locacao_vazia() -> dict[str, Any]:
    out: dict[str, Any] = {k: "" for k in CAMPOS_FIN_LOCACAO}
    out["valor_aluguel"] = ""
    out["locacao_dia_vencimento"] = ""
    out["tempo_locacao_meses"] = ""
    out["reajuste_mes"] = ""
    out["reajuste_periodicidade"] = "Anual"
    return out


def _cliente_vazio() -> dict[str, Any]:
    return {k: "" for k in CAMPOS_FIN_CLIENTE}


def _exibir_fin_campo(chave: str, valor: Any) -> Any:
    if valor is None:
        return ""
    if chave in {
        "locacao_dia_vencimento",
        "tempo_locacao_meses",
        "reajuste_mes",
        "cliente_carencia_meses",
        "cliente_dia_pagamento",
    }:
        try:
            return int(valor)
        except (TypeError, ValueError):
            return ""
    return valor


def _row_locacao_cliente(row: dict[str, Any] | None, valor_aluguel: Any) -> tuple[dict, dict]:
    loc = _locacao_vazia()
    cli = _cliente_vazio()
    loc["valor_aluguel"] = _txt_fin(valor_aluguel)
    if not row:
        return loc, cli
    for chave in CAMPOS_FIN_LOCACAO:
        loc[chave] = _exibir_fin_campo(chave, row.get(chave))
    for chave in CAMPOS_FIN_CLIENTE:
        cli[chave] = _exibir_fin_campo(chave, row.get(chave))
    if not loc.get("reajuste_periodicidade"):
        loc["reajuste_periodicidade"] = "Anual"
    loc["valor_aluguel"] = _txt_fin(valor_aluguel)
    return loc, cli


def listar_entrantes(site_id: int) -> list[dict[str, Any]]:
    with connect() as con:
        rows = con.execute(
            """
            SELECT id, site_id, operadora, valor, data_inicio, data_fim,
                   status, observacao, ordem
            FROM financeiro_entrantes
            WHERE site_id=?
            ORDER BY ordem, id
            """,
            (site_id,),
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        for chave in ("data_inicio", "data_fim", "valor", "operadora", "status", "observacao"):
            item[chave] = _txt_fin(item.get(chave))
        out.append(item)
    return out


def get_financeiro(site_id: int) -> dict[str, Any] | None:
    site = get_site(site_id)
    if not site:
        return None
    with connect() as con:
        row = _row(
            con.execute(
                "SELECT * FROM financeiro_locacao WHERE site_id=?",
                (site_id,),
            ).fetchone()
        )
    loc, cli = _row_locacao_cliente(row, site.get("valor_aluguel"))
    fats = listar_faturamentos(site_id)
    resumo = {
        "id": site["id"],
        "index_site": site.get("index_site"),
        "end_id_vortech": site.get("end_id_vortech") or "",
        "end_id_tim": site.get("end_id_tim") or "",
        "projeto": site.get("projeto") or "",
        "uf": site.get("uf") or "",
        "municipio": site.get("municipio") or "",
        "status_geral": site.get("status_geral") or "",
        "cancelado": int(site.get("cancelado") or 0),
        "valor_aluguel": loc["valor_aluguel"],
    }
    return {
        "site": resumo,
        "cliente_operadora": cliente_operadora_site(site),
        "locacao": loc,
        "cliente": cli,
        "entrantes": listar_entrantes(site_id),
        "faturamentos": fats,
        "listas": listas_financeiro(),
    }


def _upsert_financeiro_campos(site_id: int, campos: dict[str, Any]) -> None:
    if not campos:
        return
    nomes = list(campos.keys())
    with connect() as con:
        existe = con.execute(
            "SELECT 1 FROM financeiro_locacao WHERE site_id=?", (site_id,)
        ).fetchone()
        if not existe:
            cols = ["site_id"] + nomes + ["atualizado_em"]
            qs = ["?"] * (len(nomes) + 1) + ["datetime('now','localtime')"]
            vals = [site_id] + [campos[k] for k in nomes]
            con.execute(
                f"INSERT INTO financeiro_locacao ({', '.join(cols)}) VALUES ({', '.join(qs)})",
                vals,
            )
            return
        sets = [f"{k}=?" for k in nomes] + ["atualizado_em=datetime('now','localtime')"]
        vals = [campos[k] for k in nomes] + [site_id]
        con.execute(
            f"UPDATE financeiro_locacao SET {', '.join(sets)} WHERE site_id=?",
            vals,
        )


def salvar_financeiro_locacao(site_id: int, dados: dict[str, Any]) -> dict[str, Any]:
    campos: dict[str, Any] = {}
    for chave in CAMPOS_FIN_LOCACAO:
        if chave not in dados:
            continue
        campos[chave] = _normalizar_campo_fin(chave, dados.get(chave))
    ini = campos.get("contrato_inicio")
    fim = campos.get("contrato_fim")
    if ini and fim and campos.get("tempo_locacao_meses") in (None, ""):
        campos["tempo_locacao_meses"] = meses_locacao(ini, fim)
    _upsert_financeiro_campos(site_id, campos)
    if "valor_aluguel" in dados:
        atualizar_site(site_id, {"valor_aluguel": _txt_fin(dados.get("valor_aluguel"))})
    got = get_financeiro(site_id)
    if not got:
        raise ValueError("Site não encontrado.")
    return got


def _sugerir_primeiro_faturamento(inicio: Any, carencia_meses: Any) -> str:
    if not inicio or carencia_meses in (None, ""):
        return ""
    try:
        n = int(carencia_meses)
    except (TypeError, ValueError):
        return ""
    return adicionar_meses(inicio, n)


def salvar_financeiro_cliente(site_id: int, dados: dict[str, Any]) -> dict[str, Any]:
    campos: dict[str, Any] = {}
    for chave in CAMPOS_FIN_CLIENTE:
        if chave not in dados:
            continue
        campos[chave] = _normalizar_campo_fin(chave, dados.get(chave))
    if not campos.get("cliente_primeiro_faturamento"):
        sug = _sugerir_primeiro_faturamento(
            campos.get("cliente_inicio"),
            campos.get("cliente_carencia_meses"),
        )
        if sug:
            campos["cliente_primeiro_faturamento"] = sug
    _upsert_financeiro_campos(site_id, campos)
    got = get_financeiro(site_id)
    if not got:
        raise ValueError("Site não encontrado.")
    return got


def salvar_financeiro_entrantes(
    site_id: int, linhas: list[Any]
) -> dict[str, Any]:
    if not isinstance(linhas, list):
        raise ValueError("Envie a lista de entrantes.")
    normalizadas: list[dict[str, Any]] = []
    for i, item in enumerate(linhas):
        if not isinstance(item, dict):
            raise ValueError("Linha de entrante inválida.")
        eid = item.get("id")
        try:
            eid_n = int(eid) if eid not in (None, "") else None
        except (TypeError, ValueError):
            eid_n = None
        normalizadas.append(
            {
                "id": eid_n,
                "operadora": _txt_fin(item.get("operadora")),
                "valor": _txt_fin(item.get("valor")),
                "data_inicio": _data_fin(item.get("data_inicio")),
                "data_fim": _data_fin(item.get("data_fim")),
                "status": _txt_fin(item.get("status")),
                "observacao": _txt_fin(item.get("observacao")),
                "ordem": i,
            }
        )
    with connect() as con:
        atuais = {
            int(r["id"])
            for r in con.execute(
                "SELECT id FROM financeiro_entrantes WHERE site_id=?", (site_id,)
            ).fetchall()
        }
        keep: set[int] = set()
        for row in normalizadas:
            vals = (
                row["operadora"],
                row["valor"],
                row["data_inicio"],
                row["data_fim"],
                row["status"],
                row["observacao"],
                row["ordem"],
            )
            if row["id"] and row["id"] in atuais:
                con.execute(
                    """
                    UPDATE financeiro_entrantes SET
                      operadora=?, valor=?, data_inicio=?, data_fim=?,
                      status=?, observacao=?, ordem=?
                    WHERE id=? AND site_id=?
                    """,
                    vals + (row["id"], site_id),
                )
                keep.add(row["id"])
            else:
                cur = con.execute(
                    """
                    INSERT INTO financeiro_entrantes (
                      site_id, operadora, valor, data_inicio, data_fim,
                      status, observacao, ordem
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (site_id,) + vals,
                )
                keep.add(int(cur.lastrowid))
        for eid in atuais - keep:
            _apagar_faturamentos_entrante(con, site_id, eid)
            con.execute(
                "DELETE FROM financeiro_entrantes WHERE id=? AND site_id=?",
                (eid, site_id),
            )
    got = get_financeiro(site_id)
    if not got:
        raise ValueError("Site não encontrado.")
    return got


def _normalizar_competencia(valor: Any) -> str:
    texto = _txt_fin(valor).replace("/", "-")
    if not texto:
        return ""
    m = re.match(r"^(\d{4})-(\d{1,2})$", texto)
    if m:
        ano, mes = int(m.group(1)), int(m.group(2))
        if 1 <= mes <= 12:
            return f"{ano:04d}-{mes:02d}"
    m = re.match(r"^(\d{1,2})-(\d{4})$", texto)
    if m:
        mes, ano = int(m.group(1)), int(m.group(2))
        if 1 <= mes <= 12:
            return f"{ano:04d}-{mes:02d}"
    raise ValueError("Competência inválida. Use mês/ano (mm/aaaa).")


def _exibir_competencia(valor: Any) -> str:
    texto = _txt_fin(valor)
    m = re.match(r"^(\d{4})-(\d{2})$", texto)
    if m:
        return f"{m.group(2)}/{m.group(1)}"
    return texto


def _situacoes_do_tipo(tipo: str) -> tuple[str, ...]:
    if tipo == "cliente":
        return FIN_STATUS_CLIENTE_FAT
    return FIN_STATUS_PAGAMENTO


def listar_comprovantes(faturamento_id: int) -> list[dict[str, Any]]:
    with connect() as con:
        rows = con.execute(
            """
            SELECT id, faturamento_id, nome_arquivo, caminho, tamanho, enviado_em
            FROM financeiro_comprovantes
            WHERE faturamento_id=?
            ORDER BY id
            """,
            (faturamento_id,),
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["nome_arquivo"] = _txt_fin(item.get("nome_arquivo"))
        item["caminho"] = _txt_fin(item.get("caminho"))
        out.append(item)
    return out


def _anexos_por_faturamento(con: sqlite3.Connection, ids: list[int]) -> dict[int, list]:
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    rows = con.execute(
        f"""
        SELECT id, faturamento_id, nome_arquivo, caminho, tamanho, enviado_em
        FROM financeiro_comprovantes
        WHERE faturamento_id IN ({q})
        ORDER BY id
        """,
        ids,
    ).fetchall()
    por: dict[int, list] = {}
    for r in rows:
        item = dict(r)
        item["nome_arquivo"] = _txt_fin(item.get("nome_arquivo"))
        item["caminho"] = _txt_fin(item.get("caminho"))
        por.setdefault(int(item["faturamento_id"]), []).append(item)
    return por


def listar_faturamentos(site_id: int) -> dict[str, Any]:
    with connect() as con:
        rows = con.execute(
            """
            SELECT id, site_id, tipo, entrante_id, competencia, valor,
                   data_evento, situacao, ordem
            FROM financeiro_faturamentos
            WHERE site_id=?
            ORDER BY tipo, COALESCE(entrante_id, 0), ordem, id
            """,
            (site_id,),
        ).fetchall()
        ids = [int(r["id"]) for r in rows]
        anexos = _anexos_por_faturamento(con, ids)
    locador: list[dict[str, Any]] = []
    cliente: list[dict[str, Any]] = []
    por_entrante: dict[str, list] = {}
    for r in rows:
        item = {
            "id": int(r["id"]),
            "tipo": _txt_fin(r["tipo"]),
            "entrante_id": r["entrante_id"],
            "competencia": _exibir_competencia(r["competencia"]),
            "valor": _txt_fin(r["valor"]),
            "data_evento": _txt_fin(r["data_evento"]),
            "situacao": _txt_fin(r["situacao"]),
            "anexos": anexos.get(int(r["id"]), []),
        }
        tipo = item["tipo"]
        if tipo == "locador":
            locador.append(item)
        elif tipo == "cliente":
            cliente.append(item)
        elif tipo == "entrante":
            chave = str(int(item["entrante_id"] or 0))
            por_entrante.setdefault(chave, []).append(item)
    return {"locador": locador, "cliente": cliente, "entrantes": por_entrante}


def _apagar_comprovantes_faturamento(con: sqlite3.Connection, fat_id: int) -> None:
    rows = con.execute(
        "SELECT caminho FROM financeiro_comprovantes WHERE faturamento_id=?",
        (fat_id,),
    ).fetchall()
    con.execute(
        "DELETE FROM financeiro_comprovantes WHERE faturamento_id=?", (fat_id,)
    )
    for r in rows:
        _apagar_arquivo_rel(_txt_fin(r["caminho"]))


def _apagar_faturamentos_entrante(
    con: sqlite3.Connection, site_id: int, entrante_id: int
) -> None:
    rows = con.execute(
        """
        SELECT id FROM financeiro_faturamentos
        WHERE site_id=? AND tipo='entrante' AND entrante_id=?
        """,
        (site_id, entrante_id),
    ).fetchall()
    for r in rows:
        _apagar_comprovantes_faturamento(con, int(r["id"]))
    con.execute(
        """
        DELETE FROM financeiro_faturamentos
        WHERE site_id=? AND tipo='entrante' AND entrante_id=?
        """,
        (site_id, entrante_id),
    )


def _apagar_arquivo_rel(rel: str) -> None:
    if not rel:
        return
    path = (ROOT / rel).resolve()
    try:
        if str(path).startswith(str(ROOT.resolve())) and path.is_file():
            path.unlink()
    except OSError:
        pass
    if armazenamento.ativo():
        armazenamento.apagar(rel)


def salvar_financeiro_faturamentos(
    site_id: int,
    tipo: str,
    linhas: list[Any],
    *,
    entrante_id: int | None = None,
) -> dict[str, Any]:
    tipo_n = _txt_fin(tipo).casefold()
    if tipo_n not in FIN_TIPOS_FATURAMENTO:
        raise ValueError("Tipo de histórico inválido.")
    if tipo_n == "entrante":
        try:
            eid = int(entrante_id) if entrante_id not in (None, "") else 0
        except (TypeError, ValueError):
            eid = 0
        if eid <= 0:
            raise ValueError("Salve a operadora entrante antes do histórico.")
        entrante_id = eid
    else:
        entrante_id = None
    if not isinstance(linhas, list):
        raise ValueError("Envie a lista do histórico.")
    situacoes_ok = set(_situacoes_do_tipo(tipo_n))
    normalizadas: list[dict[str, Any]] = []
    for i, item in enumerate(linhas):
        if not isinstance(item, dict):
            raise ValueError("Linha do histórico inválida.")
        sit = _txt_fin(item.get("situacao"))
        if sit and sit not in situacoes_ok:
            raise ValueError("Situação inválida no histórico.")
        rid = item.get("id")
        try:
            rid_n = int(rid) if rid not in (None, "") else None
        except (TypeError, ValueError):
            rid_n = None
        normalizadas.append(
            {
                "id": rid_n,
                "competencia": _normalizar_competencia(item.get("competencia"))
                if _txt_fin(item.get("competencia"))
                else "",
                "valor": _txt_fin(item.get("valor")),
                "data_evento": _data_fin(item.get("data_evento")),
                "situacao": sit,
                "ordem": i,
            }
        )
    with connect() as con:
        if tipo_n == "entrante":
            rows = con.execute(
                """
                SELECT id FROM financeiro_faturamentos
                WHERE site_id=? AND tipo=? AND entrante_id=?
                """,
                (site_id, tipo_n, entrante_id),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT id FROM financeiro_faturamentos
                WHERE site_id=? AND tipo=? AND (entrante_id IS NULL OR entrante_id=0)
                """,
                (site_id, tipo_n),
            ).fetchall()
        atuais = {int(r["id"]) for r in rows}
        keep: set[int] = set()
        for row in normalizadas:
            vals = (
                row["competencia"],
                row["valor"],
                row["data_evento"],
                row["situacao"],
                row["ordem"],
            )
            if row["id"] and row["id"] in atuais:
                con.execute(
                    """
                    UPDATE financeiro_faturamentos SET
                      competencia=?, valor=?, data_evento=?, situacao=?, ordem=?
                    WHERE id=? AND site_id=?
                    """,
                    vals + (row["id"], site_id),
                )
                keep.add(row["id"])
            else:
                cur = con.execute(
                    """
                    INSERT INTO financeiro_faturamentos (
                      site_id, tipo, entrante_id, competencia, valor,
                      data_evento, situacao, ordem
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        site_id,
                        tipo_n,
                        entrante_id,
                        row["competencia"],
                        row["valor"],
                        row["data_evento"],
                        row["situacao"],
                        row["ordem"],
                    ),
                )
                keep.add(int(cur.lastrowid))
        for fid in atuais - keep:
            _apagar_comprovantes_faturamento(con, fid)
            con.execute(
                "DELETE FROM financeiro_faturamentos WHERE id=? AND site_id=?",
                (fid, site_id),
            )
    got = get_financeiro(site_id)
    if not got:
        raise ValueError("Site não encontrado.")
    return got


def salvar_comprovante_faturamento(
    site_id: int, faturamento_id: int, nome: str, blob: bytes
) -> dict[str, Any]:
    with connect() as con:
        row = con.execute(
            """
            SELECT id, site_id FROM financeiro_faturamentos
            WHERE id=? AND site_id=?
            """,
            (faturamento_id, site_id),
        ).fetchone()
    if not row:
        raise ValueError("Linha do histórico não encontrada. Salve o histórico primeiro.")
    dest, rel = _gravar_anexo(
        Path("data/financeiro_comprovantes") / str(site_id) / str(faturamento_id),
        nome,
        blob,
    )
    with connect() as con:
        cur = con.execute(
            """
            INSERT INTO financeiro_comprovantes (
              faturamento_id, nome_arquivo, caminho, tamanho, enviado_em
            ) VALUES (?, ?, ?, ?, datetime('now','localtime'))
            """,
            (faturamento_id, dest.name, rel, len(blob)),
        )
        novo = con.execute(
            "SELECT * FROM financeiro_comprovantes WHERE id=?",
            (cur.lastrowid,),
        ).fetchone()
    item = dict(novo)
    item["nome_arquivo"] = _txt_fin(item.get("nome_arquivo"))
    item["caminho"] = _txt_fin(item.get("caminho"))
    return item


def remover_comprovante_faturamento(comp_id: int, site_id: int) -> bool:
    with connect() as con:
        row = con.execute(
            """
            SELECT c.id, c.caminho
            FROM financeiro_comprovantes c
            JOIN financeiro_faturamentos f ON f.id = c.faturamento_id
            WHERE c.id=? AND f.site_id=?
            """,
            (comp_id, site_id),
        ).fetchone()
        if not row:
            return False
        con.execute("DELETE FROM financeiro_comprovantes WHERE id=?", (comp_id,))
    _apagar_arquivo_rel(_txt_fin(row["caminho"]))
    return True


def publicar_banco_internet() -> None:
    """A internet não manda o arquivo inteiro por cima da foto da rede.

    Gravação lá segue uma linha por vez (ponte). A foto inteira só sai da rede.
    """
    return


def _preparar_copia_internet() -> None:
    """Na Vercel a pasta do app é só leitura. A base viva fica em /tmp e na loja."""
    global DB_PATH
    if os.environ.get("VERCEL") != "1":
        return
    import shutil

    import nuvem

    destino = Path("/tmp/vortech-sites/vortech.db")
    destino.parent.mkdir(parents=True, exist_ok=True)
    origem = Path(__file__).resolve().parent / "data" / "vortech.db"
    baixou = False
    try:
        baixou = nuvem.baixar_banco(destino)
    except Exception as exc:
        print(f"Base da internet: {exc}", flush=True)
    if not baixou and origem.is_file():
        shutil.copy2(origem, destino)
    if destino.is_file():
        DB_PATH = destino
    try:
        init_db()
    except Exception as exc:
        print(f"Base da internet (preparo): {exc}", flush=True)
    if destino.is_file():
        try:
            import ponte

            ponte.preparar_internet(destino)
        except Exception as exc:
            print(f"Fila da internet: {exc}", flush=True)


_preparar_copia_internet()
