# -*- coding: utf-8 -*-
"""Relatório TIM — só as colunas que o usuário numerou no chat; uma aba por Projeto."""
from __future__ import annotations

import io
from datetime import date, datetime
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

from banco import (
    PROJETOS_OFICIAIS,
    linhas_rotulo_cab,
    ordenar_sites_por_index,
    rotulo_campo_etapa,
)
from datas import iso_para_br, parse_data
from relatorio_tabela_geral import (
    _BORDA,
    _celula_cadastro,
    _faixa_pdf,
    _fill_corpo,
    _FONTE,
    _LARGURA_CAD,
    _pintar_cab,
    _aplicar_filtro_cabecalho,
    _coluna_apos_chave,
    _pintar_linha_subtotal,
    _fixar_coluna_logo,
    _pintar_faixa_titulo,
    _recortar_faixa_no_congelamento,
    _styles_pdf,
    _tabela_pdf,
    _valor_excel_cadastro,
    _vincular_logo_a1_a2,
    carregar_linhas,
    colunas_grade,
    gravar_copia_relatorio,
    celula_etapa_atrasada,
    site_cancelado,
    site_tem_habite_se,
)

def _cad(pos: int, rotulo: str, chave: str) -> dict[str, Any]:
    linhas = linhas_rotulo_cab(rotulo)
    return {
        "pos": pos,
        "rotulo": "\n".join(linhas) if linhas else rotulo,
        "linhas": linhas,
        "tipo": "cadastro",
        "chave": chave,
    }


def _et(pos: int, chave: str, campo: str, rotulo: str | None = None) -> dict[str, Any]:
    bruto = rotulo if rotulo is not None else rotulo_campo_etapa(chave, campo)
    linhas = linhas_rotulo_cab(bruto)
    return {
        "pos": pos,
        "rotulo": "\n".join(linhas) if linhas else bruto,
        "linhas": linhas,
        "tipo": "etapa",
        "chave": chave,
        "campo": campo,
    }


# pos = número 1-based da lista oficial. Sem Cand. SARF.
# INDEX (sites.index_site) só ordena as linhas. Não sai no Excel, PDF nem PPT.
# Coluna 7 = campo SQL focal (rótulo em duas linhas na mesma célula).
# Coluna 9 = campo SQL regional (região geográfica). Não grudar as duas.
# Município e Altura EV não deslocam o bloco que começa em 13.
# Estrutura Vertical entra logo após Início de obra Real (já saía neste relatório).
COLUNAS_TIM: list[dict[str, Any]] = [
    _cad(1, "OBSERVAÇÃO ROLLOUT", "observacao"),
    _cad(2, "END_ID Vortech", "end_id_vortech"),
    _cad(3, "ID TIM", "id_tim"),
    _cad(4, "END_ID TIM", "end_id_tim"),
    _cad(5, "OC", "oc"),
    _cad(6, "Atendimento", "atendimento"),
    _cad(7, "Ponto Focal\nRegional", "focal"),
    _cad(8, "Projeto", "projeto"),
    _cad(9, "Regional", "regional"),
    _cad(10, "UF", "uf"),
    _cad(11, "Município", "municipio"),
    _cad(12, "Altura (EV)", "altura_ev"),
    _et(13, "acionamento_cliente", "real"),
    _et(14, "recebimento_sarf", "real"),
    _cad(15, "Status Geral", "status_geral"),
    _cad(16, "Status\nDetalhado", "status_detalhado"),
    _cad(17, "Candidato\nQualificado", "candidato_aprovado"),
    _cad(18, "Valor\nAluguel", "valor_aluguel"),
    _et(19, "acionamento_sar", "planejado"),
    _et(20, "acionamento_sar", "real"),
    _et(21, "recebimento_sar1", "planejado"),
    _et(22, "recebimento_sar1", "real"),
    _et(23, "recebimento_sar2", "planejado"),
    _et(24, "recebimento_sar2", "real"),
    _et(25, "qualificacao_tim", "planejado"),
    _et(26, "qualificacao_tim", "real"),
    _et(27, "contrato", "planejado"),
    _et(28, "contrato", "real"),
    _et(29, "sondagem", "planejado"),
    _et(30, "sondagem", "real"),
    _et(31, "executivo", "planejado"),
    _et(32, "executivo", "real"),
    _et(33, "executivo_tim", "planejado"),
    _et(34, "executivo_tim", "real"),
    _et(35, "prot_urb", "planejado"),
    _et(36, "prot_urb", "real"),
    _et(37, "lic_urb", "planejado"),
    _et(38, "lic_urb", "real"),
    _et(39, "prot_amb", "planejado"),
    _et(40, "prot_amb", "real"),
    _et(41, "lic_amb", "planejado"),
    _et(42, "lic_amb", "real"),
    _et(43, "comar", "real"),
    _et(44, "cuos", "real"),
    _cad(45, "Licenciamento\nStatus Geral", "status_licenciamento"),
    _et(46, "rcu", "planejado"),
    _et(47, "rcu", "real"),
    _et(48, "ntp", "planejado"),
    _et(49, "ntp", "real"),
    _et(50, "ndd", "planejado"),
    _et(51, "ndd", "real"),
    _et(52, "inicio_obra", "planejado"),
    _et(53, "inicio_obra", "real"),
    _cad(54, "Estrutura\nVertical\nPrevisto", "estrutura_vertical_previsto"),
    _cad(55, "Estrutura\nVertical\nReal", "estrutura_vertical_real"),
    _et(56, "energia_provisoria", "planejado"),
    _et(57, "energia_provisoria", "real"),
    _et(58, "energia_definitiva", "planejado"),
    _et(59, "energia_definitiva", "real"),
    _cad(60, "Número Medidor", "numero_medidor"),
    _cad(61, "Fornecedor de Energia", "concessionaria_energia"),
    _et(62, "rfi", "planejado"),
    _et(63, "rfi", "real"),
]


def colunas_tim() -> list[dict[str, Any]]:
    """Mesma ordem oficial da BASE DE DADOS (sem INDEX), com OBSERVAÇÃO ROLLOUT na 1ª coluna."""
    base = [dict(c) for c in colunas_grade() if c.get("chave") != "index_site"]
    obs = [c for c in base if c.get("chave") == "observacao"]
    resto = [c for c in base if c.get("chave") != "observacao"]
    return obs + resto



def _eh_tim(site: dict[str, Any]) -> bool:
    return bool(
        str(site.get("id_tim") or "").strip()
        or str(site.get("end_id_tim") or "").strip()
    )


def carregar_linhas_tim(clientes: set[str] | None = None) -> list[dict[str, Any]]:
    """Sites TIM da mesma lista da Visão Geral (inclui CANCELADO)."""
    return [
        s
        for s in carregar_linhas(incluir_cancelados=True, clientes=clientes)
        if _eh_tim(s)
    ]


def _ordem_projeto(nome: str) -> tuple[int, str]:
    u = (nome or "").upper()
    if u == "ULTRA LOW COST":
        return (0, u)
    if "B2C" in u:
        return (1, u)
    return (2, u)


def agrupar_por_projeto(linhas: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    """Só ULTRA LOW COST e B2C REMANEJAMENTO — não cria aba fantasma."""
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
        saida.append((projeto, ordenar_sites_por_index(sites)))
    return saida


def _nome_aba(projeto: str, usados: set[str]) -> str:
    bruto = (projeto or "").strip() or "Sem projeto"
    for ch in '[]:*?/\\':
        bruto = bruto.replace(ch, "-")
    bruto = bruto[:31] or "Projeto"
    nome = bruto
    i = 2
    while nome.casefold() in usados:
        suf = f" ({i})"
        nome = bruto[: max(1, 31 - len(suf))] + suf
        i += 1
    usados.add(nome.casefold())
    return nome


def _valor_celula(site: dict[str, Any], col: dict[str, Any]) -> Any:
    tipo = col["tipo"]
    if tipo == "vazio":
        return None
    if tipo == "cadastro":
        return _valor_excel_cadastro(site, col["chave"])
    por = {e["chave"]: e for e in site.get("etapas") or []}
    etapa = por.get(col["chave"]) or {}
    bruto = etapa.get(col.get("campo")) or ""
    dt = parse_data(bruto)
    if dt is not None:
        return dt
    return bruto or None


def _texto_celula(site: dict[str, Any], col: dict[str, Any]) -> str:
    tipo = col["tipo"]
    if tipo == "vazio":
        return ""
    if tipo == "cadastro":
        return _celula_cadastro(site, col["chave"])
    por = {e["chave"]: e for e in site.get("etapas") or []}
    etapa = por.get(col["chave"]) or {}
    return iso_para_br(etapa.get(col.get("campo")) or "")


def _semana_iso(quando: date | None = None) -> str:
    """Semana ISO da geração, dois dígitos: W46."""
    dia = quando or date.today()
    return f"W{int(dia.isocalendar().week):02d}"


def _nome_base(quando: date | None = None) -> str:
    return f"VORTECH_SITES_Relatorio_TIM_{_semana_iso(quando)}"


def _rotulo_projeto_tim(projeto: str) -> str:
    """B1: `Projeto: ` + nome (ULTRA LOW COST, B2C REMANEJAMENTO, futuros)."""
    nome = (projeto or "").strip() or "—"
    upper = nome.upper()
    if upper.startswith("PROJETO:"):
        nome = nome.split(":", 1)[1].strip() or "—"
    elif upper.startswith("PROJETO "):
        nome = nome[8:].strip() or "—"
    return f"Projeto: {nome}"


_CLIENTE_TIM = "Cliente: TIM"


def _preencher_aba(
    ws,
    linhas: list[dict[str, Any]],
    cols: list[dict[str, Any]],
    projeto: str,
) -> None:
    ws.sheet_view.showGridLines = False
    # Ordem física = ordem da lista (duas colunas com pos=12 ficam adjacentes).
    total_cols = max(len(cols), 1)

    _pintar_faixa_titulo(
        ws,
        total_cols,
        _rotulo_projeto_tim(projeto),
        _CLIENTE_TIM,
        subtitulo_como_titulo=True,
    )
    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 24
    _vincular_logo_a1_a2(ws)

    # Linha 3: SUBTOTAL | Linha 4: cabeçalho | Linha 5+: dados
    row_sub = 3
    row_cab = 4
    for c_idx, col in enumerate(cols, start=1):
        _pintar_cab(ws.cell(row_cab, c_idx), col["rotulo"])
    ws.row_dimensions[row_cab].height = 44

    alinh_centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    alinh_obs = Alignment(horizontal="left", vertical="center", wrap_text=True)

    for i, site in enumerate(linhas):
        r = row_cab + 1 + i
        zebra = i % 2 == 1
        cancelado = site_cancelado(site)
        habite_se = site_tem_habite_se(site)
        for c_idx, col in enumerate(cols, start=1):
            valor = _valor_celula(site, col)
            cell = ws.cell(r, c_idx, valor if valor != "" else None)
            cell.font = _FONTE
            cell.alignment = (
                alinh_obs if col.get("chave") == "observacao" else alinh_centro
            )
            cell.border = _BORDA
            if isinstance(valor, datetime):
                cell.number_format = "DD/MM/YYYY"
            if col.get("chave") == "altura_ev" and isinstance(valor, (int, float)):
                cell.number_format = "0.0"
            atrasada = False if (cancelado or habite_se) else celula_etapa_atrasada(site, col)
            fundo = _fill_corpo(
                atrasada=atrasada,
                zebra=zebra,
                cancelado=cancelado,
                habite_se=habite_se,
            )
            if fundo is not None:
                cell.fill = fundo
        ws.row_dimensions[r].height = 20

    for c_idx, col in enumerate(cols, start=1):
        letter = get_column_letter(c_idx)
        chave = col.get("chave") or ""
        base = _LARGURA_CAD.get(chave, 14)
        linhas_rot = [p for p in str(col["rotulo"] or "").splitlines() if p]
        maior = max((len(p) for p in linhas_rot), default=0)
        for site in linhas:
            valor = _valor_celula(site, col)
            txt = "00/00/0000" if isinstance(valor, datetime) else str(valor or "")
            maior = max(maior, len(txt))
        if letter == "A":
            _fixar_coluna_logo(ws)
            continue
        if chave in ("energia_provisoria", "energia_definitiva"):
            ws.column_dimensions[letter].width = 14
            continue
        if chave == "observacao":
            ws.column_dimensions[letter].width = min(48, max(base, min(maior + 2, 46)))
        else:
            ws.column_dimensions[letter].width = min(36, max(11, min(maior + 2, 28)))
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


def gerar_excel(
    linhas: list[dict[str, Any]] | None = None,
) -> tuple[bytes, str]:
    linhas = linhas if linhas is not None else carregar_linhas_tim()
    cols = colunas_tim()
    grupos = agrupar_por_projeto(linhas)
    if not grupos:
        grupos = [(PROJETOS_OFICIAIS[0], [])]

    wb = Workbook()
    usados: set[str] = set()
    for i, (projeto, sites) in enumerate(grupos):
        titulo = _nome_aba(projeto, usados)
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = titulo
        _preencher_aba(ws, sites, cols, projeto)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"{_nome_base()}.xlsx"


def gerar_pdf(
    linhas: list[dict[str, Any]] | None = None,
) -> tuple[bytes, str]:
    linhas = linhas if linhas is not None else carregar_linhas_tim()
    estilos = _styles_pdf()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=8 * mm,
        rightMargin=8 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
        title="Relatório TIM",
    )
    story: list[Any] = []
    grupos = agrupar_por_projeto(linhas)
    page_w = landscape(A4)[0] - 16 * mm
    chunk = 8
    cols = colunas_tim()
    if not grupos:
        story.append(
            _faixa_pdf(
                _rotulo_projeto_tim(PROJETOS_OFICIAIS[0]),
                _CLIENTE_TIM,
                page_w,
                estilos,
                subtitulo_como_titulo=True,
            )
        )
        story.append(Spacer(1, 3 * mm))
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
            flags = [
                [celula_etapa_atrasada(site, c) for c in bloco] for site in sites
            ]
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
    return buf.getvalue(), f"{_nome_base()}.pdf"


def gerar_ppt(
    linhas: list[dict[str, Any]] | None = None,
) -> tuple[bytes, str]:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Emu, Mm

    from relatorio_tabela_geral import LOGO, _fitz

    pdf_bytes, nome_pdf = gerar_pdf(linhas)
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
                        str(LOGO), slide_w - logo_w - margem, Mm(4), width=logo_w, height=logo_h
                    )
    finally:
        doc.close()
    out = io.BytesIO()
    prs.save(out)
    nome = (
        nome_pdf[:-4] + ".pptx"
        if nome_pdf.lower().endswith(".pdf")
        else f"{_nome_base()}.pptx"
    )
    return out.getvalue(), nome


def gerar(formato: str, *, clientes: set[str] | None = None) -> tuple[bytes, str, str]:
    fmt = (formato or "excel").strip().lower()
    if fmt == "xlsx":
        fmt = "excel"
    if fmt == "pptx":
        fmt = "ppt"
    linhas = carregar_linhas_tim(clientes)
    if fmt == "excel":
        dados, nome = gerar_excel(linhas)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif fmt == "pdf":
        dados, nome = gerar_pdf(linhas)
        mime = "application/pdf"
    elif fmt == "ppt":
        dados, nome = gerar_ppt(linhas)
        mime = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    else:
        raise ValueError("Escolha o formato PDF, Excel ou PPT.")
    gravar_copia_relatorio(nome, dados)
    return dados, nome, mime
