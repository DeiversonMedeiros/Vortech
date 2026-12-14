# -*- coding: utf-8 -*-
"""Importa planilha: Tabela geral, Relatório TIM (por cabeçalho) ou cronograma TIM legado."""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from datas import parse_data
from banco import (
    CAMPOS_CADASTRO,
    ETAPAS_KEYS,
    ETAPAS_NOMES_DE,
    ETAPAS_SO_REAL,
    PROJETOS_OFICIAIS,
    aplicar_index_sites_oficial,
    aplicar_separacao_energia,
    connect,
    init_db,
    nome_exibicao_etapa,
    rotulo_campo_etapa,
)
from relatorio_tabela_geral import campos_cadastro_ordenados

# ---------------------------------------------------------------------------
# Cronograma TIM legado (Week 44) — colunas 1-based, linha de cabeçalho = 4
# ---------------------------------------------------------------------------
COL = {
    "obs": 7,
    "end_vortech": 8,
    "id_tim": 9,
    "end_tim": 10,
    "oc": 11,
    "cand": 12,
    "atendimento": 13,
    "focal": 14,
    "projeto": 15,
    "regional": 16,
    "uf": 17,
    "municipio": 18,
    "altura": 19,
    "acionamento": 20,
    "recebimento_sarf": 21,
    "status_geral": 22,
    "status_det": 23,
    "candidato": 24,
    "aluguel": 25,
    "plan_acion_forn": 26,
    "real_acion_forn": 27,
    "plan_sar1": 28,
    "real_sar1": 29,
    "plan_sar2": 31,
    "real_sar2": 32,
    "plan_qualif": 33,
    "real_qualif": 34,
    "plan_aprov_val": 39,
    "real_aprov_val": 40,
    "plan_contrato": 41,
    "real_contrato": 42,
    "plan_sondagem": 43,
    "real_sondagem": 44,
    "plan_exec": 45,
    "real_exec": 46,
    "plan_exec_tim": 48,
    "real_exec_tim": 49,
    "plan_prot_urb": 53,
    "real_prot_urb": 54,
    "plan_lic_urb": 55,
    "real_lic_urb": 56,
    "plan_prot_amb": 57,
    "real_prot_amb": 58,
    "plan_lic_amb": 59,
    "real_lic_amb": 60,
    "real_comar": 61,
    "real_cuos": 62,
    "status_lic": 63,
    "plan_rcu": 66,
    "real_rcu": 67,
    "plan_ntp": 68,
    "real_ntp_env": 69,
    "real_ntp_ass": 70,
    "plan_obra": 71,
    "real_obra": 72,
    "plan_rfi": 73,
    "real_rfi": 74,
    "energia": 75,
    "lote": 4,
    "prioridade": 3,
}

ETAPA_MAP_LEGADO = [
    ("acionamento_cliente", None, "acionamento"),
    ("recebimento_sarf", None, "recebimento_sarf"),
    ("acionamento_sar", "plan_acion_forn", "real_acion_forn"),
    ("recebimento_sar1", "plan_sar1", "real_sar1"),
    ("recebimento_sar2", "plan_sar2", "real_sar2"),
    ("qualificacao_tim", "plan_qualif", "real_qualif"),
    ("contrato", "plan_contrato", "real_contrato"),
    ("sondagem", "plan_sondagem", "real_sondagem"),
    ("executivo", "plan_exec", "real_exec"),
    ("executivo_tim", "plan_exec_tim", "real_exec_tim"),
    ("prot_urb", "plan_prot_urb", "real_prot_urb"),
    ("lic_urb", "plan_lic_urb", "real_lic_urb"),
    ("prot_amb", "plan_prot_amb", "real_prot_amb"),
    ("lic_amb", "plan_lic_amb", "real_lic_amb"),
    ("comar", None, "real_comar"),
    ("cuos", None, "real_cuos"),
    ("rcu", "plan_rcu", "real_rcu"),
    ("ntp", "plan_ntp", "real_ntp_ass"),
    ("inicio_obra", "plan_obra", "real_obra"),
    ("rfi", "plan_rfi", "real_rfi"),
]

SHEETS_LEGADO = {
    "PROJETO ULC": "ULTRA LOW COST",
    "PROJETO B2C REMANEJAMENTO": "B2C REMANEJAMENTO",
}

PROJETO_PADRAO = "ULTRA LOW COST"


def _cell(ws, r: int, c: int) -> Any:
    return ws.cell(r, c).value


def _norm_header(v: Any) -> str:
    s = str(v or "").strip().casefold()
    for a, b in (
        ("forcecedor", "fornecedor"),
        ("á", "a"),
        ("à", "a"),
        ("ã", "a"),
        ("â", "a"),
        ("é", "e"),
        ("ê", "e"),
        ("í", "i"),
        ("ó", "o"),
        ("ô", "o"),
        ("õ", "o"),
        ("ú", "u"),
        ("ç", "c"),
    ):
        s = s.replace(a, b)
    return " ".join(s.split())


def _eh_na(v: Any) -> bool:
    if v is None:
        return False
    compact = str(v).strip().casefold().replace(" ", "")
    return compact in {"n/a", "na", "n.a.", "n.a"}


def _txt(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, (datetime, date)):
        dt = parse_data(v)
        return dt.strftime("%Y-%m-%d") if dt else None
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    s = str(v).strip()
    if not s:
        return None
    dt = parse_data(s)
    return dt.strftime("%Y-%m-%d") if dt else s


_RE_DATA_OBS = re.compile(
    r"(?:0[1-9]|[12]\d|3[01])/(?:0[1-9]|1[0-2])/(?:\d{4}|\d{2})(?!\d)"
)
_RE_DATA_OBS_INI = re.compile(
    r"^(?:0[1-9]|[12]\d|3[01])/(?:0[1-9]|1[0-2])/(?:\d{4}|\d{2})(?!\d)"
)
_RE_MID_ESQ_OBS = re.compile(r"(?:\bem|\bpara|\bde|[-–—])\s*$", re.I)


def normalizar_observacao_rollout(texto: str | None) -> str:
    """Nova linha = nova entrada (dd/mm/yy no início). Datas no meio da frase ficam.

    Recompõe quebras falsas do tipo "RFI em\\n30/09/26" e só insere \\n antes de
    data que parece início de acompanhamento (data + hífen), nunca após em/para/de/-.
    """
    if texto is None:
        return ""
    src = str(texto).replace("\r\n", "\n").replace("\r", "\n")
    fundidas: list[str] = []
    for linha in src.split("\n"):
        dir_ = linha.lstrip()
        if fundidas and _RE_DATA_OBS_INI.match(dir_) and _RE_MID_ESQ_OBS.search(fundidas[-1]):
            esq = fundidas[-1]
            sep = "" if esq.endswith(" ") or dir_.startswith(" ") else " "
            fundidas[-1] = esq + sep + dir_
        else:
            fundidas.append(linha)
    src = "\n".join(fundidas)
    partes: list[str] = []
    ultimo = 0
    for m in _RE_DATA_OBS.finditer(src):
        ini, fim = m.start(), m.end()
        partes.append(src[ultimo:ini])
        antes = src[:ini]
        quebra = antes.rfind("\n")
        na_linha = antes if quebra < 0 else antes[quebra + 1 :]
        depois = src[fim:]
        parece_entrada = bool(re.match(r"\s*-", depois))
        mid_frase = bool(_RE_MID_ESQ_OBS.search(na_linha))
        if na_linha.strip() and parece_entrada and not mid_frase:
            partes.append("\n")
        partes.append(m.group(0))
        ultimo = fim
    partes.append(src[ultimo:])
    return "".join(partes)


def _txt_livre(v: Any) -> str | None:
    """Texto longo (observação): normaliza entradas; não corta data mid-line."""
    if v is None:
        return None
    if isinstance(v, (datetime, date)):
        return _txt(v)
    s = normalizar_observacao_rollout(str(v)).strip()
    return s or None


def _txt_etapa(v: Any) -> str | None:
    """Datas de etapa: ISO, vazio, ou texto N/A (não aplicável). Campo TEXT."""
    if v is None or v == "":
        return None
    if _eh_na(v):
        return "N/A"
    return _txt(v)


def _num(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _normalizar_projeto(projeto: str | None, default: str) -> str:
    s = (projeto or "").strip() or default
    key = " ".join(s.upper().replace("_", " ").replace("-", " ").split())
    if key.startswith("PROJETO "):
        key = key[8:].strip()
    compact = key.replace(" ", "")
    if compact in ("REMANEJAMENTO", "B2CREMANEJAMENTO"):
        return "B2C REMANEJAMENTO"
    if "REMANEJAMENTO" in compact and "ULTRA" not in compact and "ULC" not in compact:
        return "B2C REMANEJAMENTO"
    return s


def _valor_cadastro(chave: str, bruto: Any) -> Any:
    if chave in {"altura_ev", "lat", "long"}:
        return _num(bruto)
    if chave == "uf":
        t = _txt(bruto)
        return (t or "").upper() or None
    if chave == "projeto":
        return _normalizar_projeto(_txt(bruto), PROJETO_PADRAO)
    if chave == "observacao":
        return _txt_livre(bruto)
    if chave == "index_site":
        if bruto is None or bruto == "":
            return None
        try:
            return int(float(bruto))
        except (TypeError, ValueError):
            t = _txt(bruto)
            if not t:
                return None
            dig = "".join(ch for ch in t if ch.isdigit())
            return int(dig) if dig else None
    if chave == "valor_aluguel":
        # Mantém texto (já pode vir formatado R$ … do Excel gerado).
        if bruto is None or bruto == "":
            return None
        if isinstance(bruto, (int, float)):
            n = float(bruto)
            return f"R$ {n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return _txt(bruto)
    return _txt(bruto)


# ---------------------------------------------------------------------------
# Tabela geral (fluxo oficial)
# ---------------------------------------------------------------------------


def _mapas_rotulos() -> tuple[dict[str, str], dict[str, str]]:
    """rótulo_norm → chave cadastro; nome_etapa_norm → chave etapa."""
    cad = {_norm_header(rotulo): chave for chave, rotulo in campos_cadastro_ordenados()}
    # Rótulos antigos da Tabela geral — continuam mapeando o mesmo campo.
    cad.setdefault(_norm_header("INDEX"), "index_site")
    cad.setdefault(_norm_header("Index"), "index_site")
    cad.setdefault(_norm_header("Candidato aprovado"), "candidato_aprovado")
    cad.setdefault(_norm_header("Candidato Qualificado"), "candidato_aprovado")
    cad.setdefault(_norm_header("Focal"), "focal")
    cad.setdefault(_norm_header("Ponto Focal"), "focal")
    cad.setdefault(_norm_header("Ponto Focal Regional"), "focal")
    cad.setdefault(_norm_header("Ponto Focal\nRegional"), "focal")
    cad.setdefault(_norm_header("Concessionária de Energia"), "concessionaria_energia")
    cad.setdefault(_norm_header("Fornecedor de Energia"), "concessionaria_energia")
    cad.setdefault(_norm_header("Medidor"), "numero_medidor")
    cad.setdefault(_norm_header("Número do Medidor"), "numero_medidor")
    cad.setdefault(_norm_header("Numero Medidor"), "numero_medidor")
    # Rótulos antigos de status_geral / status_detalhado — planilha já exportada continua importando.
    cad.setdefault(_norm_header("Status"), "status_geral")
    cad.setdefault(_norm_header("Detalhe"), "status_detalhado")
    # Rótulo antigo de status_licenciamento (a chave no banco não muda).
    cad.setdefault(_norm_header("Status licenciamento"), "status_licenciamento")
    cad.setdefault(_norm_header("Status Licenciamento"), "status_licenciamento")
    cad.setdefault(_norm_header("Status Geral de Licenciamento"), "status_licenciamento")
    # Rótulo antigo da coluna observacao — planilha já exportada continua importando.
    cad.setdefault(_norm_header("Observação"), "observacao")
    cad.setdefault(_norm_header("Observação do roll-out"), "observacao")
    cad.setdefault(_norm_header("Observação do rollout"), "observacao")
    cad.setdefault(_norm_header("Altura (EV)"), "altura_ev")
    cad.setdefault(_norm_header("Altura EV"), "altura_ev")
    cad.setdefault(_norm_header("LAT"), "lat")
    cad.setdefault(_norm_header("Latitude"), "lat")
    cad.setdefault(_norm_header("LONG"), "long")
    cad.setdefault(_norm_header("Longitude"), "long")
    cad.setdefault(_norm_header("Valor aluguel"), "valor_aluguel")
    cad.setdefault(_norm_header("Status Detalhado"), "status_detalhado")
    etp = {_norm_header(nome): chave for chave, nome in ETAPAS_KEYS}
    etp.setdefault(_norm_header("Emissão COMAR"), "comar")
    etp.setdefault(_norm_header("Emissão CUOS"), "cuos")
    etp.setdefault(_norm_header("Habite-se"), "habite_se")
    etp.setdefault(_norm_header("Habitese"), "habite_se")
    etp.setdefault(_norm_header("Recebimento da SARF"), "recebimento_sarf")
    etp.setdefault(_norm_header("Recebimento do SARF"), "recebimento_sarf")
    etp.setdefault(_norm_header("Licenciam Urbanístico PROTOCOLO"), "prot_urb")
    etp.setdefault(_norm_header("Licenciam Urbanístico"), "lic_urb")
    etp.setdefault(_norm_header("Licenciam Ambiental PROTOCOLO"), "prot_amb")
    etp.setdefault(_norm_header("Licenciam Ambiental"), "lic_amb")
    for chave, nome_antigo in ETAPAS_NOMES_DE.items():
        etp.setdefault(_norm_header(nome_antigo), chave)
    return cad, etp


_CAMPOS_ETAPA_SUB = frozenset(
    {
        "previsto",
        "planejado",
        "plan",
        "enviada",
        "enviado",
        "real",
        "realizado",
        "assinada",
        "assinado",
    }
)


def _linha_parece_contagem(ws, r: int, max_c: int) -> bool:
    """Linha SUBTOTAL/números acima do cabeçalho — não é grupo nem título."""
    vistos = 0
    numericos = 0
    for c in range(1, min(max_c, 8) + 1):
        v = _cell(ws, r, c)
        if v is None or str(v).strip() == "":
            continue
        vistos += 1
        s = str(v).strip()
        if s.upper().startswith("=SUBTOTAL"):
            return True
        try:
            float(s.replace(",", "."))
            numericos += 1
        except ValueError:
            return False
    return vistos > 0 and numericos == vistos


def _localizar_cabecalho_tabela_geral(ws) -> tuple[int, int] | None:
    """
    Retorna (row_grupo, row_campo) onde row_campo contém END_ID Vortech.
    Layout oficial: grupo na linha N-1, campos na linha N.
    A linha de SUBTOTAL acima do header não entra como grupo.
    """
    max_r = min(ws.max_row or 0, 20)
    max_c = min(ws.max_column or 0, 200)
    alvo = _norm_header("END_ID Vortech")
    for r in range(1, max_r + 1):
        for c in range(1, max_c + 1):
            if _norm_header(_cell(ws, r, c)) != alvo:
                continue
            if r + 1 <= (ws.max_row or 0):
                for cc in range(1, max_c + 1):
                    if _norm_header(_cell(ws, r + 1, cc)) in _CAMPOS_ETAPA_SUB:
                        return r, r + 1
            row_campo = r
            row_grupo = r - 1 if r > 1 else r
            if row_grupo != row_campo and _linha_parece_contagem(ws, row_grupo, max_c):
                row_grupo = row_campo
            return row_grupo, row_campo
    return None


def _mapear_colunas_tabela_geral(
    ws, row_grupo: int, row_campo: int
) -> tuple[dict[int, str], dict[int, tuple[str, str]]]:
    """
    Colunas de cadastro: col → chave.
    Colunas de etapa: col → (chave_etapa, 'planejado'|'real').
    """
    cad_rotulos, etp_rotulos = _mapas_rotulos()
    chave_por_titulo = _mapa_titulo_etapa()
    max_c = ws.max_column or 0
    cadastro_cols: dict[int, str] = {}
    etapa_cols: dict[int, tuple[str, str]] = {}

    grupo_atual = ""
    for c in range(1, max_c + 1):
        g_bruto = _cell(ws, row_grupo, c)
        if g_bruto is not None and str(g_bruto).strip():
            grupo_atual = str(g_bruto).strip()
        campo_bruto = _cell(ws, row_campo, c)
        campo = str(campo_bruto or "").strip()
        if not campo and not grupo_atual:
            continue

        g_norm = _norm_header(grupo_atual)
        c_norm = _norm_header(campo)

        if g_norm == "cadastro" or c_norm in cad_rotulos or g_norm in cad_rotulos:
            chave = cad_rotulos.get(c_norm) or cad_rotulos.get(g_norm)
            if chave:
                cadastro_cols[c] = chave
            continue

        if c_norm in chave_por_titulo:
            etapa_cols[c] = chave_por_titulo[c_norm]
            continue
        if g_norm in chave_por_titulo and not campo:
            etapa_cols[c] = chave_por_titulo[g_norm]
            continue

        chave_et = etp_rotulos.get(g_norm)
        if not chave_et:
            continue
        if c_norm in ("previsto", "planejado", "plan", "enviada", "enviado"):
            etapa_cols[c] = (chave_et, "planejado")
        elif c_norm in ("real", "realizado", "assinada", "assinado"):
            etapa_cols[c] = (chave_et, "real")
        elif chave_et in ETAPAS_SO_REAL:
            # Etapa só Real: a subcoluna pode vir vazia / só com o grupo.
            etapa_cols[c] = (chave_et, "real")
    return cadastro_cols, etapa_cols


def _aba_e_tabela_geral(ws) -> bool:
    """Exige END_ID Vortech + grupo Cadastro (não confunde com cronograma TIM)."""
    cab = _localizar_cabecalho_tabela_geral(ws)
    if not cab:
        return False
    row_grupo, row_campo = cab
    max_c = min(ws.max_column or 0, 40)
    tem_cadastro = False
    for c in range(1, max_c + 1):
        if _norm_header(_cell(ws, row_grupo, c)) == "cadastro":
            tem_cadastro = True
            break
        # Faixa título às vezes tem o marcador de layout
    if tem_cadastro:
        return True
    # Marcador escrito pelo gerador na linha 2
    for r in (1, 2):
        bruto = str(_cell(ws, r, 1) or "").casefold().replace(" ", "")
        if "layout=tabela-geral" in bruto:
            return True
    return False


def _parece_tabela_geral(wb) -> bool:
    if "Tabela geral" in wb.sheetnames:
        return True
    for name in wb.sheetnames:
        if name in SHEETS_LEGADO:
            continue
        if _aba_e_tabela_geral(wb[name]):
            return True
    return False


def _parece_cronograma_tim(wb) -> bool:
    return any(nome in wb.sheetnames for nome in SHEETS_LEGADO)


def importar_tabela_geral(path: Path, *, semana: str | None = None) -> dict[str, Any]:
    """Upsert pela chave END_ID Vortech — cadastro + etapas; não mexe em docs/ok_manual."""
    init_db()
    wb = load_workbook(path, data_only=True)
    ws = wb["Tabela geral"] if "Tabela geral" in wb.sheetnames else None
    if ws is None:
        for name in wb.sheetnames:
            cand = wb[name]
            if _localizar_cabecalho_tabela_geral(cand):
                ws = cand
                break
    if ws is None:
        raise ValueError(
            "Planilha sem layout da Tabela geral (aba 'Tabela geral' ou coluna END_ID Vortech)."
        )

    cab = _localizar_cabecalho_tabela_geral(ws)
    if not cab:
        raise ValueError("Não achei o cabeçalho END_ID Vortech na planilha.")
    row_grupo, row_campo = cab
    cadastro_cols, etapa_cols = _mapear_colunas_tabela_geral(ws, row_grupo, row_campo)
    if "end_id_vortech" not in cadastro_cols.values():
        raise ValueError("Coluna END_ID Vortech obrigatória para importar.")

    col_end = next(c for c, k in cadastro_cols.items() if k == "end_id_vortech")
    criados = 0
    atualizados = 0
    ignorados = 0

    with connect() as con:
        for r in range(row_campo + 1, (ws.max_row or 0) + 1):
            end_v = _txt(_cell(ws, r, col_end))
            if not end_v:
                # Linha em branco no bloco: para se várias colunas vazias
                amostra = [
                    _cell(ws, r, c)
                    for c in list(cadastro_cols)[:5] + list(etapa_cols)[:3]
                ]
                if all(v is None or str(v).strip() == "" for v in amostra):
                    continue
                ignorados += 1
                continue

            campos: dict[str, Any] = {"end_id_vortech": end_v}
            for c, chave in cadastro_cols.items():
                if chave == "end_id_vortech":
                    continue
                campos[chave] = _valor_cadastro(chave, _cell(ws, r, c))

            if not (campos.get("projeto") or "").strip():
                campos["projeto"] = PROJETO_PADRAO

            existing = con.execute(
                """
                SELECT id, numero_medidor, concessionaria_energia
                FROM sites WHERE end_id_vortech=?
                """,
                (end_v,),
            ).fetchone()
            conc, med = aplicar_separacao_energia(
                campos.get(
                    "concessionaria_energia",
                    existing["concessionaria_energia"] if existing else None,
                ),
                campos.get(
                    "numero_medidor",
                    existing["numero_medidor"] if existing else None,
                ),
            )
            campos["concessionaria_energia"] = conc
            campos["numero_medidor"] = med

            if existing:
                site_id = int(existing["id"])
                update_keys = [
                    k
                    for k in campos
                    if k != "end_id_vortech"
                    and (
                        k in CAMPOS_CADASTRO
                        or k in ("projeto", "status_geral", "status_detalhado", "index_site")
                    )
                ]
                if update_keys:
                    sets = ", ".join(f"{k}=?" for k in update_keys)
                    vals = [campos[k] for k in update_keys]
                    vals.append(site_id)
                    con.execute(
                        f"UPDATE sites SET {sets}, atualizado_em=datetime('now','localtime') WHERE id=?",
                        vals,
                    )
                atualizados += 1
            else:
                cols = ", ".join(campos.keys())
                qs = ", ".join("?" for _ in campos)
                cur = con.execute(
                    f"INSERT INTO sites ({cols}) VALUES ({qs})",
                    list(campos.values()),
                )
                site_id = int(cur.lastrowid)
                criados += 1

            # Agrupa planejado/real por chave de etapa
            por_etapa: dict[str, dict[str, str | None]] = {}
            for c, (chave_et, campo) in etapa_cols.items():
                val = _txt(_cell(ws, r, c))
                if val is None:
                    continue
                bucket = por_etapa.setdefault(chave_et, {})
                bucket[campo] = val

            for chave_et, vals in por_etapa.items():
                plan = vals.get("planejado")
                real = vals.get("real")
                if plan is None and real is None:
                    continue
                if chave_et in ETAPAS_SO_REAL:
                    plan = None
                con.execute(
                    """
                    INSERT INTO etapas (site_id, chave, planejado, real)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(site_id, chave) DO UPDATE SET
                      planejado=COALESCE(excluded.planejado, etapas.planejado),
                      real=COALESCE(excluded.real, etapas.real)
                    """,
                    (site_id, chave_et, plan, real),
                )

        total = criados + atualizados
        con.execute(
            "INSERT INTO imports (arquivo, semana, total_sites) VALUES (?, ?, ?)",
            (path.name, semana or "tabela-geral", total),
        )

    return {
        "ok": True,
        "modo": "tabela_geral",
        "total": criados + atualizados,
        "criados": criados,
        "atualizados": atualizados,
        "ignorados": ignorados,
        "arquivo": path.name,
    }


# ---------------------------------------------------------------------------
# Legado TIM
# ---------------------------------------------------------------------------


def _mapa_titulo_etapa() -> dict[str, tuple[str, str]]:
    """rótulo_norm → (chave, planejado|real) dos títulos oficiais."""
    out: dict[str, tuple[str, str]] = {}
    for chave, nome in ETAPAS_KEYS:
        visivel = nome_exibicao_etapa(chave, nome)
        if chave in ETAPAS_SO_REAL:
            rot = rotulo_campo_etapa(chave, "real", nome=nome)
            out[_norm_header(rot)] = (chave, "real")
            antigo = ETAPAS_NOMES_DE.get(chave)
            if antigo:
                out.setdefault(_norm_header(antigo), (chave, "real"))
            continue
        for campo in ("planejado", "real"):
            rot = rotulo_campo_etapa(chave, campo, nome=nome)
            out[_norm_header(rot)] = (chave, campo)
        # Planilhas antigas com traço ("Tarefa - Previsto").
        out.setdefault(_norm_header(f"{nome} - Previsto"), (chave, "planejado"))
        out.setdefault(_norm_header(f"{nome} - Real"), (chave, "real"))
        out.setdefault(_norm_header(f"{visivel} - Previsto"), (chave, "planejado"))
        out.setdefault(_norm_header(f"{visivel} - Real"), (chave, "real"))
        antigo = ETAPAS_NOMES_DE.get(chave)
        if antigo:
            out.setdefault(_norm_header(f"{antigo} - Previsto"), (chave, "planejado"))
            out.setdefault(_norm_header(f"{antigo} - Real"), (chave, "real"))
            out.setdefault(_norm_header(f"{antigo} Previsto"), (chave, "planejado"))
            out.setdefault(_norm_header(f"{antigo} Real"), (chave, "real"))
            out.setdefault(_norm_header(f"{antigo}\nPrevisto"), (chave, "planejado"))
            out.setdefault(_norm_header(f"{antigo}\nReal"), (chave, "real"))
    for chave, antigo in (
        ("prot_urb", "Licenciam Urbanístico PROTOCOLO"),
        ("lic_urb", "Licenciam Urbanístico"),
        ("prot_amb", "Licenciam Ambiental PROTOCOLO"),
        ("lic_amb", "Licenciam Ambiental"),
    ):
        out.setdefault(_norm_header(f"{antigo} Previsto"), (chave, "planejado"))
        out.setdefault(_norm_header(f"{antigo} Real"), (chave, "real"))
        out.setdefault(_norm_header(f"{antigo}\nPrevisto"), (chave, "planejado"))
        out.setdefault(_norm_header(f"{antigo}\nReal"), (chave, "real"))
    for chave, titulos in (
        ("rcu", ("rcu enviada", "rcu enviado", "rcu - previsto")),
        ("ntp", ("ntp enviada", "ntp enviado", "ntp - previsto")),
        ("ndd", ("ndd enviada", "ndd enviado", "ndd - previsto")),
    ):
        for t in titulos:
            out.setdefault(_norm_header(t), (chave, "planejado"))
    for chave, titulos in (
        ("rcu", ("rcu assinada", "rcu assinado", "rcu - real")),
        ("ntp", ("ntp assinada", "ntp assinado", "ntp - real")),
        ("ndd", ("ndd assinada", "ndd assinado", "ndd - real")),
    ):
        for t in titulos:
            out.setdefault(_norm_header(t), (chave, "real"))
    return out


def _cols_ndd_opcionais(ws) -> tuple[int | None, int | None]:
    """Localiza NDD enviada/assinada no cabeçalho do cronograma TIM, se existir."""
    plan = None
    real = None
    for c in range(1, (ws.max_column or 0) + 1):
        h = _norm_header(_cell(ws, 4, c))
        if not h:
            continue
        if h in {"ndd enviada", "ndd - previsto", "ndd previsto", "plan ndd"}:
            plan = c
        elif h in {"ndd assinada", "ndd - real", "ndd real", "real ndd"}:
            real = c
        elif h == "ndd" and "previsto" in _norm_header(_cell(ws, 3, c) or ""):
            plan = c
        elif h == "ndd" and "real" in _norm_header(_cell(ws, 3, c) or ""):
            real = c
    return plan, real


def _cols_fornecedor_opcionais(ws) -> dict[str, int]:
    achados: dict[str, int] = {}
    for c in range(1, (ws.max_column or 0) + 1):
        h = _norm_header(_cell(ws, 4, c))
        if not h:
            continue
        if "fornecedor" in h and "aquisi" in h and "fornecedor_aquisicao" not in achados:
            achados["fornecedor_aquisicao"] = c
        elif (
            "fornecedor" in h
            and "licenci" in h
            and "fornecedor_licenciamento" not in achados
        ):
            achados["fornecedor_licenciamento"] = c
    return achados


def importar_cronograma_tim(path: Path, *, semana: str | None = None) -> dict[str, Any]:
    """Import legado: abas PROJETO ULC / B2C REMANEJAMENTO (Week 44)."""
    init_db()
    wb = load_workbook(path, data_only=True)
    total = 0
    with connect() as con:
        for sheet_name, projeto_default in SHEETS_LEGADO.items():
            if sheet_name not in wb.sheetnames:
                continue
            ws = wb[sheet_name]
            cols_forn = _cols_fornecedor_opcionais(ws)
            ndd_plan, ndd_real = _cols_ndd_opcionais(ws)
            for r in range(5, ws.max_row + 1):
                end_v = _txt(_cell(ws, r, COL["end_vortech"]))
                if not end_v:
                    continue
                projeto = _normalizar_projeto(
                    _txt(_cell(ws, r, COL["projeto"])), projeto_default
                )
                status_g = _txt(_cell(ws, r, COL["status_geral"]))
                status_d = _txt(_cell(ws, r, COL["status_det"]))
                cancelado = 1 if (
                    (status_g or "").upper() == "CANCELADO"
                    or "cancelado" in (status_d or "").lower()
                ) else 0
                campos = {
                    "end_id_vortech": end_v,
                    "id_tim": _txt(_cell(ws, r, COL["id_tim"])),
                    "end_id_tim": _txt(_cell(ws, r, COL["end_tim"])),
                    "oc": _txt(_cell(ws, r, COL["oc"])),
                    "projeto": projeto,
                    "regional": _txt(_cell(ws, r, COL["regional"])),
                    "uf": (_txt(_cell(ws, r, COL["uf"])) or "").upper() or None,
                    "municipio": _txt(_cell(ws, r, COL["municipio"])),
                    "altura_ev": _num(_cell(ws, r, COL["altura"])),
                    "atendimento": _txt(_cell(ws, r, COL["atendimento"])),
                    "focal": _txt(_cell(ws, r, COL["focal"])),
                    "lote": _txt(_cell(ws, r, COL["lote"])),
                    "cand_sarf": _txt(_cell(ws, r, COL["cand"])),
                    "candidato_aprovado": _txt(_cell(ws, r, COL["candidato"])),
                    "valor_aluguel": _txt(_cell(ws, r, COL["aluguel"])),
                    "status_geral": status_g,
                    "status_detalhado": status_d,
                    "status_licenciamento": _txt(_cell(ws, r, COL["status_lic"])),
                    "observacao": _txt_livre(_cell(ws, r, COL["obs"])),
                    "acionamento": _txt(_cell(ws, r, COL["acionamento"])),
                    "prioridade": _txt(_cell(ws, r, COL["prioridade"])),
                    "cancelado": cancelado,
                }
                for chave, col in cols_forn.items():
                    campos[chave] = _txt(_cell(ws, r, col))
                existing = con.execute(
                    """
                    SELECT id, observacao, acionamento,
                           numero_medidor, concessionaria_energia
                    FROM sites WHERE end_id_vortech=?
                    """,
                    (end_v,),
                ).fetchone()
                conc, med = aplicar_separacao_energia(
                    _txt(_cell(ws, r, COL["energia"])),
                    existing["numero_medidor"] if existing else None,
                )
                campos["concessionaria_energia"] = conc
                campos["numero_medidor"] = med
                if existing:
                    site_id = existing["id"]
                    update_keys = [
                        k
                        for k in campos
                        if k != "end_id_vortech"
                        and not (
                            k == "observacao"
                            and (existing["observacao"] or "").strip()
                        )
                        and not (
                            k == "acionamento"
                            and (existing["acionamento"] or "").strip()
                        )
                    ]
                    sets = ", ".join(f"{k}=?" for k in update_keys)
                    vals = [campos[k] for k in update_keys]
                    vals.append(site_id)
                    con.execute(
                        f"UPDATE sites SET {sets}, atualizado_em=datetime('now','localtime') WHERE id=?",
                        vals,
                    )
                else:
                    cols = ", ".join(campos.keys())
                    qs = ", ".join("?" for _ in campos)
                    cur = con.execute(
                        f"INSERT INTO sites ({cols}) VALUES ({qs})",
                        list(campos.values()),
                    )
                    site_id = int(cur.lastrowid)
                for chave, plan_k, real_k in ETAPA_MAP_LEGADO:
                    plan = _txt(_cell(ws, r, COL[plan_k])) if plan_k else None
                    real = _txt(_cell(ws, r, COL[real_k])) if real_k else None
                    if plan is None and real is None:
                        continue
                    con.execute(
                        """
                        INSERT INTO etapas (site_id, chave, planejado, real)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(site_id, chave) DO UPDATE SET
                          planejado=COALESCE(excluded.planejado, etapas.planejado),
                          real=COALESCE(excluded.real, etapas.real)
                        """,
                        (site_id, chave, plan, real),
                    )
                if ndd_plan or ndd_real:
                    plan_ndd = _txt(_cell(ws, r, ndd_plan)) if ndd_plan else None
                    real_ndd = _txt(_cell(ws, r, ndd_real)) if ndd_real else None
                    if plan_ndd is not None or real_ndd is not None:
                        con.execute(
                            """
                            INSERT INTO etapas (site_id, chave, planejado, real)
                            VALUES (?, 'ndd', ?, ?)
                            ON CONFLICT(site_id, chave) DO UPDATE SET
                              planejado=COALESCE(excluded.planejado, etapas.planejado),
                              real=COALESCE(excluded.real, etapas.real)
                            """,
                            (site_id, plan_ndd, real_ndd),
                        )
                total += 1
        con.execute(
            "INSERT INTO imports (arquivo, semana, total_sites) VALUES (?, ?, ?)",
            (path.name, semana or path.stem, total),
        )
    return {
        "ok": True,
        "modo": "cronograma_tim",
        "total": total,
        "criados": None,
        "atualizados": None,
        "arquivo": path.name,
    }


def _pular_cabecalho(c_norm: str) -> bool:
    """Cand. SARF saiu do sistema — não mapear nem por posição."""
    return "cand" in c_norm and "sarf" in c_norm


def _mapear_colunas_por_cabecalho(
    ws, row_campo: int
) -> tuple[dict[int, str], dict[int, tuple[str, str]]]:
    """Uma linha de títulos → cadastro/etapas pelo NOME (aliases DE→PARA inclusos)."""
    cad_rotulos, etp_rotulos = _mapas_rotulos()
    chave_por_titulo = _mapa_titulo_etapa()
    cadastro_cols: dict[int, str] = {}
    etapa_cols: dict[int, tuple[str, str]] = {}
    for c in range(1, (ws.max_column or 0) + 1):
        campo = str(_cell(ws, row_campo, c) or "").strip()
        if not campo:
            continue
        c_norm = _norm_header(campo)
        if _pular_cabecalho(c_norm):
            continue
        if c_norm in cad_rotulos:
            cadastro_cols[c] = cad_rotulos[c_norm]
            continue
        if c_norm in chave_por_titulo:
            etapa_cols[c] = chave_por_titulo[c_norm]
            continue
        if c_norm in etp_rotulos:
            etapa_cols[c] = (etp_rotulos[c_norm], "real")
    return cadastro_cols, etapa_cols


def _parece_relatorio_tim(wb) -> bool:
    for name in wb.sheetnames:
        ws = wb[name]
        titulo = _norm_header(_cell(ws, 1, 1))
        if "relatorio tim" in titulo:
            return True
        cab = _localizar_cabecalho_tabela_geral(ws)
        if not cab:
            continue
        _row_grupo, row_campo = cab
        for c in range(1, min(ws.max_column or 0, 8) + 1):
            if _norm_header(_cell(ws, row_campo, c)) in {
                "observacao rollout",
                "observacao do roll-out",
                "observacao do rollout",
            }:
                return True
    return False


def _status_indica_cancelado(status_g: str | None) -> int:
    return 1 if (status_g or "").strip().casefold() == "cancelado" else 0


def _projeto_default_aba(nome_aba: str) -> str:
    key = " ".join((nome_aba or "").upper().replace("_", " ").replace("-", " ").split())
    if key.startswith("PROJETO "):
        key = key[8:].strip()
    return _normalizar_projeto(key, PROJETO_PADRAO)


# Não vêm no Relatório TIM — zerar no UPDATE (mesmo id). Sem Cand. SARF.
CAMPOS_ZERAR_RELATORIO_TIM: tuple[str, ...] = (
    "lote",
    "rf_azimute",
    "tx",
    "fornecedor_aquisicao",
    "fornecedor_licenciamento",
    "fornecedor_construcao",
    "acionamento",
)


def _gravar_etapas_da_planilha(
    con, site_id: int, etapa_cols: dict[int, tuple[str, str]], ws, r: int
) -> None:
    """Substitui etapas do site pelos valores da linha (N/A permanece texto)."""
    por_etapa: dict[str, dict[str, str | None]] = {}
    for c, (chave_et, campo) in etapa_cols.items():
        bucket = por_etapa.setdefault(chave_et, {"planejado": None, "real": None})
        bucket[campo] = _txt_etapa(_cell(ws, r, c))
    con.execute("DELETE FROM etapas WHERE site_id=?", (site_id,))
    for chave_et, vals in por_etapa.items():
        plan = vals.get("planejado")
        real = vals.get("real")
        if chave_et in ETAPAS_SO_REAL:
            plan = None
        if plan is None and real is None:
            continue
        con.execute(
            """
            INSERT INTO etapas (site_id, chave, planejado, real)
            VALUES (?, ?, ?, ?)
            """,
            (site_id, chave_et, plan, real),
        )


def importar_relatorio_tim(path: Path, *, semana: str | None = None) -> dict[str, Any]:
    """Relatório TIM: UPDATE pelo END_ID (mesmo id). ULC títulos novos; B2C aliases."""
    init_db()
    wb = load_workbook(path, data_only=True)
    criados = 0
    atualizados = 0
    ignorados = 0
    pulados_projeto = 0
    oficiais = {p.casefold() for p in PROJETOS_OFICIAIS}
    ends_planilha: set[str] = set()
    ids_antes: dict[str, int] = {}

    with connect() as con:
        for row in con.execute("SELECT id, end_id_vortech FROM sites"):
            ids_antes[(row["end_id_vortech"] or "").strip().casefold()] = int(row["id"])

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            cab = _localizar_cabecalho_tabela_geral(ws)
            if not cab:
                continue
            _row_grupo, row_campo = cab
            cadastro_cols, etapa_cols = _mapear_colunas_por_cabecalho(ws, row_campo)
            if "end_id_vortech" not in cadastro_cols.values():
                continue
            col_end = next(c for c, k in cadastro_cols.items() if k == "end_id_vortech")
            projeto_aba = _projeto_default_aba(sheet_name)

            for r in range(row_campo + 1, (ws.max_row or 0) + 1):
                end_v = _txt(_cell(ws, r, col_end))
                if not end_v:
                    amostra = [
                        _cell(ws, r, c)
                        for c in list(cadastro_cols)[:5] + list(etapa_cols)[:3]
                    ]
                    if all(v is None or str(v).strip() == "" for v in amostra):
                        continue
                    ignorados += 1
                    continue

                campos: dict[str, Any] = {"end_id_vortech": end_v}
                for c, chave in cadastro_cols.items():
                    if chave in ("end_id_vortech", "index_site"):
                        continue
                    campos[chave] = _valor_cadastro(chave, _cell(ws, r, c))

                if not (campos.get("projeto") or "").strip():
                    campos["projeto"] = projeto_aba
                else:
                    campos["projeto"] = _normalizar_projeto(
                        campos.get("projeto"), projeto_aba
                    )
                if (campos.get("projeto") or "").strip().casefold() not in oficiais:
                    pulados_projeto += 1
                    continue

                ends_planilha.add(end_v)
                conc, med = aplicar_separacao_energia(
                    campos.get("concessionaria_energia"),
                    campos.get("numero_medidor"),
                )
                campos["concessionaria_energia"] = conc
                campos["numero_medidor"] = med
                for chave in CAMPOS_ZERAR_RELATORIO_TIM:
                    campos[chave] = None
                campos["cancelado"] = _status_indica_cancelado(campos.get("status_geral"))

                existing = con.execute(
                    """
                    SELECT id FROM sites WHERE end_id_vortech=? COLLATE NOCASE
                    """,
                    (end_v,),
                ).fetchone()

                if existing:
                    site_id = int(existing["id"])
                    update_keys = [
                        k
                        for k in campos
                        if k != "end_id_vortech"
                        and (
                            k in CAMPOS_CADASTRO
                            or k in CAMPOS_ZERAR_RELATORIO_TIM
                            or k
                            in (
                                "projeto",
                                "status_geral",
                                "status_detalhado",
                                "observacao",
                                "cancelado",
                            )
                        )
                    ]
                    if update_keys:
                        sets = ", ".join(f"{k}=?" for k in update_keys)
                        vals = [campos[k] for k in update_keys]
                        vals.append(site_id)
                        con.execute(
                            f"UPDATE sites SET {sets}, atualizado_em=datetime('now','localtime') WHERE id=?",
                            vals,
                        )
                    atualizados += 1
                else:
                    cols = ", ".join(campos.keys())
                    qs = ", ".join("?" for _ in campos)
                    cur = con.execute(
                        f"INSERT INTO sites ({cols}) VALUES ({qs})",
                        list(campos.values()),
                    )
                    site_id = int(cur.lastrowid)
                    criados += 1

                _gravar_etapas_da_planilha(con, site_id, etapa_cols, ws, r)

        aplicar_index_sites_oficial(con)
        ends_cf = {e.casefold() for e in ends_planilha}
        nao_na_planilha = [
            {
                "id": int(r["id"]),
                "end_id_vortech": r["end_id_vortech"],
                "projeto": r["projeto"],
            }
            for r in con.execute(
                "SELECT id, end_id_vortech, projeto FROM sites ORDER BY end_id_vortech"
            )
            if (r["end_id_vortech"] or "").strip().casefold() not in ends_cf
        ]
        ids_depois = {
            (r["end_id_vortech"] or "").strip().casefold(): int(r["id"])
            for r in con.execute("SELECT id, end_id_vortech FROM sites")
        }
        ids_preservados = sum(
            1
            for k, sid in ids_antes.items()
            if k in ends_cf and ids_depois.get(k) == sid
        )
        total = criados + atualizados
        con.execute(
            "INSERT INTO imports (arquivo, semana, total_sites) VALUES (?, ?, ?)",
            (path.name, semana or "relatorio-tim", total),
        )

    return {
        "ok": True,
        "modo": "relatorio_tim",
        "total": total,
        "criados": criados,
        "atualizados": atualizados,
        "ignorados": ignorados,
        "pulados_projeto": pulados_projeto,
        "ids_preservados": ids_preservados,
        "nao_na_planilha": nao_na_planilha,
        "arquivo": path.name,
    }


def importar(
    path: Path, *, semana: str | None = None, forcar: str | None = None
) -> dict[str, Any]:
    """
    Detecta o layout. Preferência: Tabela geral.
    forcar: 'tabela_geral' | 'cronograma_tim' | 'relatorio_tim' | None (auto).
    """
    init_db()
    path = Path(path)
    if forcar == "cronograma_tim":
        return importar_cronograma_tim(path, semana=semana)
    if forcar == "tabela_geral":
        return importar_tabela_geral(path, semana=semana)
    if forcar == "relatorio_tim":
        return importar_relatorio_tim(path, semana=semana)

    wb = load_workbook(path, data_only=True, read_only=True)
    try:
        nomes = list(wb.sheetnames)
        eh_tim = _parece_cronograma_tim(wb)
        eh_tg = _parece_tabela_geral(wb)
        eh_rt = _parece_relatorio_tim(wb)
    finally:
        wb.close()

    # Aba oficial "Tabela geral" tem prioridade; senão TIM legado; senão layout TG.
    if "Tabela geral" in nomes:
        return importar_tabela_geral(path, semana=semana)
    if eh_tim and not eh_tg:
        return importar_cronograma_tim(path, semana=semana)
    if eh_tg:
        return importar_tabela_geral(path, semana=semana)
    if eh_rt:
        return importar_relatorio_tim(path, semana=semana)
    if eh_tim:
        return importar_cronograma_tim(path, semana=semana)
    raise ValueError(
        "Formato não reconhecido. Use o Excel da Tabela geral "
        "(Relatórios → Tabela geral), o Relatório TIM ou o cronograma TIM legado."
    )


def importar_seed_se_vazio() -> dict[str, Any] | None:
    init_db()
    with connect() as con:
        n = con.execute("SELECT COUNT(*) FROM sites").fetchone()[0]
    if n:
        return None
    seed = (
        Path(__file__).resolve().parent
        / "data"
        / "imports"
        / "CRONOGRAMA TIM X VORTECH WEEK 44.xlsx"
    )
    if not seed.is_file():
        return None
    return importar_cronograma_tim(seed, semana="W44")


if __name__ == "__main__":
    import sys

    p = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if not p:
        r = importar_seed_se_vazio()
        print(r or "já há sites na base")
    else:
        print(importar(p))
