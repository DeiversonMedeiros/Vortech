# -*- coding: utf-8 -*-
"""Gera o Manual PDF com ilustrações do fluxo do sistema."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from versao import NOME, VERSAO

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "manual" / f"Manual-Vortech-Sites-{VERSAO}.pdf"
FIG = ROOT / "manual" / "figuras"
LOGO = ROOT / "static" / "logo-vortech.png"

GREEN = (0, 77, 51)
SAGE = (127, 176, 149)
INK = (28, 28, 28)
MUTED = (90, 90, 90)
OK = (34, 120, 70)
PEND = (180, 140, 20)
BG = (245, 247, 244)


def _font(size: int):
    for name in ("segoeui.ttf", "arial.ttf", "calibri.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _fig_dashboard() -> Path:
    FIG.mkdir(parents=True, exist_ok=True)
    path = FIG / "01-dashboard.png"
    im = Image.new("RGB", (1100, 520), BG)
    d = ImageDraw.Draw(im)
    font_t = _font(28)
    font = _font(18)
    font_s = _font(14)
    d.rectangle((0, 0, 1100, 64), fill=GREEN)
    d.text((24, 18), "Cockpit Executivo — resumo do roll-out", fill=(255, 255, 255), font=font_t)
    cards = [
        ("Sites ativos", "34", GREEN),
        ("RFI", "15", (40, 90, 140)),
        ("Licenciamento", "4", (120, 90, 40)),
        ("Docs incompletos", "34", PEND),
    ]
    x = 24
    for titulo, valor, cor in cards:
        d.rounded_rectangle((x, 100, x + 240, 220), radius=12, fill=(255, 255, 255), outline=cor, width=3)
        d.text((x + 20, 120), titulo, fill=MUTED, font=font_s)
        d.text((x + 20, 155), valor, fill=cor, font=_font(40))
        x += 260
    d.rounded_rectangle((24, 250, 1076, 480), radius=12, fill=(255, 255, 255), outline=(200, 210, 200))
    d.text((44, 270), "Acompanhe status geral, UF e pendências documentais do Site Book.", fill=INK, font=font)
    d.text((44, 310), "Use os filtros Projeto / Status / Busca para achar o site.", fill=MUTED, font=font_s)
    im.save(path)
    return path


def _fig_documentacao() -> Path:
    path = FIG / "02-documentacao.png"
    im = Image.new("RGB", (1100, 560), BG)
    d = ImageDraw.Draw(im)
    font_t = _font(26)
    font = _font(16)
    d.rectangle((0, 0, 1100, 64), fill=GREEN)
    d.text((24, 18), "Documentação — checklist do Site Book", fill=(255, 255, 255), font=font_t)
    d.text((24, 90), "Cada linha = um site. Cada coluna = documento esperado.", fill=MUTED, font=font)
    headers = ["END_ID", "Contrato", "Lic. Urb.", "RCU", "NTP", "RFI"]
    x0, y0 = 24, 140
    widths = [180, 140, 140, 140, 140, 140]
    # header row
    x = x0
    for h, w in zip(headers, widths):
        d.rectangle((x, y0, x + w, y0 + 40), fill=SAGE)
        d.text((x + 12, y0 + 10), h, fill=(255, 255, 255), font=font)
        x += w
    rows = [
        ("MGIAN_0001T", "OK", "OK", "OK", "OK", "PENDENTE"),
        ("RJRSD_001T", "OK", "PENDENTE", "PENDENTE", "PENDENTE", "PENDENTE"),
        ("ESCNA_0001T", "OK", "OK", "PENDENTE", "PENDENTE", "PENDENTE"),
    ]
    y = y0 + 40
    for end_id, *sts in rows:
        vals = [end_id] + list(sts)
        x = x0
        for i, (val, w) in enumerate(zip(vals, widths)):
            d.rectangle((x, y, x + w, y + 48), fill=(255, 255, 255), outline=(210, 215, 210))
            if i == 0:
                d.text((x + 12, y + 14), val, fill=INK, font=font)
            else:
                cor = OK if val == "OK" else PEND
                d.rounded_rectangle((x + 20, y + 10, x + w - 20, y + 38), radius=8, fill=cor)
                d.text((x + 40, y + 14), val, fill=(255, 255, 255), font=font)
            x += w
        y += 48
    d.text(
        (24, 500),
        "Ao anexar o arquivo, fica OK. Apagar o último arquivo volta a PENDENTE.",
        fill=INK,
        font=font,
    )
    im.save(path)
    return path


def _fig_site() -> Path:
    path = FIG / "03-site-detalhe.png"
    im = Image.new("RGB", (1100, 480), BG)
    d = ImageDraw.Draw(im)
    font_t = _font(26)
    font = _font(16)
    d.rectangle((0, 0, 1100, 64), fill=GREEN)
    d.text((24, 18), "Ficha do site — etapas + anexos", fill=(255, 255, 255), font=font_t)
    d.rounded_rectangle((24, 90, 520, 440), radius=12, fill=(255, 255, 255), outline=(200, 210, 200))
    d.text((44, 110), "Etapas do roll-out", fill=GREEN, font=font_t)
    for i, nome in enumerate(["Contrato", "Lic. urbanístico", "RCU", "NTP", "RFI"]):
        yy = 170 + i * 48
        d.ellipse((50, yy, 74, yy + 24), fill=OK if i < 3 else PEND)
        d.text((90, yy + 2), nome, fill=INK, font=font)
    d.rounded_rectangle((560, 90, 1076, 440), radius=12, fill=(255, 255, 255), outline=(200, 210, 200))
    d.text((580, 110), "Checklist documental", fill=GREEN, font=font_t)
    d.text((580, 170), "1. Clique em PENDENTE / OK (abre a caixinha)", fill=MUTED, font=font)
    d.text((580, 210), "2. Arraste o arquivo — fica OK", fill=MUTED, font=font)
    d.text((580, 250), "3. Clique no nome: Abrir, Baixar ou Apagar", fill=MUTED, font=font)
    d.text((580, 310), "Quando tudo estiver OK → gere o Site Book", fill=INK, font=font)
    im.save(path)
    return path


def gerar_manual() -> Path:
    try:
        return _gerar_manual()
    except OSError:
        if OUT.is_file():
            return OUT
        raise


def _gerar_manual() -> Path:
    FIG.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    figs = [_fig_dashboard(), _fig_documentacao(), _fig_site()]
    c = canvas.Canvas(str(OUT), pagesize=A4)
    w, h = A4

    # Capa
    if LOGO.is_file():
        c.drawImage(ImageReader(str(LOGO)), 2.2 * cm, h - 4.2 * cm, width=7 * cm, height=2.6 * cm, mask="auto")
    c.setFillColorRGB(0, 0.3, 0.2)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(2.2 * cm, h - 5.5 * cm, NOME)
    c.setFont("Helvetica", 12)
    c.setFillColorRGB(0.2, 0.2, 0.2)
    c.drawString(2.2 * cm, h - 6.3 * cm, f"Manual do usuário — {VERSAO}")
    c.drawString(2.2 * cm, h - 7.1 * cm, "Roll-out TIM × Vortech · Documentação · Site Book")
    c.setFont("Helvetica", 10)
    c.drawString(2.2 * cm, h - 8.2 * cm, "Como iniciar: clique no atalho Vortech Sites da Área de Trabalho")
    y = h - 9.5 * cm
    bullets = [
        "Cockpit Executivo — visão semanal do roll-out (status, UF, pendências).",
        "Sites — lista e ficha com etapas e observações.",
        "Documentação — checklist OK / PENDENTE por site (base do Site Book).",
        "Importar — Tabela geral .xlsx (upsert por END_ID; legado TIM opcional).",
        "Site Book — pacote ZIP com a documentação anexada do site.",
    ]
    for b in bullets:
        c.drawString(2.4 * cm, y, "•  " + b)
        y -= 0.55 * cm
    c.showPage()

    titulos = [
        "1. Cockpit Executivo",
        "2. Aba Documentação (checklist do Site Book)",
        "3. Ficha do site — anexar e acompanhar",
    ]
    textos = [
        "No Cockpit Executivo você vê totais por status e quantos sites ainda têm documentos faltando. "
        "Clique em um cartão ou use Sites para abrir a lista.",
        "A aba Documentação lista OK / PENDENTE por site. "
        "Clique no badge: arraste o arquivo (fica OK). Clique no nome do arquivo para Abrir, Baixar ou Apagar. "
        "Sem arquivo, o item volta a PENDENTE.",
        "A ficha Abrir (Sites) é só cadastro/rollout. Comprovantes ficam na aba "
        "Documentação. Quando o checklist obrigatório estiver OK, gere o Site Book.",
    ]
    for titulo, texto, fig in zip(titulos, textos, figs):
        c.setFillColorRGB(0, 0.3, 0.2)
        c.setFont("Helvetica-Bold", 14)
        c.drawString(2 * cm, h - 2 * cm, titulo)
        c.setFillColorRGB(0.15, 0.15, 0.15)
        c.setFont("Helvetica", 10)
        # wrap simples
        words = texto.split()
        line, yy = "", h - 2.8 * cm
        for word in words:
            trial = (line + " " + word).strip()
            if c.stringWidth(trial, "Helvetica", 10) > w - 4 * cm:
                c.drawString(2 * cm, yy, line)
                yy -= 0.45 * cm
                line = word
            else:
                line = trial
        if line:
            c.drawString(2 * cm, yy, line)
            yy -= 0.6 * cm
        c.drawImage(ImageReader(str(fig)), 1.5 * cm, 2.2 * cm, width=18 * cm, height=yy - 2.5 * cm, preserveAspectRatio=True, anchor="c")
        c.showPage()

    c.setFont("Helvetica-Bold", 14)
    c.setFillColorRGB(0, 0.3, 0.2)
    c.drawString(2 * cm, h - 2 * cm, "4. ZIP para outros PCs")
    c.setFont("Helvetica", 10)
    c.setFillColorRGB(0.15, 0.15, 0.15)
    for i, line in enumerate(
        [
            f"O pacote oficial é Vortech-Sites-{VERSAO}.zip (gerado por atualizar_zip.py).",
            "Inclui a base data/vortech.db — o colaborador abre com os mesmos sites.",
            "Extraia o ZIP e dê dois cliques em iniciar.bat (Python 3 com internet só na 1ª instalação).",
        ]
    ):
        c.drawString(2 * cm, h - 3 * cm - i * 0.55 * cm, line)
    c.save()
    return OUT


if __name__ == "__main__":
    print(gerar_manual())
