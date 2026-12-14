# -*- coding: utf-8 -*-
"""Cronograma de Obras — uma aba por projeto, só sites com mobilização e não cancelados.

As datas saem do banco. A planilha da Área de Trabalho não é lida aqui.
"""
from __future__ import annotations

import io
from datetime import date, datetime
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, SimpleDocTemplate, Spacer

from banco import PROJETOS_OFICIAIS
from datas import parse_data
from relatorio_tabela_geral import (
    _BORDA,
    _FONTE,
    _LARGURA_CAD,
    _aplicar_filtro_cabecalho,
    _faixa_pdf,
    _fill_corpo,
    _fixar_coluna_logo,
    _pintar_cab,
    _pintar_faixa_titulo,
    _vincular_logo_a1_a2,
    _pintar_linha_subtotal,
    _styles_pdf,
    _tabela_pdf,
    carregar_linhas,
    celula_etapa_atrasada,
    gravar_copia_relatorio,
)
from relatorio_tim import _CLIENTE_TIM, _nome_aba, _rotulo_projeto_tim, _texto_celula, _valor_celula


def _cad(pos: int, rotulo: str, chave: str) -> dict[str, Any]:
    linhas = [p for p in rotulo.split("\n") if p.strip()]
    return {
        "pos": pos,
        "rotulo": rotulo,
        "linhas": linhas,
        "tipo": "cadastro",
        "chave": chave,
    }


def _et(pos: int, chave: str, campo: str, rotulo: str) -> dict[str, Any]:
    linhas = [p for p in rotulo.split("\n") if p.strip()]
    return {
        "pos": pos,
        "rotulo": rotulo,
        "linhas": linhas,
        "tipo": "etapa",
        "chave": chave,
        "campo": campo,
    }


# Cabeçalhos iguais à aba W46. "Inicio" sem acento, como a planilha.
# Mobilização e estrutura vertical são cadastro: entram na grade e não pintam atraso.
# Início de obra, energias e RFI são etapa: o atraso segue a mesma regra do Relatório TIM.
COLUNAS: list[dict[str, Any]] = [
    _cad(1, "END_ID VORTECH", "end_id_vortech"),
    _cad(2, "ID TIM", "id_tim"),
    _cad(3, "END_ID TIM", "end_id_tim"),
    _cad(4, "REGIONAL", "regional"),
    _cad(5, "UF", "uf"),
    _cad(6, "MUNICÍPIO", "municipio"),
    _cad(7, "Mobilização\nPrevisto", "mobilizacao_previsto"),
    _cad(8, "Mobilização\nReal", "mobilizacao_real"),
    _et(9, "inicio_obra", "planejado", "Inicio de Obra\nPrevisto"),
    _et(10, "inicio_obra", "real", "Inicio de Obra\nReal"),
    _cad(11, "Estrutura\nVertical\nPrevisto", "estrutura_vertical_previsto"),
    _cad(12, "Estrutura\nVertical\nReal", "estrutura_vertical_real"),
    _et(13, "energia_provisoria", "planejado", "Energia\nProvisória\nPrevisto"),
    _et(14, "energia_provisoria", "real", "Energia\nProvisória\nReal"),
    _et(15, "energia_definitiva", "planejado", "Energia\nDefinitiva\nPrevisto"),
    _et(16, "energia_definitiva", "real", "Energia\nDefinitiva\nReal"),
    _et(17, "rfi", "planejado", "RFI\nPrevisto"),
    _et(18, "rfi", "real", "RFI\nReal"),
]


def colunas_cronograma() -> list[dict[str, Any]]:
    return [dict(c) for c in COLUNAS]


def _preenchido(valor: Any) -> bool:
    return bool(str(valor or "").strip())


def _tem_mobilizacao(site: dict[str, Any]) -> bool:
    return _preenchido(site.get("mobilizacao_previsto")) or _preenchido(
        site.get("mobilizacao_real")
    )


def _rfi_previsto(site: dict[str, Any]) -> datetime | None:
    por = {e["chave"]: e for e in site.get("etapas") or []}
    return parse_data((por.get("rfi") or {}).get("planejado"))


def _index_num(site: dict[str, Any]) -> int | None:
    bruto = site.get("index_site")
    if bruto is None or bruto == "":
        return None
    try:
        return int(bruto)
    except (TypeError, ValueError):
        return None


def ordenar_por_rfi_previsto(sites: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """RFI Previsto do mais antigo ao mais novo. Vazio no fim. Empate pelo INDEX."""

    def chave(site: dict[str, Any]) -> tuple:
        rfi = _rfi_previsto(site)
        indice = _index_num(site)
        return (
            rfi is None,
            rfi or datetime.max,
            indice is None,
            indice if indice is not None else 0,
            str(site.get("end_id_vortech") or "").casefold(),
        )

    return sorted(sites, key=chave)


def carregar_linhas_cronograma(
    clientes: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Não cancelados, com mobilização previsto ou real. O resto fica de fora."""
    ativos = carregar_linhas(incluir_cancelados=False, clientes=clientes)
    return [s for s in ativos if _tem_mobilizacao(s)]


def agrupar_por_projeto(
    linhas: list[dict[str, Any]],
) -> list[tuple[str, list[dict[str, Any]]]]:
    """Uma aba por projeto oficial que tenha site. Sem aba vazia."""
    mapa = {p.casefold(): p for p in PROJETOS_OFICIAIS}
    grupos: dict[str, list[dict[str, Any]]] = {p: [] for p in PROJETOS_OFICIAIS}
    for site in linhas:
        nome = mapa.get(str(site.get("projeto") or "").strip().casefold())
        if nome:
            grupos[nome].append(site)
    saida: list[tuple[str, list[dict[str, Any]]]] = []
    for projeto in PROJETOS_OFICIAIS:
        sites = grupos[projeto]
        if not sites:
            continue
        saida.append((projeto, ordenar_por_rfi_previsto(sites)))
    return saida


def semana_iso(quando: date | None = None) -> str:
    """Semana ISO da geração, dois dígitos: W46."""
    dia = quando or date.today()
    return f"W{int(dia.isocalendar().week):02d}"


# Margens estreitas: 0,4 cm (o Excel guarda em polegadas).
_MARGEM_IMPRESSAO_POL = 0.4 / 2.54
_MARGEM_CAB_ROD_POL = 0.2 / 2.54


def nome_arquivo(ext: str, quando: date | None = None) -> str:
    limpo = (ext or "").strip().lower().lstrip(".")
    if limpo == "excel":
        limpo = "xlsx"
    if limpo == "ppt":
        limpo = "pptx"
    return f"VORTECH_SITES_Cronograma_de_Obras_{semana_iso(quando)}.{limpo}"


def _configurar_impressao(
    ws, total_cols: int, row_cab: int, ultima_linha: int
) -> None:
    """Paisagem, 1 página de largura. A altura segue o número de sites.

    Área só da logo até a última linha de site. Em cada página repete
    somente a linha de cabeçalho das colunas, não a faixa da logo.
    """
    ultima_col = get_column_letter(max(int(total_cols or 1), 1))
    fim = max(int(ultima_linha), int(row_cab))
    ws.print_area = f"A1:{ultima_col}{fim}"
    ws.print_title_rows = f"{int(row_cab)}:{int(row_cab)}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = int(ws.PAPERSIZE_A4)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_setup.fitToPage = True
    ws.page_margins.left = _MARGEM_IMPRESSAO_POL
    ws.page_margins.right = _MARGEM_IMPRESSAO_POL
    ws.page_margins.top = _MARGEM_IMPRESSAO_POL
    ws.page_margins.bottom = _MARGEM_IMPRESSAO_POL
    ws.page_margins.header = _MARGEM_CAB_ROD_POL
    ws.page_margins.footer = _MARGEM_CAB_ROD_POL


def _preencher_aba(
    ws,
    linhas: list[dict[str, Any]],
    cols: list[dict[str, Any]],
    projeto: str,
) -> None:
    ws.sheet_view.showGridLines = False
    total_cols = max(len(cols), 1)
    _pintar_faixa_titulo(
        ws,
        total_cols,
        _rotulo_projeto_tim(projeto),
        _CLIENTE_TIM,
        subtitulo_como_titulo=True,
    )
    # Mesmo padrão visual do Relatório (Calibri 16 negrito branco + altura 24).
    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 24
    _vincular_logo_a1_a2(ws)

    # Linha 3: SUBTOTAL | Linha 4: cabeçalho | Linha 5+: dados
    row_sub = 3
    row_cab = 4
    for c_idx, col in enumerate(cols, start=1):
        _pintar_cab(ws.cell(row_cab, c_idx), col["rotulo"])
    ws.row_dimensions[row_cab].height = 28

    alinh_centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, site in enumerate(linhas):
        r = row_cab + 1 + i
        zebra = i % 2 == 1
        cancelado = int(site.get("cancelado") or 0) == 1
        for c_idx, col in enumerate(cols, start=1):
            valor = _valor_celula(site, col)
            cell = ws.cell(r, c_idx, valor if valor != "" else None)
            cell.font = _FONTE
            cell.alignment = alinh_centro
            cell.border = _BORDA
            if isinstance(valor, datetime):
                cell.number_format = "DD/MM/YYYY"
            atrasada = celula_etapa_atrasada(site, col)
            fundo = _fill_corpo(atrasada=atrasada, zebra=zebra, cancelado=cancelado)
            if fundo is not None:
                cell.fill = fundo
        ws.row_dimensions[r].height = 20

    for c_idx, col in enumerate(cols, start=1):
        letter = get_column_letter(c_idx)
        if letter == "A":
            _fixar_coluna_logo(ws)
            continue
        chave = col.get("chave") or ""
        if chave in ("energia_provisoria", "energia_definitiva"):
            ws.column_dimensions[letter].width = 14
            continue
        base = _LARGURA_CAD.get(chave, 14)
        linhas_rot = [p for p in str(col["rotulo"] or "").splitlines() if p]
        maior = max((len(p) for p in linhas_rot), default=0)
        for site in linhas:
            valor = _valor_celula(site, col)
            txt = "00/00/0000" if isinstance(valor, datetime) else str(valor or "")
            maior = max(maior, len(txt))
        ws.column_dimensions[letter].width = min(36, max(base, 11, min(maior + 2, 28)))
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
    _configurar_impressao(
        ws,
        total_cols,
        row_cab,
        row_dados_fim if n_linhas else row_cab,
    )


def _grupos(linhas: list[dict[str, Any]] | None) -> list[tuple[str, list[dict[str, Any]]]]:
    linhas = linhas if linhas is not None else carregar_linhas_cronograma()
    grupos = agrupar_por_projeto(linhas)
    if not grupos:
        raise ValueError("Nenhum site com data de mobilização para o Cronograma de Obras.")
    return grupos


def gerar_excel(
    linhas: list[dict[str, Any]] | None = None,
    *,
    quando: date | None = None,
) -> tuple[bytes, str]:
    grupos = _grupos(linhas)
    cols = colunas_cronograma()
    wb = Workbook()
    usados: set[str] = set()
    for i, (projeto, sites) in enumerate(grupos):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = _nome_aba(projeto, usados)
        _preencher_aba(ws, sites, cols, projeto)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), nome_arquivo("xlsx", quando)


def gerar_pdf(
    linhas: list[dict[str, Any]] | None = None,
    *,
    quando: date | None = None,
) -> tuple[bytes, str]:
    grupos = _grupos(linhas)
    estilos = _styles_pdf()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=8 * mm,
        rightMargin=8 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
        title="Cronograma de Obras - TIM",
    )
    story: list[Any] = []
    page_w = landscape(A4)[0] - 16 * mm
    chunk = 8
    cols = colunas_cronograma()
    for gi, (projeto, sites) in enumerate(grupos):
        if gi:
            story.append(PageBreak())
        story.append(
            _faixa_pdf(
                _rotulo_projeto_tim(projeto),
                _CLIENTE_TIM,
                page_w,
                estilos,
                subtitulo_como_titulo=True,
            )
        )
        story.append(Spacer(1, 3 * mm))
        for inicio in range(0, len(cols), chunk):
            if inicio:
                story.append(PageBreak())
            bloco = cols[inicio : inicio + chunk]
            cab = [c["rotulo"] for c in bloco]
            mat = [[_texto_celula(site, c) for c in bloco] for site in sites]
            flags = [[celula_etapa_atrasada(site, c) for c in bloco] for site in sites]
            chaves = [str(c.get("chave") or "") for c in bloco]
            story.append(
                _tabela_pdf(
                    cab,
                    mat,
                    estilos,
                    atrasadas=flags,
                    chaves=chaves,
                    page_w=page_w,
                )
            )
    doc.build(story)
    return buf.getvalue(), nome_arquivo("pdf", quando)


def gerar_ppt(
    linhas: list[dict[str, Any]] | None = None,
    *,
    quando: date | None = None,
) -> tuple[bytes, str]:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Emu, Mm

    from relatorio_tabela_geral import LOGO, _fitz

    pdf_bytes, _nome_pdf = gerar_pdf(linhas, quando=quando)
    if not pdf_bytes.startswith(b"%PDF"):
        raise RuntimeError("PDF inválido para montar o PPT.")
    fitz = _fitz()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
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
            slide.shapes.add_picture(io.BytesIO(png), left, top, width=img_w, height=img_h)
            if LOGO.is_file():
                from PIL import Image as PILImage

                with PILImage.open(LOGO) as imagem:
                    iw, ih = imagem.size
                if iw and ih:
                    logo_h = Mm(10)
                    logo_w = Emu(int(int(logo_h) * (float(iw) / float(ih))))
                    margem = Mm(5)
                    slide.shapes.add_picture(
                        str(LOGO),
                        slide_w - logo_w - margem,
                        Mm(4),
                        width=logo_w,
                        height=logo_h,
                    )
    finally:
        doc.close()
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue(), nome_arquivo("pptx", quando)


def gerar(
    formato: str, *, quando: date | None = None, clientes: set[str] | None = None
) -> tuple[bytes, str, str]:
    fmt = (formato or "excel").strip().lower()
    if fmt == "xlsx":
        fmt = "excel"
    if fmt == "pptx":
        fmt = "ppt"
    linhas = carregar_linhas_cronograma(clientes)
    if fmt == "excel":
        dados, nome = gerar_excel(linhas, quando=quando)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif fmt == "pdf":
        dados, nome = gerar_pdf(linhas, quando=quando)
        mime = "application/pdf"
    elif fmt == "ppt":
        dados, nome = gerar_ppt(linhas, quando=quando)
        mime = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    else:
        raise ValueError("Escolha o formato PDF, Excel ou PPT.")
    gravar_copia_relatorio(nome, dados)
    return dados, nome, mime
