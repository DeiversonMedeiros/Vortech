# -*- coding: utf-8 -*-
"""Relatório Tabela geral — cadastro + etapas (previsto/real), inclusive CANCELADO."""
from __future__ import annotations

import io
import re
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor, TwoCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.views import Selection
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as RLImage,
    LongTable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

import banco
from datas import iso_para_br, parse_data

ROOT = Path(__file__).resolve().parent
LOGO = ROOT / "static" / "logo-vortech.png"
SAIDA = ROOT / "saida" / "relatorios"


def gravar_copia_relatorio(nome: str, dados: bytes) -> None:
    """Guarda uma cópia. O download usa os bytes que já estão na memória.

    Na pasta de rede, saida\\relatorios é só leitura/execução para os
    colaboradores (Windows errno 13). Quem não grava lá usa a pasta Temp
    do próprio Windows. Quem já grava em saida continua gravando lá.
    Se as duas pastas falharem, o download segue mesmo assim.
    """
    reserva = Path(tempfile.gettempdir()) / "Vortech-Sites" / "relatorios"
    for pasta in (SAIDA, reserva):
        try:
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / nome).write_bytes(dados)
            return
        except OSError:
            continue
    print(
        "O relatório vai para o navegador. A cópia em disco não foi gravada.",
        flush=True,
    )


# Ordem oficial no início da grade (Visão geral + Tabela geral).
# INDEX = número fixo gravado (sites.index_site), não a posição da linha.
_IDS_CADASTRO_INICIO: tuple[str, ...] = (
    "index_site",
    "end_id_vortech",
    "id_tim",
    "end_id_tim",
)

# Ordem da ficha Cadastro (INDEX + IDs no início; demais = campos do formulário).
CAMPOS_CADASTRO_REL: list[tuple[str, str]] = [
    ("index_site", "INDEX"),
    ("end_id_vortech", "END_ID Vortech"),
    ("id_tim", "ID TIM"),
    ("end_id_tim", "END_ID TIM"),
    ("projeto", "Projeto"),
    ("uf", "UF"),
    ("municipio", "Município"),
    ("lat", "LAT"),
    ("long", "LONG"),
    ("oc", "OC"),
    ("altura_ev", "Altura (EV)"),
    ("rf_azimute", "RF (azimute)"),
    ("tx", "TX"),
    # Mesmo campo da Base de Dados (SITES_COLS.status_geral), logo após TX.
    # Não confundir com status_licenciamento (rótulo: Licenciamento / Status Geral, depois do CUOS).
    ("status_geral", "Status Geral"),
    ("status_detalhado", "Status\nDetalhado"),
    ("atendimento", "Atendimento"),
    # Campo SQL focal: uma coluna, duas linhas na mesma célula (Alt+Enter).
    # Campo SQL regional: outra coluna, rótulo "Regional" (região geográfica).
    ("focal", "Ponto Focal\nRegional"),
    ("regional", "Regional"),
    ("lote", "Lote"),
    ("prioridade", "Prioridade"),
    # Uma coluna só; quebra Alt+Enter (não é par Previsto/Real).
    ("candidato_aprovado", "Candidato\nQualificado"),
    ("valor_aluguel", "Valor\nAluguel"),
    ("status_licenciamento", "Licenciamento\nStatus Geral"),
    ("concessionaria_energia", "Fornecedor de Energia"),
    ("numero_medidor", "Número Medidor"),
    ("fornecedor_aquisicao", "Fornecedor de Aquisição"),
    ("fornecedor_licenciamento", "Fornecedor de Licenciamento"),
    ("fornecedor_construcao", "Fornecedor de Construção"),
    # Campo da ficha "OBSERVAÇÃO ROLLOUT" (sites.observacao). Não há outro
    # campo de observação no cadastro. A coluna SQL continua observacao.
    ("observacao", "OBSERVAÇÃO ROLLOUT"),
]


def campos_cadastro_ordenados() -> list[tuple[str, str]]:
    """Garante END_ID Vortech → ID TIM → END_ID TIM no início, mesmo se a lista mudar."""
    por_chave = {chave: (chave, rotulo) for chave, rotulo in CAMPOS_CADASTRO_REL}
    inicio: list[tuple[str, str]] = []
    for chave in _IDS_CADASTRO_INICIO:
        item = por_chave.pop(chave, None)
        if item is not None:
            inicio.append(item)
    resto = [(k, r) for k, r in CAMPOS_CADASTRO_REL if k not in _IDS_CADASTRO_INICIO]
    return inicio + resto


# Cadastro fora do bloco inicial da Visão geral / Tabela geral:
# Licenciamento / Status Geral imediatamente depois do CUOS;
# Número Medidor e Fornecedor de Energia logo após Energia Definitiva (antes do RFI).
_CADASTRO_APOS_CUOS = "status_licenciamento"
_CADASTRO_APOS_ETAPA: dict[str, tuple[str, ...]] = {
    "cuos": ("status_licenciamento",),
    "energia_definitiva": ("numero_medidor", "concessionaria_energia"),
}
_CADASTRO_FORA_INICIO: frozenset[str] = frozenset(
    chave for chaves in _CADASTRO_APOS_ETAPA.values() for chave in chaves
)


def _rotulo_cadastro(chave: str) -> str:
    return next((rotulo for k, rotulo in CAMPOS_CADASTRO_REL if k == chave), chave)


def campos_cadastro_bloco_inicial() -> list[tuple[str, str]]:
    """Cadastro no início da grade, sem os campos que entram no meio das etapas."""
    return [
        (chave, rotulo)
        for chave, rotulo in campos_cadastro_ordenados()
        if chave not in _CADASTRO_FORA_INICIO
    ]


def _linhas_cab(rotulo: str) -> list[str]:
    fn = getattr(banco, "linhas_rotulo_cab", None)
    if fn:
        return fn(rotulo)
    return [p.strip() for p in str(rotulo or "").splitlines() if p.strip()]


def _coluna_cadastro_simples(chave: str) -> dict[str, Any] | None:
    if chave not in {k for k, _r in CAMPOS_CADASTRO_REL}:
        return None
    rotulo = _rotulo_cadastro(chave)
    linhas = _linhas_cab(rotulo)
    return {
        "id": chave,
        "grupo": rotulo,
        "rotulo": rotulo,
        "linhas": linhas,
        "tipo": "cadastro",
        "chave": chave,
        "so_real": True,
        "cabecalho_simples": True,
    }

_VERDE = "004D33"
_VERDE_CLARO = "E8F2EC"
_FONTE = Font(name="Calibri", size=10, color="000000")
_FONTE_CAB = Font(name="Calibri", size=9, bold=True, color="FFFFFF")
_FONTE_TIT = Font(name="Calibri", size=16, bold=True, color="FFFFFF")
_FONTE_SUB = Font(name="Calibri", size=11, color="FFFFFF")
# Linha SUBTOTAL acima do cabeçalho: pequena, preta, não compete com o verde.
_FONTE_SUBTOTAL = Font(name="Calibri", size=8, color="222222")
_FILL_SUBTOTAL = PatternFill("solid", fgColor="ECECEC")
_ALINH_SUBTOTAL = Alignment(horizontal="center", vertical="center", wrap_text=False)
# Corpo: uma linha, centro H+V — larguras cobrem o texto (sem wrap esmagado).
_ALINH = Alignment(horizontal="center", vertical="center", wrap_text=False)
_ALINH_CAB = Alignment(horizontal="center", vertical="center", wrap_text=True)
_ALINH_ESQ = Alignment(horizontal="left", vertical="center", wrap_text=False)
_BORDA = Border(
    left=Side(style="thin", color="C9D4CB"),
    right=Side(style="thin", color="C9D4CB"),
    top=Side(style="thin", color="C9D4CB"),
    bottom=Side(style="thin", color="C9D4CB"),
)
_FILL_CAB = PatternFill("solid", fgColor=_VERDE)
_FILL_FAIXA = PatternFill("solid", fgColor=_VERDE)
_FILL_ZEBRA = PatternFill("solid", fgColor=_VERDE_CLARO)
_FILL_BRANCO = PatternFill("solid", fgColor="FFFFFF")
_FILL_CANCELADO = PatternFill("solid", fgColor="F3F3F3")
_FILL_CANCELADO_ZEBRA = PatternFill("solid", fgColor="ECECEC")
# Mesmo fundo vermelho clarinho dos alertas da UI (--atrasado / #fff0f0).
_COR_ATRASADO = "FFF0F0"
_FILL_ATRASADO = PatternFill("solid", fgColor=_COR_ATRASADO)
# Faixa: logo só em A1 (fundo branco); título a partir de B no verde (sem subtítulo).
_FAIXA_TITULO_COL = 2
_FAIXA_COLUNA_A_LARGURA = 30
# Medidas do xlsx ajustado pelo usuário (aba ULTRA LOW COST, 20261110-0941).
# OneCell A1: logo maior e centralizado. Replicar em TODA aba com faixa.
_LOGO_COL_OFF_EMU = 215900
_LOGO_ROW_OFF_EMU = 19050
_LOGO_CX_EMU = 1479550
_LOGO_CY_EMU = 615950
_LOGO_LARGURA_PX = 155
_LOGO_ALTURA_PX = 65


def _fixar_coluna_logo(ws) -> None:
    """Coluna A fica em 30 para o logo caber no branco, sem invadir B."""
    ws.column_dimensions["A"].width = _FAIXA_COLUNA_A_LARGURA


def _colocar_logo_excel(ws) -> None:
    """Logo oficial da topbar (static/logo-vortech.png) só em A1, sobre fundo branco.

    A imagem fica na camada de desenho, na frente das bordas da célula.
    A seleção de abertura não fica em A1: o Excel pinta o cursor por cima
    da imagem, e a borda de baixo de A1 cortava a logo no meio.
    """
    if not LOGO.is_file():
        return
    imagem = XLImage(str(LOGO))
    if not imagem.height:
        return
    imagem.width = _LOGO_LARGURA_PX
    imagem.height = _LOGO_ALTURA_PX
    imagem.anchor = OneCellAnchor(
        _from=AnchorMarker(
            col=0,
            colOff=_LOGO_COL_OFF_EMU,
            row=0,
            rowOff=_LOGO_ROW_OFF_EMU,
        ),
        ext=XDRPositiveSize2D(cx=_LOGO_CX_EMU, cy=_LOGO_CY_EMU),
    )
    ws.add_image(imagem)


def _vincular_logo_a1_a2(ws) -> None:
    """Ancora a logo dentro de A1:A2 com TwoCellAnchor (Mover e dimensionar com células)."""
    imagens = getattr(ws, "_images", None) or []
    if not imagens:
        return
    emu_px = 9525
    img = imagens[-1]
    img.anchor = TwoCellAnchor(
        editAs="twoCell",
        _from=AnchorMarker(col=0, colOff=5 * emu_px, row=0, rowOff=4 * emu_px),
        to=AnchorMarker(col=1, colOff=0, row=2, rowOff=0),
    )


def _pintar_faixa_titulo(
    ws,
    total_cols: int,
    titulo: str,
    subtitulo: str = "",
    *,
    subtitulo_como_titulo: bool = False,
) -> None:
    """A1/A2 brancos + logo em A1; título em B na faixa verde.

    Sem subtítulo (padrão): B1:B2 mesclados só com o título — a 2ª linha da
    faixa fica para o logo caber, sem texto de 'gerado em' / N site(s).
    """
    last = max(int(total_cols or 1), _FAIXA_TITULO_COL)
    tem_sub = bool((subtitulo or "").strip())
    for r in (1, 2):
        cell_a = ws.cell(r, 1)
        cell_a.value = None
        cell_a.fill = _FILL_BRANCO
        cell_a.border = Border()
        cell_a.alignment = Alignment(horizontal="center", vertical="center")
        for c in range(_FAIXA_TITULO_COL, last + 1):
            cell = ws.cell(r, c)
            cell.fill = _FILL_FAIXA
            cell.border = Border()
            cell.alignment = _ALINH_ESQ
    ws.merge_cells(
        start_row=1,
        start_column=_FAIXA_TITULO_COL,
        end_row=1 if tem_sub else 2,
        end_column=last,
    )
    c1 = ws.cell(1, _FAIXA_TITULO_COL, titulo)
    c1.font = _FONTE_TIT
    c1.fill = _FILL_FAIXA
    c1.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    if tem_sub:
        ws.merge_cells(
            start_row=2,
            start_column=_FAIXA_TITULO_COL,
            end_row=2,
            end_column=last,
        )
        c2 = ws.cell(2, _FAIXA_TITULO_COL, subtitulo.strip())
        c2.font = _FONTE_TIT if subtitulo_como_titulo else _FONTE_SUB
        c2.fill = _FILL_FAIXA
        c2.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 36
    ws.row_dimensions[2].height = 32 if tem_sub and subtitulo_como_titulo else 20
    # Só a coluna da logo: uma célula, sem a divisão da linha 1/2 no meio do desenho.
    # A faixa verde (a partir de B), o cabeçalho e os dados ficam como estão.
    ws.merge_cells(start_row=1, start_column=1, end_row=2, end_column=1)
    logo_cell = ws.cell(1, 1)
    logo_cell.value = None
    logo_cell.fill = _FILL_BRANCO
    logo_cell.border = Border()
    logo_cell.alignment = Alignment(horizontal="center", vertical="center")
    _fixar_coluna_logo(ws)
    _colocar_logo_excel(ws)


def _faixa_pdf(
    titulo: str,
    subtitulo: str,
    page_w: float,
    estilos: dict,
    *,
    subtitulo_como_titulo: bool = False,
) -> Table:
    """Mesma faixa verde do Excel: logo à esquerda, título à direita."""
    verde = colors.HexColor("#004D33")
    estilo_tit = ParagraphStyle(
        "faixa_tit",
        parent=estilos["titulo"],
        textColor=colors.white,
        fontSize=12,
        leading=15,
        spaceAfter=1 * mm,
        alignment=TA_LEFT,
    )
    estilo_sub = ParagraphStyle(
        "faixa_sub",
        parent=estilos["sub"],
        textColor=colors.HexColor("#E8F2EC"),
        fontSize=8,
        leading=10,
        spaceAfter=0,
        alignment=TA_LEFT,
    )
    textos = [_p(titulo, estilo_tit)]
    if (subtitulo or "").strip():
        textos.append(
            _p(
                subtitulo.strip(),
                estilo_tit if subtitulo_como_titulo else estilo_sub,
            )
        )
    pad = 2.5 * mm
    if LOGO.is_file():
        from PIL import Image as PILImage

        with PILImage.open(LOGO) as imagem:
            iw, ih = imagem.size
        if iw and ih:
            # Excel: 48px → 65px (~1,35×). PDF na mesma proporção, sem tamanho nativo.
            h = 15 * mm
            w = h * (float(iw) / float(ih))
            logo = RLImage(str(LOGO), width=w, height=h)
            col_logo = w + pad * 2
            tbl = Table(
                [[logo, textos]],
                colWidths=[col_logo, max(page_w - col_logo, 40 * mm)],
            )
            tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (0, 0), colors.white),
                        ("BACKGROUND", (1, 0), (1, 0), verde),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("LEFTPADDING", (0, 0), (0, 0), pad),
                        ("RIGHTPADDING", (0, 0), (0, 0), pad),
                        ("LEFTPADDING", (1, 0), (1, 0), 3 * mm),
                        ("RIGHTPADDING", (1, 0), (1, 0), 3 * mm),
                        ("TOPPADDING", (0, 0), (-1, -1), 2.5 * mm),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5 * mm),
                    ]
                )
            )
            return tbl
    tbl = Table([[textos]], colWidths=[page_w])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), verde),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4 * mm),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm),
                ("TOPPADDING", (0, 0), (-1, -1), 3 * mm),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3 * mm),
            ]
        )
    )
    return tbl


def etapa_atrasada(
    etapa: dict[str, Any] | None,
    *,
    hoje: str | None = None,
    so_real: bool = False,
    chave: str | None = None,
) -> bool:
    """Atrasada = Previsto vencido (antes de hoje) e Real vazio.

    so_real e Enviada/Assinada (RCU, NTP, NDD) nunca atrasam.
    """
    return banco.etapa_atrasada(etapa, hoje=hoje, so_real=so_real, chave=chave)


def celula_etapa_atrasada(
    site: dict[str, Any],
    col: dict[str, Any] | None,
    *,
    hoje: str | None = None,
) -> bool:
    """True se a coluna for de etapa atrasada (Previsto e o par Real vazio)."""
    if not col or col.get("tipo") != "etapa":
        return False
    chave = str(col.get("chave") or "")
    envio = getattr(banco, "ETAPAS_ENVIO_ASSINATURA", set())
    if col.get("envio_assinatura") or chave in envio:
        return False
    por = {e["chave"]: e for e in site.get("etapas") or []}
    et = dict(por.get(chave) or {})
    et.setdefault("chave", chave)
    so = bool(col.get("so_real")) or chave in getattr(banco, "ETAPAS_SO_REAL", set())
    return etapa_atrasada(et, hoje=hoje, so_real=so, chave=chave)


_FILL_HABITE_SE = PatternFill("solid", fgColor="DBEAFE")


def site_cancelado(site: dict[str, Any]) -> bool:
    if int(site.get("cancelado") or 0) == 1:
        return True
    st = str(site.get("status_geral") or "").strip().upper()
    return st == "CANCELADO" or st.startswith("CANCELAD")


def site_tem_habite_se(site: dict[str, Any]) -> bool:
    """True apenas se o site não for CANCELADO e possuir data válida em Habite-se."""
    if site_cancelado(site):
        return False
    for et in site.get("etapas") or []:
        if str(et.get("chave") or "") == "habite_se":
            return parse_data(et.get("real")) is not None
    return False


def _fill_corpo(
    *,
    atrasada: bool,
    zebra: bool,
    cancelado: bool = False,
    habite_se: bool = False,
) -> PatternFill | None:
    if cancelado:
        return _FILL_CANCELADO_ZEBRA if zebra else _FILL_CANCELADO
    if habite_se:
        return _FILL_HABITE_SE
    if atrasada:
        return _FILL_ATRASADO
    if zebra:
        return _FILL_ZEBRA
    return None

# Larguras mínimas por campo de cadastro (Excel “character width”).
_LARGURA_CAD: dict[str, float] = {
    "index_site": 8,
    "end_id_vortech": 14,
    "projeto": 22,
    "uf": 5,
    "municipio": 24,
    "lat": 12,
    "long": 12,
    "regional": 10,
    "id_tim": 12,
    "end_id_tim": 14,
    "oc": 10,
    "altura_ev": 11,
    "rf_azimute": 14,
    "tx": 10,
    "status_geral": 14,
    "status_detalhado": 18,
    "atendimento": 18,
    "lote": 26,
    "prioridade": 10,
    "cand_sarf": 12,
    "candidato_aprovado": 14,
    "valor_aluguel": 14,
    "status_licenciamento": 32,
    "focal": 14,
    "concessionaria_energia": 22,
    "numero_medidor": 16,
    "fornecedor_aquisicao": 20,
    "fornecedor_licenciamento": 22,
    "fornecedor_construcao": 20,
    "observacao": 36,
}


def content_disposition(nome: str) -> str:
    limpo = str(nome or "relatorio").replace('"', "").replace("\r", "").replace("\n", "")
    return f'attachment; filename="{limpo}"; filename*=UTF-8\'\'{quote(limpo)}'


def _parse_aluguel(valor: Any) -> float | None:
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    s = str(valor).strip()
    if not s:
        return None
    s = s.replace("R$", "").replace("r$", "").replace("\xa0", " ").strip()
    s = re.sub(r"[^\d,.\-]", "", s)
    if not s or s in {".", ",", "-", "-.", "-,"}:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def formatar_moeda_br(valor: Any) -> str:
    n = _parse_aluguel(valor)
    if n is None:
        bruto = str(valor or "").strip()
        return bruto
    return f"R$ {n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _celula_cadastro(site: dict[str, Any], chave: str) -> str:
    if chave == "index_site":
        return banco.exibir_index_site(site.get(chave))
    if chave == "valor_aluguel":
        return formatar_moeda_br(site.get(chave))
    if chave == "altura_ev":
        v = site.get(chave)
        if v is None or v == "":
            return ""
        try:
            return str(float(v)).replace(".", ",")
        except (TypeError, ValueError):
            return str(v)
    if chave == "numero_medidor":
        return banco.exibir_numero_medidor(site.get(chave))
    if chave == "concessionaria_energia":
        return banco.exibir_concessionaria(site.get(chave))
    if chave in {
        "mobilizacao_previsto",
        "mobilizacao_real",
        "estrutura_vertical_previsto",
        "estrutura_vertical_real",
    }:
        return iso_para_br(site.get(chave) or "")
    v = site.get(chave)
    return "" if v is None else str(v)


def _valor_excel_cadastro(site: dict[str, Any], chave: str) -> Any:
    """Valores tipados para Excel (OC/altura numéricos quando possível)."""
    if chave == "index_site":
        v = site.get(chave)
        if v is None or v == "":
            return None
        try:
            return int(v)
        except (TypeError, ValueError):
            return None
    if chave == "valor_aluguel":
        return formatar_moeda_br(site.get(chave))
    if chave == "altura_ev":
        v = site.get(chave)
        if v is None or v == "":
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return str(v)
    if chave == "oc":
        v = site.get(chave)
        if v is None or v == "":
            return None
        if isinstance(v, (int, float)):
            return int(v) if float(v) == int(v) else float(v)
        s = str(v).strip().replace(".", "").replace(",", "")
        if s.isdigit():
            return int(s)
        return str(v)
    if chave == "numero_medidor":
        return banco.exibir_numero_medidor(site.get(chave)) or None
    if chave == "concessionaria_energia":
        return banco.exibir_concessionaria(site.get(chave)) or None
    if chave in {
        "mobilizacao_previsto",
        "mobilizacao_real",
        "estrutura_vertical_previsto",
        "estrutura_vertical_real",
    }:
        bruto = site.get(chave)
        if bruto is None or str(bruto).strip() == "":
            return None
        dt = parse_data(bruto)
        return dt if dt is not None else str(bruto)
    v = site.get(chave)
    return None if v is None else str(v)


def _colunas_etapas() -> list[tuple[str, str, str]]:
    """(chave, rótulo_oficial, campo) das etapas oficiais."""
    out: list[tuple[str, str, str]] = []
    so_real = getattr(banco, "ETAPAS_SO_REAL", set())
    rotulo_fn = getattr(banco, "rotulo_campo_etapa", None)
    for chave, nome in banco.ETAPAS_KEYS:
        if chave in so_real:
            rotulo = rotulo_fn(chave, "real", nome=nome) if rotulo_fn else nome
            out.append((chave, rotulo, "real"))
        else:
            plan = (
                rotulo_fn(chave, "planejado", nome=nome)
                if rotulo_fn
                else f"{nome}\nPrevisto"
            )
            real = (
                rotulo_fn(chave, "real", nome=nome) if rotulo_fn else f"{nome}\nReal"
            )
            out.append((chave, plan, "planejado"))
            out.append((chave, real, "real"))
    return out


def _n_cols_etapas() -> int:
    return len(_colunas_etapas())


def carregar_linhas(
    *, incluir_cancelados: bool = False, clientes: set[str] | None = None
) -> list[dict[str, Any]]:
    """Sites para relatório/cockpit (só ativos) ou VG (inclui CANCELADO)."""
    sites = list(banco.listar_sites(clientes=clientes))
    if not incluir_cancelados:
        sites = [s for s in sites if not int(s.get("cancelado") or 0)]
    sites = banco.ordenar_sites_por_index(sites)
    with banco.connect(leitura=True) as con:
        mapa = banco.etapas_por_sites(con, [int(s["id"]) for s in sites])
    for site in sites:
        site["etapas"] = mapa.get(int(site["id"]), [])
    return sites


def colunas_grade() -> list[dict[str, Any]]:
    """Metadados das colunas na mesma ordem do Excel (cadastro + etapas oficiais)."""
    cols: list[dict[str, Any]] = []
    for chave, rotulo in campos_cadastro_bloco_inicial():
        linhas = _linhas_cab(rotulo)
        cols.append(
            {
                "id": chave,
                "grupo": rotulo,
                "rotulo": rotulo,
                "linhas": linhas,
                "tipo": "cadastro",
                "chave": chave,
                "so_real": True,
                "cabecalho_simples": True,
            }
        )
    so_real = getattr(banco, "ETAPAS_SO_REAL", set())
    for chave, rotulo_oficial, campo in _colunas_etapas():
        so = chave in so_real
        linhas = _linhas_cab(rotulo_oficial)
        rotulo_limpo = "\n".join(linhas) if linhas else rotulo_oficial
        cols.append(
            {
                "id": f"{chave}__{campo}",
                "grupo": rotulo_limpo,
                "rotulo": rotulo_limpo,
                "linhas": linhas,
                "tipo": "etapa",
                "chave": chave,
                "campo": campo,
                "so_real": so,
                "envio_assinatura": chave in getattr(
                    banco, "ETAPAS_ENVIO_ASSINATURA", set()
                ),
                "cabecalho_simples": True,
            }
        )
        extras = _CADASTRO_APOS_ETAPA.get(chave) or ()
        # Só depois da última subcoluna da etapa (Real). Senão Medidor/Fornecedor
        # entram no meio do Previsto/Real e ainda duplicam.
        if extras and (so or campo == "real"):
            for extra_chave in extras:
                extra = _coluna_cadastro_simples(extra_chave)
                if extra is not None:
                    cols.append(extra)
        if chave == "ndd" and campo == "real":
            for extra in _colunas_mobilizacao():
                cols.append(extra)
        if chave == "inicio_obra" and campo == "real":
            for extra in _colunas_estrutura_vertical():
                cols.append(extra)
    return cols


def _colunas_par_data(pares: tuple[tuple[str, str], ...]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for chave, rotulo in pares:
        linhas = _linhas_cab(rotulo)
        out.append(
            {
                "id": chave,
                "grupo": rotulo,
                "rotulo": rotulo,
                "linhas": linhas,
                "tipo": "cadastro",
                "chave": chave,
                "so_real": True,
                "cabecalho_simples": True,
            }
        )
    return out


def _colunas_mobilizacao() -> list[dict[str, Any]]:
    """Datas do cronograma, logo após NDD Assinada. Não entram no Relatório TIM."""
    return _colunas_par_data(
        (
            ("mobilizacao_previsto", "Mobilização\nPrevisto"),
            ("mobilizacao_real", "Mobilização\nReal"),
        )
    )


def _colunas_estrutura_vertical() -> list[dict[str, Any]]:
    """Datas logo após Início de obra Real. Três linhas no mesmo cabeçalho."""
    return _colunas_par_data(
        (
            ("estrutura_vertical_previsto", "Estrutura\nVertical\nPrevisto"),
            ("estrutura_vertical_real", "Estrutura\nVertical\nReal"),
        )
    )


def _celulas_linha(site: dict[str, Any], cols: list[dict[str, Any]]) -> list[str]:
    por_chave = {e["chave"]: e for e in site.get("etapas") or []}
    out: list[str] = []
    for col in cols:
        if col["tipo"] == "cadastro":
            out.append(_celula_cadastro(site, col["chave"]))
            continue
        etapa = por_chave.get(col["chave"]) or {}
        out.append(iso_para_br(etapa.get(col["campo"]) or ""))
    return out


def montar_grade(linhas: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Fonte única WEB/relatório: colunas + linhas (texto) da Tabela geral."""
    sites = (
        linhas if linhas is not None else carregar_linhas(incluir_cancelados=True)
    )
    cols = colunas_grade()
    rows = [
        {
            "id": site.get("id"),
            "end_id_vortech": site.get("end_id_vortech") or "",
            "projeto": site.get("projeto") or "",
            "cancelado": int(site.get("cancelado") or 0),
            "celulas": _celulas_linha(site, cols),
        }
        for site in sites
    ]
    oficiais = list(getattr(banco, "PROJETOS_OFICIAIS", (
        "ULTRA LOW COST",
        "B2C REMANEJAMENTO",
    )))
    projetos = oficiais
    return {
        "colunas": cols,
        "linhas": rows,
        "projetos": projetos,
        "total": len(rows),
        "gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
    }


def _semana_iso(quando: date | None = None) -> str:
    """Semana ISO da geração, dois dígitos: W46."""
    dia = quando or date.today()
    return f"W{int(dia.isocalendar().week):02d}"


def _nome_base(quando: date | None = None) -> str:
    return f"VORTECH_SITES_Base_de_Dados_Completa_{_semana_iso(quando)}"


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------


def _recortar_faixa_no_congelamento(ws, coluna_inclusiva: int) -> None:
    """A faixa do título não atravessa a última coluna congelada.

    O merge de B até a última coluna cruza o freeze e o Excel deixa de
    rolar para a direita. O verde das colunas que rolam continua, sem merge.
    A logo em A fica como está. Só a Tabela Geral chama isto.
    """
    limite = int(coluna_inclusiva)
    ultima = max(int(ws.max_column or limite), limite)
    titulo = ws.cell(1, _FAIXA_TITULO_COL).value
    pendentes = [
        mr
        for mr in list(ws.merged_cells.ranges)
        if mr.min_col >= 2 and mr.max_row <= 2 and mr.max_col > limite
    ]
    for mr in pendentes:
        ws.unmerge_cells(
            start_row=mr.min_row,
            start_column=mr.min_col,
            end_row=mr.max_row,
            end_column=mr.max_col,
        )
    for r in (1, 2):
        for c in range(_FAIXA_TITULO_COL, ultima + 1):
            cell = ws.cell(r, c)
            cell.value = None
            cell.fill = _FILL_FAIXA
            cell.border = Border()
            cell.alignment = _ALINH_ESQ
    if limite >= _FAIXA_TITULO_COL:
        ws.merge_cells(
            start_row=1,
            start_column=_FAIXA_TITULO_COL,
            end_row=2,
            end_column=limite,
        )
    c1 = ws.cell(1, _FAIXA_TITULO_COL, titulo)
    c1.font = _FONTE_TIT
    c1.fill = _FILL_FAIXA
    c1.alignment = Alignment(horizontal="left", vertical="center", indent=1)


def _coluna_apos_chave(cols: list[dict[str, Any]], chave: str) -> int:
    """Índice 1-based da coluna imediatamente à direita de `chave`."""
    for i, col in enumerate(cols, start=1):
        if str(col.get("chave") or "") == chave:
            return i + 1
    raise ValueError(f"Coluna {chave} não encontrada.")


def _coluna_apos_regional(cols: list[dict[str, Any]]) -> int:
    """Índice 1-based da coluna imediatamente à direita de Regional."""
    return _coluna_apos_chave(cols, "regional")


def _cursor_fora_da_logo(ws, celula_dados: str | None = None) -> None:
    """Janela abre em A1. O cursor não desenha a seleção por cima da logo.

    O Excel pinta a borda da célula ativa na frente da imagem. A logo ocupa
    A1 e A2, então o cursor de abertura fica em B1 (linha 1, ao lado da logo).
    """
    view = ws.sheet_view
    view.topLeftCell = "A1"
    view.showGridLines = False
    selecoes = [Selection(pane="topLeft", activeCell="B1", sqref="B1")]
    pane = view.pane
    if pane is not None:
        pane.activePane = "topLeft"
        if celula_dados:
            selecoes.append(
                Selection(
                    pane="bottomRight",
                    activeCell=celula_dados,
                    sqref=celula_dados,
                )
            )
    else:
        selecoes = [Selection(activeCell="B1", sqref="B1")]
    view.selection = selecoes


def _congelar_ate_regional(
    ws,
    cols: list[dict[str, Any]],
    linha_dados: int,
    chave: str = "regional",
) -> str:
    """Fixa o bloco de cima e as colunas até `chave` inclusive.

    A célula de freeze é a primeira que ainda rola: à direita dessa coluna,
    na primeira linha de dados. Não congela a planilha inteira.
    TIM e Cronograma seguem em Regional (padrão). A Tabela Geral pede Município.
    """
    coluna = _coluna_apos_chave(cols, chave)
    if coluna > max(len(cols), 1):
        raise ValueError(f"Congelar até {chave} travaria todas as colunas.")
    celula = f"{get_column_letter(coluna)}{int(linha_dados)}"
    ws.freeze_panes = celula
    _cursor_fora_da_logo(ws, celula)
    return celula


def _aplicar_filtro_cabecalho(
    ws,
    row_cab: int,
    total_cols: int,
    row_ultima: int | None = None,
    *,
    cols: list[dict[str, Any]] | None = None,
    linha_dados: int | None = None,
    chave_congelar: str = "regional",
) -> None:
    """AutoFilter no cabeçalho das colunas (não na faixa de título/logo nem no SUBTOTAL)."""
    ultima = get_column_letter(max(int(total_cols or 1), 1))
    fim = max(int(row_ultima or row_cab), row_cab)
    ws.auto_filter.ref = f"A{row_cab}:{ultima}{fim}"
    if cols is not None and linha_dados is not None:
        _congelar_ate_regional(ws, cols, linha_dados, chave_congelar)
    elif not ws.freeze_panes:
        ws.freeze_panes = f"A{row_cab + 1}"
        _cursor_fora_da_logo(ws, ws.freeze_panes)


def _pintar_linha_subtotal(
    ws,
    row_sub: int,
    row_dados_ini: int,
    row_dados_fim: int,
    total_cols: int,
) -> None:
    """Faixa discreta acima do header: SUBTOTAL(103)=COUNTA só das células visíveis."""
    ini = max(int(row_dados_ini), 1)
    fim = max(int(row_dados_fim), ini)
    n_cols = max(int(total_cols or 1), 1)
    for c in range(1, n_cols + 1):
        letter = get_column_letter(c)
        cell = ws.cell(row_sub, c)
        cell.value = f"=SUBTOTAL(103,{letter}{ini}:{letter}{fim})"
        cell.font = _FONTE_SUBTOTAL
        cell.fill = _FILL_SUBTOTAL
        cell.alignment = _ALINH_SUBTOTAL
        cell.border = _BORDA
        cell.number_format = "0"
    ws.row_dimensions[row_sub].height = 16


def _pintar_cab(cell, valor=None) -> None:
    from openpyxl.cell.cell import MergedCell

    if isinstance(cell, MergedCell):
        return
    if valor is not None:
        cell.value = valor
    cell.fill = _FILL_CAB
    cell.font = _FONTE_CAB
    cell.alignment = _ALINH_CAB
    cell.border = _BORDA


def gerar_excel(linhas: list[dict[str, Any]] | None = None) -> tuple[bytes, str]:
    linhas = (
        linhas if linhas is not None else carregar_linhas(incluir_cancelados=True)
    )
    wb = Workbook()
    ws = wb.active
    ws.title = "Tabela geral"
    ws.sheet_view.showGridLines = False

    cols = colunas_grade()
    total_cols = max(len(cols), 1)
    so_real = getattr(banco, "ETAPAS_SO_REAL", set())

    _pintar_faixa_titulo(
        ws,
        total_cols,
        "Vortech Sites — Tabela geral",
    )
    col_fixa = _coluna_apos_chave(cols, "end_id_tim") - 1
    _recortar_faixa_no_congelamento(ws, col_fixa)

    # Linha 3: SUBTOTAL (contagem visível).
    # Linha 4: um cabeçalho só. 2 ou 3 linhas (Energia / Provisória / Previsto)
    # são quebra Alt+Enter na mesma célula — sem merge vertical.
    row_sub = 3
    row_cab = 4

    for excel_c, col_meta in enumerate(cols, start=1):
        nome = col_meta.get("rotulo") or col_meta.get("grupo") or ""
        _pintar_cab(ws.cell(row_cab, excel_c), nome)

    ws.row_dimensions[row_cab].height = 68

    for i, site in enumerate(linhas):
        r = row_cab + 1 + i
        zebra = i % 2 == 1
        cancelado = site_cancelado(site)
        habite_se = site_tem_habite_se(site)
        por_chave = {e["chave"]: e for e in site.get("etapas") or []}
        for c_idx, col_meta in enumerate(cols, start=1):
            if col_meta["tipo"] == "cadastro":
                chave = col_meta["chave"]
                valor = _valor_excel_cadastro(site, chave)
                cell = ws.cell(r, c_idx, valor)
                cell.font = _FONTE
                cell.alignment = (
                    Alignment(horizontal="left", vertical="center", wrap_text=True)
                    if chave == "observacao"
                    else _ALINH
                )
                cell.border = _BORDA
                if chave == "altura_ev" and isinstance(valor, (int, float)):
                    cell.number_format = "0.0"
                if chave in {
                    "mobilizacao_previsto",
                    "mobilizacao_real",
                    "estrutura_vertical_previsto",
                    "estrutura_vertical_real",
                } and isinstance(valor, datetime):
                    cell.number_format = "DD/MM/YYYY"
                fundo = _fill_corpo(
                    atrasada=False,
                    zebra=zebra,
                    cancelado=cancelado,
                    habite_se=habite_se,
                )
                if fundo is not None:
                    cell.fill = fundo
                continue
            etapa = por_chave.get(col_meta["chave"]) or {}
            bruto = etapa.get(col_meta.get("campo")) or ""
            dt = parse_data(bruto)
            valor_et: Any = dt if dt is not None else (bruto or None)
            cell = ws.cell(r, c_idx, valor_et if valor_et != "" else None)
            cell.font = _FONTE
            cell.alignment = _ALINH
            cell.border = _BORDA
            if isinstance(valor_et, datetime):
                cell.number_format = "DD/MM/YYYY"
            atrasada = False if (cancelado or habite_se) else celula_etapa_atrasada(site, col_meta)
            fundo = _fill_corpo(
                atrasada=atrasada,
                zebra=zebra,
                cancelado=cancelado,
                habite_se=habite_se,
            )
            if fundo is not None:
                cell.fill = fundo
        ws.row_dimensions[r].height = 20

    for c_idx, col_meta in enumerate(cols, start=1):
        letter = get_column_letter(c_idx)
        if col_meta["tipo"] == "cadastro":
            chave = col_meta["chave"]
            rotulo = col_meta["rotulo"]
            base = _LARGURA_CAD.get(chave, 14)
            maior = max((len(p) for p in str(rotulo or "").splitlines()), default=0)
            for site in linhas:
                txt = str(_valor_excel_cadastro(site, chave) or "")
                maior = max(maior, len(txt))
            if letter == "A":
                _fixar_coluna_logo(ws)
                continue
            if chave == "observacao":
                ws.column_dimensions[letter].width = min(48, max(base, min(maior + 2, 46)))
            else:
                ws.column_dimensions[letter].width = min(36, max(base, min(maior + 2, 32)))
            continue
        chave = col_meta["chave"]
        if chave in ("energia_provisoria", "energia_definitiva"):
            ws.column_dimensions[letter].width = 14
            continue
        sub = col_meta["rotulo"]
        campo = col_meta.get("campo")
        nome = next((n for k, n in banco.ETAPAS_KEYS if k == chave), chave)
        maior_rot = max((len(p) for p in str(sub or "").splitlines()), default=0)
        base = max(11, min(18, len(nome) // 2 + 4)) if chave in so_real else 12
        maior = max(maior_rot, len(nome) if chave in so_real else 0)
        for site in linhas:
            por = {e["chave"]: e for e in site.get("etapas") or []}
            etapa = por.get(chave) or {}
            maior = max(maior, len(str(etapa.get(campo) or "")))
        if letter == "A":
            _fixar_coluna_logo(ws)
        else:
            ws.column_dimensions[letter].width = min(36, max(base, min(maior + 2, 28)))

    _fixar_coluna_logo(ws)
    n_linhas = len(linhas)
    row_dados_ini = row_cab + 1
    row_dados_fim = row_dados_ini + n_linhas - 1 if n_linhas else row_dados_ini
    _pintar_linha_subtotal(ws, row_sub, row_dados_ini, row_dados_fim, total_cols)
    _aplicar_filtro_cabecalho(
        ws,
        row_cab,
        total_cols,
        row_dados_fim if n_linhas else row_cab,
        cols=cols,
        linha_dados=row_dados_ini,
        chave_congelar="end_id_tim",
    )
    buf = io.BytesIO()
    wb.save(buf)
    nome = f"{_nome_base()}.xlsx"
    return buf.getvalue(), nome


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


_PDF_MARGEM_LAT = 8 * mm
_PDF_MARGEM_VERT = 10 * mm
_CAB_MAX_H = 62.0
_FONT_OBS_MIN = 6.0
_FONT_OBS_MAX = 6.5
_CHAVES_LONGAS = frozenset(
    {
        "observacao",
        "status_detalhado",
        "status_licenciamento",
        "lote",
        "atendimento",
    }
)


def _pdf_area() -> tuple[float, float]:
    pw, ph = landscape(A4)
    return pw - 2 * _PDF_MARGEM_LAT, ph - 2 * _PDF_MARGEM_VERT


_CHAVES_ENERGIA = frozenset({"energia_provisoria", "energia_definitiva"})
# Cabe "Provisória"/"Definitiva" e a data dd/mm/aaaa, com um pouco de respiro.
_LARGURA_ENERGIA_PDF = 62.0


def _eh_coluna_longa(rotulo: str, chave: str | None) -> bool:
    k = (chave or "").strip().lower()
    if k in _CHAVES_ENERGIA:
        return False
    if k in _CHAVES_LONGAS:
        return True
    return "OBSERVA" in (rotulo or "").upper()


def _redistribuir_energia(larguras: list[float], keys: list[str]) -> list[float]:
    """Estreita só Energia. O espaço que sobra fica nas outras colunas da mesma tabela."""
    n = len(larguras)
    energia = [i for i in range(n) if (keys[i] if i < len(keys) else "") in _CHAVES_ENERGIA]
    if not energia:
        return larguras
    out = list(larguras)
    sobra = 0.0
    for i in energia:
        sobra += out[i] - _LARGURA_ENERGIA_PDF
        out[i] = _LARGURA_ENERGIA_PDF
    outros = [i for i in range(n) if i not in energia]
    if outros and sobra:
        extra = sobra / len(outros)
        for i in outros:
            out[i] += extra
    return out


def _larguras_pdf(
    page_w: float,
    cabecalhos: list[str],
    chaves: list[str] | None = None,
) -> list[float]:
    n = max(len(cabecalhos), 1)
    keys = list(chaves or [])
    while len(keys) < n:
        keys.append("")
    energia = [i for i in range(n) if keys[i] in _CHAVES_ENERGIA]
    long_idx = [
        i
        for i in range(n)
        if i not in energia and _eh_coluna_longa(cabecalhos[i], keys[i])
    ]
    if not long_idx and not energia:
        return [page_w / n] * n
    w_en = _LARGURA_ENERGIA_PDF
    w_long = page_w * min(0.32, 0.45 / len(long_idx)) if long_idx else 0.0
    usado = w_en * len(energia) + w_long * len(long_idx)
    rest = n - len(energia) - len(long_idx)
    if rest <= 0 or usado >= page_w:
        return _redistribuir_energia([page_w / n] * n, keys)
    w_rest = (page_w - usado) / rest
    base = [
        w_en if i in energia else (w_long if i in long_idx else w_rest)
        for i in range(n)
    ]
    return base


def _styles_pdf():
    return {
        "titulo": ParagraphStyle(
            "titulo",
            fontName="Helvetica-Bold",
            fontSize=14,
            textColor=colors.HexColor("#004D33"),
            alignment=TA_LEFT,
            spaceAfter=2 * mm,
        ),
        "sub": ParagraphStyle(
            "sub",
            fontName="Helvetica",
            fontSize=9,
            textColor=colors.HexColor("#5C5C5C"),
            alignment=TA_LEFT,
            spaceAfter=4 * mm,
        ),
        "sec": ParagraphStyle(
            "sec",
            fontName="Helvetica-Bold",
            fontSize=11,
            textColor=colors.HexColor("#004D33"),
            alignment=TA_LEFT,
            spaceBefore=3 * mm,
            spaceAfter=2 * mm,
        ),
        "cel": ParagraphStyle(
            "cel",
            fontName="Helvetica",
            fontSize=6.5,
            leading=8,
            alignment=TA_CENTER,
            spaceBefore=0,
            spaceAfter=0,
        ),
        "cel_obs": ParagraphStyle(
            "cel_obs",
            fontName="Helvetica",
            fontSize=6.5,
            leading=8,
            alignment=TA_LEFT,
            spaceBefore=0,
            spaceAfter=0,
        ),
        "cab": ParagraphStyle(
            "cab",
            fontName="Helvetica-Bold",
            fontSize=6.5,
            leading=8,
            textColor=colors.white,
            alignment=TA_CENTER,
            spaceBefore=0,
            spaceAfter=0,
        ),
    }


def _p(texto: Any, estilo: ParagraphStyle, vazio: str = "—") -> Paragraph:
    raw = "" if texto is None else str(texto)
    raw = (
        raw.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "<br/>")
    )
    return Paragraph(raw if raw else vazio, estilo)


def _estilo_tam(
    base: ParagraphStyle,
    size: float,
    align: int | None = None,
) -> ParagraphStyle:
    lead = max(size + 1.2, size * 1.22)
    kw: dict[str, Any] = {
        "fontSize": size,
        "leading": lead,
        "spaceBefore": 0,
        "spaceAfter": 0,
    }
    if align is not None:
        kw["alignment"] = align
    suf = "L" if align == TA_LEFT else "C"
    return ParagraphStyle(f"{base.name}_{size:.1f}_{suf}", parent=base, **kw)


def _altura_p(texto: Any, estilo: ParagraphStyle, largura: float) -> float:
    avail = max(float(largura) - 4.0, 8.0)
    p = _p(texto, estilo, vazio=" ")
    _w, h = p.wrap(avail, 1_000_000)
    return float(h or 0)


def _cabe(texto: Any, estilo: ParagraphStyle, largura: float, max_h: float) -> bool:
    return _altura_p(texto, estilo, largura) <= max_h


def _fatiar_chars(
    texto: str, estilo: ParagraphStyle, largura: float, max_h: float
) -> list[str]:
    t = texto or ""
    if not t or _cabe(t, estilo, largura, max_h):
        return [t] if t else [""]
    chunks: list[str] = []
    resto = t
    while resto:
        if _cabe(resto, estilo, largura, max_h):
            chunks.append(resto)
            break
        lo, hi = 1, len(resto)
        ok = 1
        while lo <= hi:
            mid = (lo + hi) // 2
            if _cabe(resto[:mid], estilo, largura, max_h):
                ok = mid
                lo = mid + 1
            else:
                hi = mid - 1
        ok = max(1, min(ok, len(resto)))
        chunks.append(resto[:ok])
        resto = resto[ok:]
    return chunks or [t]


def _fatiar_texto(
    texto: Any, estilo: ParagraphStyle, largura: float, max_h: float
) -> list[str]:
    t = "" if texto is None else str(texto)
    if _cabe(t, estilo, largura, max_h):
        return [t]
    unidades: list[str] = []
    for bloco in t.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        bloco = bloco.strip()
        if not bloco:
            continue
        if _cabe(bloco, estilo, largura, max_h):
            unidades.append(bloco)
            continue
        palavras = bloco.split()
        buf: list[str] = []
        for pal in palavras:
            cand = " ".join(buf + [pal])
            if buf and not _cabe(cand, estilo, largura, max_h):
                unidades.append(" ".join(buf))
                buf = []
            if not buf and not _cabe(pal, estilo, largura, max_h):
                unidades.extend(_fatiar_chars(pal, estilo, largura, max_h))
            else:
                buf.append(pal)
        if buf:
            unidades.append(" ".join(buf))
    chunks: list[str] = []
    atual = ""
    for u in unidades:
        if not _cabe(u, estilo, largura, max_h):
            if atual:
                chunks.append(atual)
                atual = ""
            chunks.extend(_fatiar_chars(u, estilo, largura, max_h))
            continue
        cand = f"{atual}\n{u}" if atual else u
        if _cabe(cand, estilo, largura, max_h):
            atual = cand
        else:
            if atual:
                chunks.append(atual)
            atual = u
    if atual:
        chunks.append(atual)
    return chunks or [t]


def _p_cab(texto: Any, estilo: ParagraphStyle, largura: float) -> Paragraph:
    avail = max(float(largura) - 4.0, 8.0)
    size = 6.5
    escolhido: Paragraph | None = None
    while size >= 5.5:
        est = _estilo_tam(estilo, size)
        p = _p(texto, est, vazio=" ")
        _w, h = p.wrap(avail, _CAB_MAX_H)
        escolhido = p
        if h <= _CAB_MAX_H - 8:
            return p
        size -= 0.5
    assert escolhido is not None
    escolhido.wrap(avail, _CAB_MAX_H)
    return escolhido


def _tabela_pdf(
    cabecalhos: list[str],
    matriz: list[list[Any]],
    estilos: dict,
    col_widths: list[float] | None = None,
    atrasadas: list[list[bool]] | None = None,
    chaves: list[str] | None = None,
    page_w: float | None = None,
) -> Table:
    """Tabela que nunca emite linha mais alta que ~40% do frame (fatiar observação)."""
    area_w, area_h = _pdf_area()
    n = max(len(cabecalhos), 1)
    if page_w is None:
        page_w = sum(col_widths) if col_widths else area_w
    keys = list(chaves or [])
    while len(keys) < n:
        keys.append("")
    tem_longa = any(_eh_coluna_longa(cabecalhos[i], keys[i]) for i in range(n))
    if not col_widths or tem_longa:
        col_widths = _larguras_pdf(float(page_w), cabecalhos, keys)
    elif len(col_widths) != n:
        col_widths = _larguras_pdf(float(page_w), cabecalhos, keys)
    col_widths = _redistribuir_energia(list(col_widths), keys)

    max_row = min(area_h * 0.40, area_h - 56.0)
    long_idx = {i for i in range(n) if _eh_coluna_longa(cabecalhos[i], keys[i])}
    cab = [_p_cab(h, estilos["cab"], col_widths[i]) for i, h in enumerate(cabecalhos)]

    corpo: list[list[Paragraph]] = []
    flags_exp: list[list[bool]] = []
    orig_idx: list[int] = []
    base_obs = estilos.get("cel_obs", estilos["cel"])

    for r_i, linha in enumerate(matriz):
        vals = [("" if i >= len(linha) or linha[i] is None else str(linha[i])) for i in range(n)]
        flags_row = (
            list(atrasadas[r_i]) if atrasadas and r_i < len(atrasadas) else [False] * n
        )
        while len(flags_row) < n:
            flags_row.append(False)

        fatias: list[list[str]] = []
        estilos_col: list[ParagraphStyle] = []
        for i, txt in enumerate(vals):
            precisa = i in long_idx or not _cabe(txt, estilos["cel"], col_widths[i], max_row)
            if precisa:
                size = _FONT_OBS_MAX
                est = _estilo_tam(base_obs, size, TA_LEFT)
                while size > _FONT_OBS_MIN + 0.05 and not _cabe(
                    txt, est, col_widths[i], max_row
                ):
                    size -= 0.5
                    est = _estilo_tam(base_obs, size, TA_LEFT)
                fatias.append(_fatiar_texto(txt, est, col_widths[i], max_row))
                estilos_col.append(est)
            else:
                fatias.append([txt])
                estilos_col.append(estilos["cel"])

        nfat = max((len(f) for f in fatias), default=1)
        for k in range(nfat):
            row_p: list[Paragraph] = []
            for i, pedacos in enumerate(fatias):
                if k < len(pedacos):
                    txt = pedacos[k]
                    vazio = "—" if k == 0 else " "
                elif i in long_idx:
                    txt = ""
                    vazio = " "
                else:
                    txt = pedacos[0] if pedacos else ""
                    vazio = "—"
                p = _p(txt, estilos_col[i], vazio=vazio)
                p.wrap(max(col_widths[i] - 4.0, 8.0), max_row)
                row_p.append(p)
            corpo.append(row_p)
            flags_exp.append(flags_row)
            orig_idx.append(r_i)

    data = [cab] + corpo
    tbl = LongTable(
        data,
        colWidths=col_widths,
        repeatRows=1,
        splitByRow=1,
        splitInRow=1,
        longTableOptimize=1,
    )
    cmds: list[Any] = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#004D33")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 6.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D4CB")),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, 0), 3),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]
    zebra = colors.HexColor("#E8F2EC")
    for r_idx, orig in enumerate(orig_idx, start=1):
        if orig % 2 == 1:
            cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), zebra))
    fill_atrasado = colors.HexColor(f"#{_COR_ATRASADO}")
    for r_idx, flags in enumerate(flags_exp, start=1):
        for c_idx, flag in enumerate(flags):
            if flag:
                cmds.append(("BACKGROUND", (c_idx, r_idx), (c_idx, r_idx), fill_atrasado))
    if corpo:
        for i in long_idx:
            cmds.append(("ALIGN", (i, 1), (i, -1), "LEFT"))
            cmds.append(("VALIGN", (i, 1), (i, -1), "TOP"))
    tbl.setStyle(TableStyle(cmds))
    return tbl


def _chunks_etapas(tamanho: int = 6) -> list[list[tuple[str, str]]]:
    keys = list(banco.ETAPAS_KEYS)
    return [keys[i : i + tamanho] for i in range(0, len(keys), tamanho)]


def gerar_pdf(linhas: list[dict[str, Any]] | None = None) -> tuple[bytes, str]:
    linhas = (
        linhas if linhas is not None else carregar_linhas(incluir_cancelados=True)
    )
    estilos = _styles_pdf()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=8 * mm,
        rightMargin=8 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
        title="Vortech Sites — Tabela geral",
    )
    story: list[Any] = []
    page_w = landscape(A4)[0] - 16 * mm
    story.append(
        _faixa_pdf(
            "Vortech Sites — Tabela geral",
            "",
            page_w,
            estilos,
        )
    )
    story.append(Spacer(1, 3 * mm))

    # Seção Cadastro — blocos de 8 colunas (observação longa não estoura a página)
    page_w = landscape(A4)[0] - 16 * mm
    chunk = 8
    campos_cad = campos_cadastro_ordenados()
    for inicio in range(0, max(len(campos_cad), 1), chunk):
        if inicio:
            story.append(PageBreak())
            story.append(Paragraph("1. Cadastro (continuação)", estilos["sec"]))
        else:
            story.append(Paragraph("1. Cadastro", estilos["sec"]))
        bloco = campos_cad[inicio : inicio + chunk]
        cab_cad = [rotulo for _k, rotulo in bloco]
        chaves_cad = [chave for chave, _r in bloco]
        mat_cad = [
            [_celula_cadastro(site, chave) for chave, _r in bloco]
            for site in linhas
        ]
        if inicio and "index_site" not in chaves_cad:
            cab_cad = ["INDEX"] + cab_cad
            chaves_cad = ["index_site"] + chaves_cad
            mat_cad = [
                [banco.exibir_index_site(site.get("index_site"))] + row
                for site, row in zip(linhas, mat_cad)
            ]
        story.append(
            _tabela_pdf(
                cab_cad,
                mat_cad,
                estilos,
                chaves=chaves_cad,
                page_w=page_w,
            )
        )

    # Seções de etapas (END_ID + Previsto/Real)
    so_real = getattr(banco, "ETAPAS_SO_REAL", set())
    for idx, grupo in enumerate(_chunks_etapas(6), start=1):
        story.append(PageBreak())
        nomes = ", ".join(" ".join(str(n).split()) for _k, n in grupo)
        story.append(
            Paragraph(f"2.{idx} Etapas — {nomes}", estilos["sec"])
        )
        cab = ["INDEX", "END_ID Vortech"]
        chaves_et = ["index_site", "end_id_vortech"]
        rotulo_fn = getattr(banco, "rotulo_campo_etapa", None)
        for chave, nome in grupo:
            if chave in so_real:
                cab.append(
                    rotulo_fn(chave, "real", nome=nome) if rotulo_fn else nome
                )
                chaves_et.append(chave)
            else:
                cab.append(
                    rotulo_fn(chave, "planejado", nome=nome)
                    if rotulo_fn
                    else f"{nome}\nPrevisto"
                )
                cab.append(
                    rotulo_fn(chave, "real", nome=nome)
                    if rotulo_fn
                    else f"{nome}\nReal"
                )
                chaves_et.append(chave)
                chaves_et.append(chave)
        mat: list[list[Any]] = []
        flags: list[list[bool]] = []
        for site in linhas:
            por = {e["chave"]: e for e in site.get("etapas") or []}
            row = [
                banco.exibir_index_site(site.get("index_site")),
                site.get("end_id_vortech") or "",
            ]
            row_flag = [False, False]
            for chave, _nome in grupo:
                et = dict(por.get(chave) or {})
                et.setdefault("chave", chave)
                atrasada = etapa_atrasada(
                    et, so_real=chave in so_real, chave=chave
                )
                if chave in so_real:
                    row.append(iso_para_br(et.get("real") or ""))
                    row_flag.append(atrasada)
                else:
                    row.append(iso_para_br(et.get("planejado") or ""))
                    row.append(iso_para_br(et.get("real") or ""))
                    row_flag.append(atrasada)
                    row_flag.append(atrasada)
            mat.append(row)
            flags.append(row_flag)
        n_cols = len(cab)
        w_idx = 12 * mm
        w_end = 22 * mm
        w_rest = (page_w - w_idx - w_end) / max(n_cols - 2, 1)
        widths = [w_idx, w_end] + [w_rest] * (n_cols - 2)
        story.append(
            _tabela_pdf(
                cab,
                mat,
                estilos,
                widths,
                atrasadas=flags,
                chaves=chaves_et,
            )
        )

    if not linhas:
        story.append(Spacer(1, 6 * mm))
        story.append(Paragraph("Nenhum site na base.", estilos["sub"]))

    doc.build(story)
    nome = f"{_nome_base()}.pdf"
    return buf.getvalue(), nome


# ---------------------------------------------------------------------------
# PPT (páginas do PDF → slides)
# ---------------------------------------------------------------------------


def _fitz():
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz  # type: ignore
    return fitz


def gerar_ppt(linhas: list[dict[str, Any]] | None = None) -> tuple[bytes, str]:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Emu, Mm

    pdf_bytes, nome_pdf = gerar_pdf(linhas)
    if not pdf_bytes.startswith(b"%PDF"):
        raise RuntimeError("PDF inválido para montar o PPT.")

    fitz = _fitz()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if doc.page_count <= 0:
            raise RuntimeError("PDF vazio.")
        # Paisagem A4
        slide_w, slide_h = Mm(297), Mm(210)
        prs = Presentation()
        prs.slide_width = slide_w
        prs.slide_height = slide_h
        branco = prs.slide_layouts[6]
        matriz = fitz.Matrix(2, 2)
        for page in doc:
            slide = prs.slides.add_slide(branco)
            fundo = slide.background.fill
            fundo.solid()
            fundo.fore_color.rgb = RGBColor(255, 255, 255)
            pix = page.get_pixmap(matrix=matriz, alpha=False)
            png = pix.tobytes("png")
            rect = page.rect
            page_w = float(rect.width or 1)
            page_h = float(rect.height or 1)
            escala = min(float(slide_w) / page_w, float(slide_h) / page_h)
            img_w = Emu(int(page_w * escala))
            img_h = Emu(int(page_h * escala))
            left = Emu(int((int(slide_w) - int(img_w)) / 2))
            top = Emu(int((int(slide_h) - int(img_h)) / 2))
            slide.shapes.add_picture(
                io.BytesIO(png), left, top, width=img_w, height=img_h
            )
            if LOGO.is_file():
                from PIL import Image as PILImage

                with PILImage.open(LOGO) as imagem:
                    iw, ih = imagem.size
                if iw and ih:
                    logo_h = Mm(10)
                    logo_w = Emu(int(int(logo_h) * (float(iw) / float(ih))))
                    margem = Mm(5)
                    lx = slide_w - logo_w - margem
                    slide.shapes.add_picture(
                        str(LOGO), lx, Mm(4), width=logo_w, height=logo_h
                    )
    finally:
        doc.close()

    out = io.BytesIO()
    prs.save(out)
    nome = nome_pdf[:-4] + ".pptx" if nome_pdf.lower().endswith(".pdf") else f"{_nome_base()}.pptx"
    return out.getvalue(), nome


def gerar(formato: str, *, clientes: set[str] | None = None) -> tuple[bytes, str, str]:
    """Retorna (bytes, nome, mime) para pdf | excel | ppt."""
    fmt = (formato or "excel").strip().lower()
    if fmt == "xlsx":
        fmt = "excel"
    if fmt == "pptx":
        fmt = "ppt"
    linhas = carregar_linhas(incluir_cancelados=True, clientes=clientes)
    if fmt == "excel":
        dados, nome = gerar_excel(linhas)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif fmt == "pdf":
        dados, nome = gerar_pdf(linhas)
        mime = "application/pdf"
    elif fmt == "ppt":
        dados, nome = gerar_ppt(linhas)
        mime = (
            "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        )
    else:
        raise ValueError("Escolha o formato PDF, Excel ou PPT.")
    gravar_copia_relatorio(nome, dados)
    return dados, nome, mime
