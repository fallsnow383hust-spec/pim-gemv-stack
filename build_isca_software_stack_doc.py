from __future__ import annotations

import math
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(r"C:\pim_gemv")
OUT_DIR = ROOT / "output"
ASSET_DIR = ROOT / "tmp" / "docx_assets"
OUT_DIR.mkdir(parents=True, exist_ok=True)
ASSET_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT = OUT_DIR / "ISCA_PIM_GEMV_软件栈_Lowering与Trace方法学设计.docx"


# compact_reference_guide preset + named overrides
PAGE_W_IN = 8.5
PAGE_H_IN = 11.0
MARGIN_IN = 1.0
CONTENT_DXA = 9360
TABLE_INDENT_DXA = 120
BODY_FONT = "Calibri"
CJK_FONT = "Microsoft YaHei"
CODE_FONT = "Consolas"
BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = "0B2545"
MUTED = "5F6B76"
LIGHT_BLUE = "E8EEF5"
LIGHT_GRAY = "F2F4F7"
CALLOUT = "F4F6F9"
GOLD = "7A5A00"
RISK = "9B1C1C"
GRID = "C9D2DC"
WHITE = "FFFFFF"


def rgb(hex_color: str) -> RGBColor:
    return RGBColor.from_string(hex_color)


def pil_color(hex_color: str) -> str:
    return hex_color if hex_color.startswith("#") else "#" + hex_color


def set_run_font(run, name=BODY_FONT, size=None, color=None, bold=None, italic=None, east_asia=CJK_FONT):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), name)
    rfonts.set(qn("w:hAnsi"), name)
    rfonts.set(qn("w:eastAsia"), east_asia)
    if size is not None:
        run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = rgb(color)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def set_cell_shading(cell, fill: str):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = tcpr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tcpr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120):
    tc = cell._tc
    tcpr = tc.get_or_add_tcPr()
    tc_mar = tcpr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tcpr.append(tc_mar)
    for m, v in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{m}"))
        if node is None:
            node = OxmlElement(f"w:{m}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(v))
        node.set(qn("w:type"), "dxa")


def set_table_borders(table, color=GRID, size=5):
    tblpr = table._tbl.tblPr
    borders = tblpr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tblpr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = borders.find(qn(f"w:{edge}"))
        if tag is None:
            tag = OxmlElement(f"w:{edge}")
            borders.append(tag)
        tag.set(qn("w:val"), "single")
        tag.set(qn("w:sz"), str(size))
        tag.set(qn("w:space"), "0")
        tag.set(qn("w:color"), color)


def set_table_geometry(table, widths_dxa, indent_dxa=TABLE_INDENT_DXA):
    assert sum(widths_dxa) == CONTENT_DXA, (widths_dxa, sum(widths_dxa))
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl = table._tbl
    tblpr = tbl.tblPr
    tblw = tblpr.find(qn("w:tblW"))
    if tblw is None:
        tblw = OxmlElement("w:tblW")
        tblpr.append(tblw)
    tblw.set(qn("w:w"), str(CONTENT_DXA))
    tblw.set(qn("w:type"), "dxa")
    tblind = tblpr.find(qn("w:tblInd"))
    if tblind is None:
        tblind = OxmlElement("w:tblInd")
        tblpr.append(tblind)
    tblind.set(qn("w:w"), str(indent_dxa))
    tblind.set(qn("w:type"), "dxa")
    grid = tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        trpr = row._tr.get_or_add_trPr()
        cant = OxmlElement("w:cantSplit")
        trpr.append(cant)
        for idx, cell in enumerate(row.cells):
            tcpr = cell._tc.get_or_add_tcPr()
            tcw = tcpr.find(qn("w:tcW"))
            if tcw is None:
                tcw = OxmlElement("w:tcW")
                tcpr.append(tcw)
            tcw.set(qn("w:w"), str(widths_dxa[idx]))
            tcw.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    set_table_borders(table)


def mark_repeat_header(row):
    trpr = row._tr.get_or_add_trPr()
    hdr = OxmlElement("w:tblHeader")
    hdr.set(qn("w:val"), "true")
    trpr.append(hdr)


def add_hyperlink(paragraph, text: str, url: str, color=BLUE):
    part = paragraph.part
    rid = part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), rid)
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    c = OxmlElement("w:color")
    c.set(qn("w:val"), color)
    rpr.append(c)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rpr.append(u)
    rfonts = OxmlElement("w:rFonts")
    rfonts.set(qn("w:ascii"), BODY_FONT)
    rfonts.set(qn("w:hAnsi"), BODY_FONT)
    rfonts.set(qn("w:eastAsia"), CJK_FONT)
    rpr.append(rfonts)
    run.append(rpr)
    t = OxmlElement("w:t")
    t.text = text
    run.append(t)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def add_page_number(paragraph):
    run = paragraph.add_run("第 ")
    set_run_font(run, size=9, color=MUTED)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    r = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), MUTED)
    rpr.append(color)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), "18")
    rpr.append(sz)
    r.append(rpr)
    t = OxmlElement("w:t")
    t.text = "1"
    r.append(t)
    fld.append(r)
    paragraph._p.append(fld)
    run2 = paragraph.add_run(" 页")
    set_run_font(run2, size=9, color=MUTED)


def add_custom_numbering(doc):
    numbering = doc.part.numbering_part.element
    existing_abs = [int(x.get(qn("w:abstractNumId"))) for x in numbering.findall(qn("w:abstractNum"))]
    existing_num = [int(x.get(qn("w:numId"))) for x in numbering.findall(qn("w:num"))]
    next_abs = max(existing_abs, default=0) + 1
    next_num = max(existing_num, default=0) + 1

    def make(kind: str, abs_id: int, num_id: int):
        abstract = OxmlElement("w:abstractNum")
        abstract.set(qn("w:abstractNumId"), str(abs_id))
        multi = OxmlElement("w:multiLevelType")
        multi.set(qn("w:val"), "singleLevel")
        abstract.append(multi)
        lvl = OxmlElement("w:lvl")
        lvl.set(qn("w:ilvl"), "0")
        start = OxmlElement("w:start")
        start.set(qn("w:val"), "1")
        lvl.append(start)
        numfmt = OxmlElement("w:numFmt")
        numfmt.set(qn("w:val"), "bullet" if kind == "bullet" else "decimal")
        lvl.append(numfmt)
        lvltext = OxmlElement("w:lvlText")
        lvltext.set(qn("w:val"), "•" if kind == "bullet" else "%1.")
        lvl.append(lvltext)
        suff = OxmlElement("w:suff")
        suff.set(qn("w:val"), "tab")
        lvl.append(suff)
        ppr = OxmlElement("w:pPr")
        tabs = OxmlElement("w:tabs")
        tab = OxmlElement("w:tab")
        tab.set(qn("w:val"), "num")
        tab.set(qn("w:pos"), "540")
        tabs.append(tab)
        ppr.append(tabs)
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), "540")
        ind.set(qn("w:hanging"), "270")
        ppr.append(ind)
        spacing = OxmlElement("w:spacing")
        spacing.set(qn("w:after"), "80")
        spacing.set(qn("w:line"), "300")
        spacing.set(qn("w:lineRule"), "auto")
        ppr.append(spacing)
        lvl.append(ppr)
        rpr = OxmlElement("w:rPr")
        fonts = OxmlElement("w:rFonts")
        fonts.set(qn("w:ascii"), BODY_FONT)
        fonts.set(qn("w:hAnsi"), BODY_FONT)
        fonts.set(qn("w:eastAsia"), CJK_FONT)
        rpr.append(fonts)
        lvl.append(rpr)
        abstract.append(lvl)
        numbering.append(abstract)
        num = OxmlElement("w:num")
        num.set(qn("w:numId"), str(num_id))
        aid = OxmlElement("w:abstractNumId")
        aid.set(qn("w:val"), str(abs_id))
        num.append(aid)
        numbering.append(num)

    make("bullet", next_abs, next_num)
    make("decimal", next_abs + 1, next_num + 1)
    return next_num, next_num + 1


def apply_num(paragraph, num_id):
    ppr = paragraph._p.get_or_add_pPr()
    numpr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    numid = OxmlElement("w:numId")
    numid.set(qn("w:val"), str(num_id))
    numpr.append(ilvl)
    numpr.append(numid)
    ppr.append(numpr)


def configure_styles(doc):
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = BODY_FONT
    normal.font.size = Pt(11)
    normal.font.color.rgb = rgb("1F2933")
    normal._element.rPr.rFonts.set(qn("w:ascii"), BODY_FONT)
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), BODY_FONT)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.25
    normal.paragraph_format.widow_control = True

    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 18, 10),
        ("Heading 2", 13, BLUE, 14, 7),
        ("Heading 3", 12, DARK_BLUE, 10, 5),
    ):
        st = styles[name]
        st.font.name = BODY_FONT
        st._element.rPr.rFonts.set(qn("w:ascii"), BODY_FONT)
        st._element.rPr.rFonts.set(qn("w:hAnsi"), BODY_FONT)
        st._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
        st.font.size = Pt(size)
        st.font.bold = True
        st.font.color.rgb = rgb(color)
        st.paragraph_format.space_before = Pt(before)
        st.paragraph_format.space_after = Pt(after)
        st.paragraph_format.keep_with_next = True
        st.paragraph_format.keep_together = True

    if "Code Block" not in styles:
        st = styles.add_style("Code Block", 1)
    else:
        st = styles["Code Block"]
    st.font.name = CODE_FONT
    st._element.rPr.rFonts.set(qn("w:ascii"), CODE_FONT)
    st._element.rPr.rFonts.set(qn("w:hAnsi"), CODE_FONT)
    st._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
    st.font.size = Pt(9.2)
    st.font.color.rgb = rgb(INK)
    st.paragraph_format.left_indent = Inches(0.18)
    st.paragraph_format.right_indent = Inches(0.18)
    st.paragraph_format.space_before = Pt(4)
    st.paragraph_format.space_after = Pt(6)
    st.paragraph_format.line_spacing = 1.05

    if "Table Text" not in styles:
        st = styles.add_style("Table Text", 1)
    else:
        st = styles["Table Text"]
    st.font.name = BODY_FONT
    st._element.rPr.rFonts.set(qn("w:ascii"), BODY_FONT)
    st._element.rPr.rFonts.set(qn("w:hAnsi"), BODY_FONT)
    st._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
    st.font.size = Pt(9.4)
    st.paragraph_format.space_before = Pt(0)
    st.paragraph_format.space_after = Pt(2)
    st.paragraph_format.line_spacing = 1.08


def shade_paragraph(paragraph, fill=LIGHT_GRAY):
    ppr = paragraph._p.get_or_add_pPr()
    shd = ppr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        ppr.append(shd)
    shd.set(qn("w:fill"), fill)
    borders = ppr.find(qn("w:pBdr"))
    if borders is None:
        borders = OxmlElement("w:pBdr")
        ppr.append(borders)
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "12")
    left.set(qn("w:space"), "8")
    left.set(qn("w:color"), BLUE)
    borders.append(left)


def add_para(doc, text="", bold_prefix=None, italic=False, align=None, after=None, keep=False):
    p = doc.add_paragraph()
    if bold_prefix and text.startswith(bold_prefix):
        r1 = p.add_run(bold_prefix)
        set_run_font(r1, bold=True)
        r2 = p.add_run(text[len(bold_prefix):])
        set_run_font(r2, italic=italic)
    else:
        r = p.add_run(text)
        set_run_font(r, italic=italic)
    if align is not None:
        p.alignment = align
    if after is not None:
        p.paragraph_format.space_after = Pt(after)
    if keep:
        p.paragraph_format.keep_with_next = True
    return p


def add_bullet(doc, text, bullet_id):
    p = doc.add_paragraph()
    apply_num(p, bullet_id)
    r = p.add_run(text)
    set_run_font(r)
    return p


def add_number(doc, text, number_id):
    p = doc.add_paragraph()
    apply_num(p, number_id)
    r = p.add_run(text)
    set_run_font(r)
    return p


def add_code(doc, code: str):
    p = doc.add_paragraph(style="Code Block")
    p.paragraph_format.keep_together = True
    shade_paragraph(p, LIGHT_GRAY)
    r = p.add_run(code)
    set_run_font(r, name=CODE_FONT, size=9.2, color=INK)
    return p


def add_equation(doc, text: str):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.keep_together = True
    r = p.add_run(text)
    set_run_font(r, name="Cambria Math", east_asia=CJK_FONT, size=11.5, color=INK, italic=True)
    return p


def add_callout(doc, label: str, text: str, fill=CALLOUT, accent=BLUE):
    table = doc.add_table(rows=1, cols=1)
    # This single-row layout table is also its own accessible label/value row.
    # Marking it as a header prevents assistive tools from seeing an anonymous
    # data table while preserving the compact callout rendering.
    mark_repeat_header(table.rows[0])
    set_table_geometry(table, [CONTENT_DXA])
    cell = table.cell(0, 0)
    set_cell_shading(cell, fill)
    p = cell.paragraphs[0]
    p.style = doc.styles["Normal"]
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(label + "  ")
    set_run_font(r, bold=True, color=accent)
    r2 = p.add_run(text)
    set_run_font(r2)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)


def add_table(doc, headers, rows, widths_dxa, font_size=9.2):
    table = doc.add_table(rows=1, cols=len(headers))
    hdr = table.rows[0]
    mark_repeat_header(hdr)
    for i, h in enumerate(headers):
        cell = hdr.cells[i]
        set_cell_shading(cell, LIGHT_BLUE)
        p = cell.paragraphs[0]
        p.style = doc.styles["Table Text"]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(h)
        set_run_font(r, size=font_size, bold=True, color=INK)
    for row in rows:
        cells = table.add_row().cells
        for i, value in enumerate(row):
            p = cells[i].paragraphs[0]
            p.style = doc.styles["Table Text"]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if len(str(value)) > 18 else WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(str(value))
            set_run_font(r, size=font_size)
    set_table_geometry(table, widths_dxa)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)
    return table


def load_font(size, bold=False):
    candidates = [
        Path(r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
        Path(r"C:\Windows\Fonts\arial.ttf"),
    ]
    for path in candidates:
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def rounded_box(draw, xy, fill, outline, text, font, text_fill=INK, radius=18, width=3):
    draw.rounded_rectangle(xy, radius=radius, fill=pil_color(fill), outline=pil_color(outline), width=width)
    left, top, right, bottom = xy
    box = draw.multiline_textbbox((0, 0), text, font=font, spacing=6, align="center")
    tw, th = box[2] - box[0], box[3] - box[1]
    draw.multiline_text(((left + right - tw) / 2, (top + bottom - th) / 2), text, font=font, fill=pil_color(text_fill), spacing=6, align="center")


def arrow(draw, start, end, fill=BLUE, width=5):
    draw.line([start, end], fill=pil_color(fill), width=width)
    x2, y2 = end
    x1, y1 = start
    ang = math.atan2(y2 - y1, x2 - x1)
    length = 15
    for delta in (2.55, -2.55):
        a = ang + delta
        draw.line([end, (x2 + length * math.cos(a), y2 + length * math.sin(a))], fill=pil_color(fill), width=width)


def make_stack_diagram(path: Path):
    # Leave a dedicated annotation gutter on the right.  The earlier 1600 px
    # canvas let Word scale the figure correctly, but clipped several long
    # Chinese/English annotations at the bitmap edge.
    img = Image.new("RGB", (1900, 980), pil_color(WHITE))
    d = ImageDraw.Draw(img)
    title = load_font(42, bold=True)
    font = load_font(28, bold=True)
    small = load_font(23)
    d.text((70, 35), "面向共享虚拟内存的 PIM-BLAS 软件栈", font=title, fill=pil_color(INK))
    labels = [
        ("真实 LLM / BLAS-like API", "算子语义与真实调用顺序"),
        ("Eligibility + Normalization", "batch/shape/layout/alpha-beta 判定"),
        ("Persistent Weight Packer", "AiM-style tile-major 权重布局"),
        ("PIMPlan Compiler", "layout / schedule / epilogue / offsets"),
        ("Runtime Executor", "绑定实际 VA，执行静态 intrinsic loop"),
        ("VA-based PIM ISA", "MatrixVA / VectorVA / ResultVA + TILECFG"),
        ("Page-size-aware Translation", "4KB / 2MB / 1GB / mixed mappings"),
    ]
    y = 115
    for i, (main, sub) in enumerate(labels):
        fill = "E8EEF5" if i not in (4, 6) else ("FFF6D8" if i == 4 else "E8F3EC")
        outline = BLUE if i != 6 else "2D7A4D"
        rounded_box(d, (250, y, 1350, y + 90), fill, outline, main, font)
        d.text((1380, y + 24), sub, font=small, fill=pil_color(MUTED))
        if i < len(labels) - 1:
            arrow(d, (800, y + 90), (800, y + 126))
        y += 126
    img.save(path)


def make_tiling_diagram(path: Path):
    img = Image.new("RGB", (1600, 920), pil_color(WHITE))
    d = ImageDraw.Draw(img)
    title = load_font(40, bold=True)
    font = load_font(25, bold=True)
    small = load_font(21)
    d.text((70, 35), "逻辑 GEMV 到 32×32 PIM tile 的映射", font=title, fill=pil_color(INK))
    d.text((80, 110), "W[M,K]：模型权重", font=font, fill=pil_color(DARK_BLUE))
    x0, y0, cw, ch = 120, 170, 145, 105
    for m in range(4):
        for k in range(5):
            fill = "DCEAF6" if (m + k) % 2 == 0 else "EEF4F9"
            d.rectangle((x0 + k*cw, y0 + m*ch, x0 + (k+1)*cw, y0 + (m+1)*ch), fill=pil_color(fill), outline=pil_color(GRID), width=2)
            d.text((x0 + k*cw + 26, y0 + m*ch + 31), f"W[{m},{k}]", font=small, fill=pil_color(INK))
    d.text((x0, y0 + 4*ch + 15), "m-block（输出维）", font=small, fill=pil_color(MUTED))
    d.text((x0 + 5*cw + 12, y0 + 160), "k-block\n（归约维）", font=small, fill=pil_color(MUTED))
    arrow(d, (890, 355), (1040, 355))
    rounded_box(d, (1060, 225, 1500, 485), "F4F6F9", BLUE,
                "Pack + transpose\nWp[kb][mb]\n32×32 BF16", font)
    d.text((80, 690), "运行时 tile operation", font=font, fill=pil_color(DARK_BLUE))
    rounded_box(d, (120, 745, 465, 855), "FFF6D8", GOLD, "x[kb]\n1×32 BF16", font)
    d.text((495, 775), "×", font=load_font(42, bold=True), fill=pil_color(INK))
    rounded_box(d, (565, 745, 940, 855), "E8EEF5", BLUE, "Wp[kb][mb]\n32×32 BF16", font)
    d.text((970, 775), "→", font=load_font(42, bold=True), fill=pil_color(INK))
    rounded_box(d, (1050, 745, 1480, 855), "E8F3EC", "2D7A4D", "partial y[mb]\n1×32 FP32 acc", font)
    img.save(path)


def make_trace_diagram(path: Path):
    img = Image.new("RGB", (1600, 940), pil_color(WHITE))
    d = ImageDraw.Draw(img)
    title = load_font(40, bold=True)
    font = load_font(25, bold=True)
    small = load_font(21)
    d.text((70, 35), "同一 PIMPlan 的三后端与可辩护 trace 生成", font=title, fill=pil_color(INK))
    rounded_box(d, (520, 120, 1080, 225), "E8EEF5", BLUE, "PIMPlan\n同一 tile 集合与调度策略", font)
    starts = [(160, 380), (625, 380), (1090, 380)]
    labels = [
        ("CPU Reference", "数值正确性\n不进入性能 trace"),
        ("Trace Backend", "真实 VA + PIM events\n过滤 shadow execution"),
        ("gem5 / ISA", "功能与时序模型\n页表和 PTW 真实执行"),
    ]
    colors = [("F4F6F9", MUTED), ("FFF6D8", GOLD), ("E8F3EC", "2D7A4D")]
    for (x, y), (main, sub), (fill, outline) in zip(starts, labels, colors):
        arrow(d, (800, 225), (x + 170, y))
        rounded_box(d, (x, y, x + 340, y + 125), fill, outline, main, font)
        d.multiline_text((x + 50, y + 145), sub, font=small, fill=pil_color(MUTED), spacing=8, align="center")
    rounded_box(d, (350, 680, 1250, 800), "EEF4F9", BLUE,
                "Merged architectural trace\nCPU memory refs + PIM ISA events + VM_MAP/PROMOTE/DEMOTE", font)
    arrow(d, (795, 580), (795, 680))
    d.text((420, 840), "页面大小与物理映射由模拟器/OS 决定，而不是由 lowering 写死。", font=small, fill=pil_color(RISK))
    img.save(path)


def add_figure(doc, path: Path, caption: str, width=6.45):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    r = p.add_run()
    inline_shape = r.add_picture(str(path), width=Inches(width))
    # python-docx does not expose alt text directly, but Word stores it on
    # wp:docPr.  Use the human-readable caption rather than a filename.
    inline_shape._inline.docPr.set("descr", caption)
    inline_shape._inline.docPr.set("title", path.stem.replace("_", " "))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(8)
    cap.paragraph_format.keep_together = True
    rr = cap.add_run(caption)
    set_run_font(rr, size=9, color=MUTED, italic=True)


def setup_document():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Inches(PAGE_W_IN)
    sec.page_height = Inches(PAGE_H_IN)
    sec.top_margin = Inches(MARGIN_IN)
    sec.bottom_margin = Inches(MARGIN_IN)
    sec.left_margin = Inches(MARGIN_IN)
    sec.right_margin = Inches(MARGIN_IN)
    sec.header_distance = Inches(0.492)
    sec.footer_distance = Inches(0.492)
    sec.different_first_page_header_footer = True
    configure_styles(doc)
    bullet_id, number_id = add_custom_numbering(doc)

    header = sec.header
    hp = header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    hp.paragraph_format.space_after = Pt(0)
    hr = hp.add_run("PIM-GEMV 地址翻译预取 | 软件栈、Lowering 与 Trace 方法学")
    set_run_font(hr, size=8.5, color=MUTED)

    footer = sec.footer
    fp = footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    fp.paragraph_format.space_before = Pt(0)
    fp.paragraph_format.space_after = Pt(0)
    r = fp.add_run("ISCA Research Design Note  |  ")
    set_run_font(r, size=9, color=MUTED)
    add_page_number(fp)
    return doc, bullet_id, number_id


def heading(doc, text, level=1, page_break=False):
    p = doc.add_paragraph(text, style=f"Heading {level}")
    if page_break:
        p.paragraph_format.page_break_before = True
    return p


def build_document():
    stack_img = ASSET_DIR / "software_stack.png"
    tiling_img = ASSET_DIR / "lowering_tiling.png"
    trace_img = ASSET_DIR / "trace_pipeline.png"
    make_stack_diagram(stack_img)
    make_tiling_diagram(tiling_img)
    make_trace_diagram(trace_img)

    doc, bullet_id, number_id = setup_document()
    sec = doc.sections[0]

    # Cover / masthead
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(18)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run("ISCA 论文技术设计备忘录")
    set_run_font(r, size=11, color=BLUE, bold=True)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(7)
    r = p.add_run("面向 LLM 推理的 DDR5-AiM PIM-GEMV\n软件栈、ISA Lowering 与可信 Trace 方法学")
    set_run_font(r, size=24, color=INK, bold=True)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(18)
    r = p.add_run("从 BLAS/BLIS/CUTLASS/AiM 设计原则到多页面大小地址翻译评估")
    set_run_font(r, size=13.5, color=MUTED)

    metadata = [
        ("目标", "为 ISCA 投稿建立可辩护的软件栈与 trace 生成方法学"),
        ("硬件基线", "SK hynix AiM-like PIM，集成于 DDR5 共享内存系统"),
        ("ISA 基线", "PIM_GEMV 直接接收矩阵、向量和结果的虚拟基地址"),
        ("数值语义", "BF16 输入/输出，FP32 累加；最大 1×32 与 32×32 tile"),
        ("页面模型", "4KB、2MB、1GB 及混合映射；lowering 对 page size 无感知"),
        ("文档状态", "研究设计工作稿，2026-08-30"),
    ]
    for label, value in metadata:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(3)
        r1 = p.add_run(label + "：")
        set_run_font(r1, bold=True, color=DARK_BLUE)
        r2 = p.add_run(value)
        set_run_font(r2)

    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    add_callout(doc, "核心建议", "不要只写一个离线双重循环生成器。应实现一个小而完整的 PIM-BLAS Runtime：真实 LLM 调用产生 operator stream，初始化阶段构建 PIMPlan，运行阶段绑定真实 VA 并通过同一计划驱动 reference、trace 与 ISA/gem5 三种后端。")

    doc.add_page_break()

    heading(doc, "执行摘要", 1)
    add_para(doc, "本设计的目标不是把 BLIS 或 CUTLASS 移植到 PIM，也不是把软件栈包装成论文的主要硬件创新。目标是建立一条可信、可复现、与 translation predictor 解耦的证据链：真实模型决定算子调用顺序；BLAS-like 接口定义数学语义；AiM-style runtime 决定权重 packing 与 tile 调度；实际进程分配产生 VA；PIM ISA 定义每条 coarse-grained operation 的地址 footprint；最后由页表和地址翻译机制决定页面覆盖。")
    add_bullet(doc, "软件接口完整：接受 transpose、shape、stride、alpha 和 beta；PIM 快速路径只支持明确的 LLM decode 子集，其余情况正规化或回退。", bullet_id)
    add_bullet(doc, "权重布局可信：主实验采用模型初始化时的一次性 AiM-style persistent packing，而不是保留普通 row-major stride 来人为增加跨页数。", bullet_id)
    add_bullet(doc, "调度可信：支持 activation-stationary、output-stationary 和 bounded output-stationary；默认选择只依据 vector-buffer、accumulator 和 command 成本，不使用 TLB/predictor 信息。", bullet_id)
    add_bullet(doc, "trace 可信：由真实 PyTorch/ONNX decoder 调用同一个 PIMPlan 产生；PIM 事件记录运行时 VA，shadow CPU execution 的访存被过滤。", bullet_id)
    add_bullet(doc, "页面大小解耦：软件只描述虚拟字节范围，translation engine 根据实际 PTE/TLB 中的页面大小生成 4KB、2MB、1GB 或混合页面请求。", bullet_id)
    add_bullet(doc, "论文贡献清晰：主要贡献仍是 page-size-aware bulk translation preparation；软件栈作为 methodology 和 artifact 贡献，证明 trace 不是为 predictor 人工定制。", bullet_id)

    heading(doc, "阅读导航", 2)
    nav = [
        "第 1-2 节：问题边界与四类软件栈提供的设计依据",
        "第 3-5 节：PIM-BLAS 软件栈、PIMPlan 与具体 lowering/scheduling",
        "第 6-7 节：共享虚拟内存、混合页大小和真实 VA trace 生成",
        "第 8-10 节：评估方法、工程实施和审稿风险",
        "附录：具体 shape 示例、trace schema 和参考资料。",
    ]
    for item in nav:
        add_bullet(doc, item, bullet_id)

    # Let Section 1 follow the navigation naturally.  A forced page break here
    # previously stranded the final navigation bullet on an otherwise blank page.
    heading(doc, "1. 研究问题与设计边界", 1)
    heading(doc, "1.1 已确定的架构约束", 2)
    add_table(doc,
              ["维度", "当前设计决定", "对软件/trace 的直接影响"],
              [
                  ("系统", "DDR5 集成的 SK hynix AiM-like PIM", "不是 PCIe 独立设备；CPU 与 PIM 共享系统虚拟内存"),
                  ("ISA 地址", "A/X/Y 均为虚拟基地址", "运行时不暴露 PA；真实 PIM command 生成前完成翻译"),
                  ("计算粒度", "最大 1×32 vector 与 32×32 matrix", "一个大 GEMV 被确定性拆成二维 tile 集合"),
                  ("尾块", "valid_rows/valid_cols，仅表达不足 32 的边界", "不能把配置解释为任意可变计算粒度"),
                  ("精度", "BF16 输入/最终输出，FP32 累加", "trace 必须说明结果何时写回，但无需设计复杂 accumulator ISA"),
                  ("研究重点", "VA→PA 翻译准备/预取", "软件栈必须完整但不应抢走论文的主要硬件贡献"),
              ], [1500, 3000, 4860])

    heading(doc, "1.2 为什么软件栈与 trace 是关键风险", 2)
    add_para(doc, "新 PIM ISA 尚不存在真实硬件，也就不存在天然的“原生 PIM ISA trace”。因此审稿人不会要求你展示不可能存在的商品硬件 trace，但会要求回答：PIM instruction stream 是由真实应用、合理硬件约束和可复现 runtime 生成的，还是由作者观察到某种 VPN 规律后反向拼出来的。")
    add_callout(doc, "方法学红线", "不能先假定 predictor 擅长连续 VPN，再设计一个恰好连续的 tile order。lowering 的目标函数必须是数据搬运、buffer reuse、partial-sum traffic 和 command 开销；translation 只在后续评估中被观察。", fill="FFF4F4", accent=RISK)
    add_para(doc, "同时，trace 不能只含 PIM 事件。地址翻译结构与普通 CPU load/store 共用 DTLB、STLB、page-walk cache 和 PTW 资源，因此主实验需要保留 end-to-end decoder 中普通访存与 PIM translation burst 的竞争关系。")

    heading(doc, "1.3 明确不做什么", 2)
    for text in [
        "不宣称提出通用 BLAS 编译器；只实现 GEMV/Linear 的目标化前端与 lowering。",
        "不复制 AiMX 的 PCIe、DMA 和多卡运行时；只借鉴其算子、reshape、初始化期指令生成与调度结构。",
        "不把 accumulator register file、adder tree 或 DDR5 command timing 作为本论文主要创新。",
        "不让软件按 4KB 页面切 tile；page size 由运行时页表与硬件 translation 机制决定。",
        "不把 CPU BLAS/AMX 的微观 load/store trace 伪装成 PIM trace。",
    ]:
        add_bullet(doc, text, bullet_id)

    heading(doc, "2. BLAS、BLIS、CUTLASS 与 AiM：应借鉴什么", 1, page_break=True)
    add_para(doc, "四类软件栈处于不同抽象层。把它们简单混在一起会导致错误论证；正确做法是分别提取它们可支持本设计的部分。")
    add_table(doc,
              ["来源", "提供的约束/抽象", "在本设计中的角色", "不能据此声称"],
              [
                  ("BLAS", "GEMV 数学契约、transpose、leading dimension、incx/incy、alpha/beta", "定义用户可见 operator 语义和 fallback 条件", "BLAS 规定了 tile 顺序"),
                  ("BLIS", "object/context 分离；row-wise dotxf 与 column-wise axpyf 数据流；Level-3 packing/control tree", "借鉴布局正规化、kernel policy 和可替换调度", "BLIS control tree 直接实现本 PIM GEMV"),
                  ("CUTLASS", "problem shape、tile scheduler、K-mainloop、epilogue、datatype/layout policy", "定义 PIMPlan 的分层，而不是 GPU thread 映射", "GPU GEMM trace 可代表 PIM"),
                  ("AiM/AiMX", "framework operator、runtime reshape、初始化期 instruction generation、row/column tiling", "约束实际 PIM software stack 与 schedule 设计", "GDDR6 PCIe 细节应原样搬到 DDR5"),
              ], [1100, 3000, 2850, 2410])

    heading(doc, "2.1 BLAS：完整算子契约，而不是实现策略", 2)
    add_equation(doc, "y ← α · op(W) · x + β · y")
    add_para(doc, "BLAS GEMV 接口定义矩阵逻辑形状、是否转置、矩阵 leading dimension、输入/输出 vector stride 以及 alpha/beta。它允许底层实现采用任何合法优化。因此我们对外暴露 BLAS-like 语义，但只把满足 PIM fast-path 条件的实例 lower 到 PIM ISA。")
    add_bullet(doc, "LLM decode 常见快速路径：batch=1、dense BF16 weight、BF16 activation/output、alpha=1、beta=0 或 1。", bullet_id)
    add_bullet(doc, "非单位 stride、非目标 layout 或非常小的 shape：由 packer 正规化，或交给 CPU/GPU backend。", bullet_id)
    add_bullet(doc, "bias、activation 等 epilogue 可以作为可选融合；不得为了扩大工作范围强行塞进地址翻译主线。", bullet_id)

    heading(doc, "2.2 BLIS：两种 GEMV 数据流与布局正规化", 2)
    add_para(doc, "BLIS 的 GEMV 是 Level-2 operation，并不直接依赖 Level-3 GEMM control tree。其关键启示是：有效 row-wise matrix 更自然地执行 fused dot products，而有效 column-wise matrix 更自然地执行 fused AXPY 更新。二者正对应 PIM 中“保持输出 partial sum”和“保持 activation vector”两类数据流。")
    add_para(doc, "本设计借鉴 BLIS 的 object/context 思路：TensorDesc 描述 shape/stride/layout，PIMContext 描述硬件 tile、vector buffer 和 accumulator slots，PIMPlan 决定 blocking/packing/scheduling。这样软件可以支持多个合法 schedule，而不把某一个循环顺序硬编码成 ISA 语义。")

    heading(doc, "2.3 CUTLASS：scheduler-mainloop-epilogue 分层", 2)
    add_para(doc, "CUTLASS 主要面向 GEMM，但其层次化分解很有价值：kernel scheduler 负责输出 tile，collective mainloop 遍历 K tiles，epilogue 实现 alpha/beta、类型转换和输出。对 GEMV 而言，N 或 M 等于 1 只是退化问题；我们借用分层，不借用 GPU grid/warp 的具体执行轨迹。")
    add_code(doc, "PIMPlan = OutputTileScheduler\n        + KTileMainloop\n        + PIMEpilogue\n        + LayoutPolicy\n        + HardwareContext")

    heading(doc, "2.4 AiM/AiMX：最重要的工业依据", 2)
    add_para(doc, "SK hynix 公布的软件栈从 PyTorch/ONNX operator进入 AiM runtime；runtime负责 memory management、matrix reshape、AiM operation kernel和 instruction generation；驱动负责 allocator 与 instruction dispatch。AiMX 还明确在模型初始化阶段切分 weight matrix并生成 instruction stream，从而不在每个 token 的推理关键路径重复编译。")
    add_bullet(doc, "我们保留：framework operator、一次性 persistent packing、初始化期 plan 生成、运行期轻量绑定。", bullet_id)
    add_bullet(doc, "我们替换：PCIe DMA/device address → DDR5 shared-VM 下的普通用户 VA 与 CPU ISA intrinsic。", bullet_id)
    add_bullet(doc, "我们扩展：原 AiM instruction generator 输出设备 ISR；PIMPlan 输出 relative offsets 和 loop policy，运行时绑定 A/X/Y 的实际 VA。", bullet_id)

    add_figure(doc, stack_img, "图 1  提议的共享虚拟内存 PIM-BLAS 软件栈。页面大小和地址翻译位于 ISA 之后，不进入 lowering 决策。")

    heading(doc, "3. PIM-BLAS 软件栈总体设计", 1, page_break=True)
    heading(doc, "3.1 Framework/BLAS 前端", 2)
    add_para(doc, "软件栈提供两类入口。第一类是供研究 artifact 和传统程序使用的 BLAS-like C API；第二类是 PyTorch custom operator 或 ONNX Execution Provider，用于捕捉真实 LLM end-to-end 调用序列。二者最终构造相同的 GemvProblem。")
    add_code(doc, "struct GemvProblem {\n  DType storage = BF16;\n  DType accumulator = FP32;\n  int64_t M, K;\n  Transpose trans_w;\n  int64_t row_stride_w, col_stride_w;\n  int64_t incx, incy;\n  float alpha, beta;\n  void *W_va, *x_va, *y_va;\n};")

    heading(doc, "3.2 Eligibility 与正规化", 2)
    add_para(doc, "Eligibility selector 只判断该调用是否适合 PIM，不参与 translation optimization。建议条件按以下顺序检查：")
    elig = [
        "语义支持：dense GEMV/Linear，存储为 BF16，累加为 FP32；",
        "形状收益：decode 或小 batch，矩阵足够大，预估为 memory-bound；",
        "生命周期：权重在多个 token/请求间复用，packing 成本可摊销；",
        "布局可转换：weight 可在模型初始化期重排到 PIM layout；",
        "内存归属：相关 buffer 位于 PIM-capable DDR5 region，权限与一致性约束满足；",
        "不满足时回退：保留 CPU/GPU/普通 BLAS backend。",
    ]
    for e in elig:
        add_number(doc, e, number_id)

    heading(doc, "3.3 PIM-aware allocator 与 buffer 生命周期", 2)
    add_para(doc, "PIM-aware allocator 的职责不是选择页面大小，而是申请位于 PIM-capable DDR5 region 的虚拟内存，并向 OS/MC 提供必要的 placement attribute。每个 allocation 仍然是正常进程 VA，可由 4KB、2MB、1GB 或混合页面映射。")
    add_bullet(doc, "Weights：模型加载时分配、packing、touch，生命周期覆盖整个模型实例。", bullet_id)
    add_bullet(doc, "Activations/results：来自框架 allocator，可采用稳定复用的 buffer pool，保持真实 serving 行为。", bullet_id)
    add_bullet(doc, "Plan：保存相对 offset，而不是把第一次运行的绝对 VA 固化进不可重用指令文件。", bullet_id)
    add_bullet(doc, "Physical bank placement：由 PIM region allocator 或 PA→DRAM mapping完成；它与 page-size-aware translation 是不同问题，但论文必须明确假设。", bullet_id)

    heading(doc, "3.4 PIMPlan IR", 2)
    add_table(doc,
              ["字段组", "代表字段", "用途"],
              [
                  ("Problem", "M, K, alpha, beta, trans", "保留 BLAS 数学语义与 fallback 依据"),
                  ("Tile", "tile_k=32, tile_m=32, tail cfg", "确定一条 PIM_GEMV 的逻辑覆盖"),
                  ("Layout", "layout_id, tile strides, padding", "从 tile id 推导真实 matrix VA"),
                  ("Schedule", "AS/OS/BOS, group size G", "定义合法指令出现顺序"),
                  ("Accumulator", "FP32, first/last-K metadata", "说明内部 partial-sum 生命周期与最终 BF16 写回"),
                  ("Epilogue", "beta/bias/convert policy", "避免把非核心细节混入主 ISA"),
                  ("Offsets", "W/x/y relative offsets", "运行时绑定实际 VA；支持 ASLR 和 buffer reuse"),
                  ("Trace metadata", "layer/token/schedule IDs", "仅用于离线分析，不能提供给 predictor"),
              ], [1750, 3850, 3760])

    heading(doc, "3.5 Runtime executor", 2)
    add_para(doc, "AiMX 在初始化阶段生成宏指令；我们的共享 VM 版本更适合生成“静态 loop skeleton + relative offsets”。运行时 executor 加载常用 TILECFG，绑定当前 x/y VA，并在普通编译循环中发出 PIM intrinsic。这样同一个动态 PC 可以执行大量 tile，不会因离线展开而人为制造大量易预测 PC。")
    add_code(doc, "plan = CreatePIMGemvPlan(weight_desc, hw_context);   // model init\n...\nBind(plan, x_actual_va, y_actual_va);                  // each invocation\nExecute(plan, PIMIsaBackend);                          // emits PIM_GEMV")

    heading(doc, "4. 完整 GEMV 到 PIM_GEMV 的 Lowering", 1, page_break=True)
    heading(doc, "4.1 统一数学方向", 2)
    add_para(doc, "模型通常表示为 y=W·x，其中 W 的逻辑形状为 M×K、x 为 K×1、y 为 M×1；当前 PIM primitive却是 1×32 vector乘 32×32 matrix。为避免 ISA 同时处理多种方向，weight packer在模型初始化时将每个逻辑子块转置。")
    add_equation(doc, "Wp[kb, mb] = transpose(W[mb:mb+32, kb:kb+32])")
    add_equation(doc, "partial_y[mb] += x[kb] · Wp[kb, mb]")
    add_para(doc, "其中 mb遍历输出维 M，kb遍历归约维 K。最终一条 tile operation的输入/输出形状严格等于 ISA 的 1×32、32×32 和 1×32。")
    add_figure(doc, tiling_img, "图 2  模型权重 W[M,K] 的一次性 packing 与运行时 tile operation。")

    heading(doc, "4.2 指令数量和尾块", 2)
    add_equation(doc, "Mtiles = ceil(M/32),   Ktiles = ceil(K/32)")
    add_equation(doc, "Ninst = Mtiles × Ktiles")
    add_para(doc, "内部 tile全部采用相同配置；只有 M tail、K tail或二者同时存在时需要额外 TILECFG variant。因此一个 operator至多需要四类 valid_rows/valid_cols 组合，runtime可以缓存而不在每条指令前重新配置。")

    heading(doc, "4.3 Weight packing 格式", 2)
    add_para(doc, "主实验采用 tile-major、PIM-friendly 的 persistent layout。每个内部 32×32 BF16 tile占 2048 bytes；tile内部按照 DDR5-PIM datapath要求排列，tile之间按照选定 schedule policy 的自然访问顺序存放。")
    add_bullet(doc, "禁止把每个 2KB tile强制对齐到 4KB 页面；这会浪费空间并人为改变 translation pattern。", bullet_id)
    add_bullet(doc, "推荐仅使用 cache-line、DRAM burst或 PIM row所要求的最小 alignment。", bullet_id)
    add_bullet(doc, "tail可以零填充到完整 tile，并同时保留 valid_rows/valid_cols，便于功能检查和 footprint边界验证。", bullet_id)
    add_bullet(doc, "不同 schedule若需要不同 tile order，可以在初始化阶段生成对应 layout；所有 variant都必须公开并做 sensitivity。", bullet_id)

    heading(doc, "4.4 FP32 累加和 result_va", 2)
    add_para(doc, "FP32 partial sums由 PIM backend管理，result_va在每条 PIM_GEMV中保持可见，用于标识目标 output tile和提前验证最终写权限。第一条 K tile初始化内部 accumulator，中间 tile累加，最后一条将 FP32转换为 BF16并写入 result_va。")
    add_callout(doc, "边界控制", "这不是论文的 accumulator 创新。正文只需定义：何时建立状态、何时产生内存副作用、哪些 VA 需要读/写权限。MAC register数量、adder tree和内部 command sequence均归入 backend model。")

    heading(doc, "4.5 Lowering 伪代码", 2)
    add_code(doc, "Plan CreatePlan(W, M, K, hw) {\n  plan.MT = ceil_div(M, 32);\n  plan.KT = ceil_div(K, 32);\n  plan.layout = PackWeightsOnce(W, TileShape<32,32>);\n  plan.schedule = SelectSchedule(M, K, hw);   // no TLB inputs\n  plan.cfgs = BuildTailConfigs(M, K);\n  plan.offsets = BuildRelativeOffsets(plan.layout, plan.schedule);\n  return plan;\n}")

    heading(doc, "5. 调度策略：不能只有一个循环顺序", 1, page_break=True)
    heading(doc, "5.1 Activation-stationary（K-major）", 2)
    add_code(doc, "for kb in [0, Ktiles):\n  keep x[kb] in vector/global buffer\n  for mb in [0, Mtiles):\n    PIM_GEMV(Wp[kb][mb], x[kb], y[mb])")
    add_para(doc, "该顺序最大化一个 activation chunk在多个 output tiles上的复用，接近 AiM 所描述的“保持 global buffer”数据流。代价是 output partial sums数量大，accumulator不足时必须 spill或读写中间结果。")

    heading(doc, "5.2 Output-stationary（M-major）", 2)
    add_code(doc, "for mb in [0, Mtiles):\n  keep one FP32 output tile live\n  for kb in [0, Ktiles):\n    PIM_GEMV(Wp[kb][mb], x[kb], y[mb])\n  store BF16 y[mb]")
    add_para(doc, "该顺序保持 output partial sum，避免每个 K tile后写回中间结果；代价是相同 activation chunks在处理下一个 output tile时可能再次装入 vector buffer。")

    heading(doc, "5.3 推荐默认：bounded output-stationary", 2)
    add_code(doc, "for mb0 in range(0, Mtiles, G):\n  initialize G accumulators\n  for kb in [0, Ktiles):\n    load/bind x[kb]\n    for g in [0, min(G, Mtiles-mb0)):\n      PIM_GEMV(Wp[kb][mb0+g], x[kb], y[mb0+g])\n  write back G BF16 outputs")
    add_para(doc, "G等于硬件允许同时存活的 output accumulator slots，或由独立数据搬运 cost model在不发生 spill的范围内选择。它在 activation reuse和partial-sum residency之间给出可解释的折中。")
    add_table(doc,
              ["策略", "vector-buffer 复用", "partial-sum 状态", "适用场景", "主要风险"],
              [
                  ("AS / K-major", "最大", "可能大量并发或 spill", "vector load昂贵、accumulator多", "中间结果流量与状态容量"),
                  ("OS / M-major", "较低", "单个输出常驻", "accumulator少、强调数值与写回", "重复装入 activation"),
                  ("BOS / group G", "组内复用", "G个输出常驻", "推荐默认；受硬件容量约束", "需要公开 G 与 selector"),
              ], [1300, 1700, 2100, 2200, 2060])

    heading(doc, "5.4 独立于 TLB 的调度选择器", 2)
    add_equation(doc, "Cost = wV · VectorFills + wP · PartialSumSpills + wC · Commands")
    add_para(doc, "wV、wP、wC来自 AiM/DDR5 datapath和 controller参数。selector输入包括 M/K、vector-buffer容量、accumulator slots、tile layout和 command granularity；明确禁止输入 TLB miss、page size、predictor置信度或预计 VPN连续性。")
    add_bullet(doc, "Primary result：固定、公开的 analytical selector。", bullet_id)
    add_bullet(doc, "Sensitivity：强制 AS、OS 和多个 G值。", bullet_id)
    add_bullet(doc, "Ablation：保持同一 tile multiset，只改变出现顺序，隔离 temporal pattern影响。", bullet_id)
    add_bullet(doc, "可选未来工作：translation-aware scheduling必须单独标为软硬件协同扩展，不能混入主基线。", bullet_id)

    heading(doc, "6. 共享虚拟内存与多页面大小", 1, page_break=True)
    heading(doc, "6.1 软件输出的是 virtual byte footprint", 2)
    add_para(doc, "PIMPlan 和 ISA定义虚拟地址及其字节覆盖，不直接生成固定 4KB VPN列表。以 packed interior tile为例：matrix区域为2048 bytes，vector和result各64 bytes；若存在 stride/layout，则 footprint generator按配置生成多个虚拟区间。")
    add_code(doc, "Footprint(PIM_GEMV) = {\n  matrix: LayoutIntervals(matrix_va, valid_rows, valid_cols),\n  vector: [vector_va, vector_va + 2*valid_rows),\n  result: [result_va, result_va + 2*valid_cols)  // write permission\n}")

    heading(doc, "6.2 Page-size-aware translation", 2)
    add_para(doc, "translation engine消费虚拟区间，并根据当前地址空间实际映射将其覆盖为不同大小的 translation requests。混合页面支持意味着同一个 allocation甚至同一个 GEMV stream可同时遇到 base page和superpage。")
    add_number(doc, "并行查询或预测页面大小：参考 SEESAW 的 Translation Filter Table 思路，提前判断某个 VA region是否可能由superpage覆盖。", number_id)
    add_number(doc, "依据候选页面大小计算 page base和offset，查询对应 TLB或发起 page walk。", number_id)
    add_number(doc, "预测错误时回退/重放，不允许把错误页面大小产生的 PPN用于 PIM command。", number_id)
    add_number(doc, "同一 instruction内部以及相邻 instructions之间合并重复 translation，结果存入 PIM translation buffer。", number_id)
    add_number(doc, "所有 operand权限、present状态和映射稳定性确认后，非推测地发送 PIM command。", number_id)

    heading(doc, "6.3 SEESAW 的正确定位", 2)
    add_callout(doc, "重要澄清", "SEESAW 的主要目标是利用/预测 superpage信息优化 VIPT cache，并不是直接的 PIM translation prefetcher。可以借鉴其 early page-size prediction结构，但 bulk footprint生成、translation request合并和PIM启动条件仍然是本工作的设计。", fill="FFF6D8", accent=GOLD)

    heading(doc, "6.4 页面大小与 weight packing 解耦", 2)
    add_bullet(doc, "PIM tile按计算/DRAM granularity布局，而不是按页面边界布局。", bullet_id)
    add_bullet(doc, "OS可以用 4KB、2MB、1GB或 promotion/demotion后的混合页面支持同一个 packed allocation。", bullet_id)
    add_bullet(doc, "大页减少 translation数量，但不自动解决 bank placement；物理布局由 PIM allocator/PA mapping另行保证。", bullet_id)
    add_bullet(doc, "主张应写成“机制利用可用大页，同时在 base-page fallback下仍工作”，而不是“无需大页”或“大页解决了一切”。", bullet_id)

    heading(doc, "7. 可信 Trace 生成方法", 1, page_break=True)
    heading(doc, "7.1 同一个 PIMPlan 的三后端", 2)
    add_figure(doc, trace_img, "图 3  同一 PIMPlan 驱动 correctness、trace 和 full-system/ISA backend，避免三套实现漂移。")
    add_para(doc, "三后端必须共享同一 plan和offset生成代码。否则 reference、trace和simulator各自实现一遍循环，极易出现 tile order、tail或地址计算不一致，审稿人也难以复现。")

    heading(doc, "7.2 真实 VA，而不是公式伪造地址", 2)
    add_para(doc, "TraceBackend运行真实 framework/model：weight由 PIM allocator实际分配并完成 packing，x/y由框架或 buffer pool实际分配。每条 PIM event记录当次执行从寄存器/指针计算出的真实 VA。公式只生成相对 offset，不直接发明绝对地址。")
    add_bullet(doc, "ASLR、allocation alignment、buffer reuse和不同 layer间的 VA关系自然进入 trace。", bullet_id)
    add_bullet(doc, "为维持后续模型计算，可以执行 CPU shadow reference；其 load/store必须标记为 emulator-only并从体系结构 trace过滤。", bullet_id)
    add_bullet(doc, "在 gem5 backend中，自定义 PIM instruction直接实现功能语义，不需要 shadow execution。", bullet_id)

    heading(doc, "7.3 不能只记录 PIM 指令", 2)
    add_para(doc, "最终 architectural trace应合并三类事件：")
    add_bullet(doc, "普通 CPU memory references：用于研究 DTLB/STLB/PTW竞争和污染。", bullet_id)
    add_bullet(doc, "PIM ISA events：包含PC、ASID、cfg版本和三个 operand VA。", bullet_id)
    add_bullet(doc, "VM events：mmap/munmap、权限变化、promotion/demotion、shootdown epoch或模拟器需要的映射信息。", bullet_id)
    add_para(doc, "如果采用 full-system gem5，可直接由 OS页表决定映射；如果采用 trace-driven simulator，则必须重放 VM events或依据allocation map构建受控页表，不能只把VA右移12位当作VPN。")

    heading(doc, "7.4 建议的 trace schema", 2)
    add_table(doc,
              ["事件/字段", "示例", "是否供 predictor 使用"],
              [
                  ("PIM_OP", "seq, pc, asid, cfg_id, phase", "pc/asid/cfg可见；seq仅排序"),
                  ("Operands", "matrix_va, vector_va, result_va", "可见；为ISA架构状态"),
                  ("Tail", "valid_rows, valid_cols", "通过TILECFG可见"),
                  ("Analysis tags", "model, layer, token, mb, kb", "不可见；只用于离线归类"),
                  ("VM_MAP", "va_base, length, permissions, page policy", "由OS/MMU使用"),
                  ("PROMOTE/DEMOTE", "region, old/new page size, epoch", "用于重放混合页面变化"),
                  ("CPU_MEM", "pc, va, R/W, size, asid", "作为普通翻译请求"),
              ], [1800, 4300, 3260])

    heading(doc, "7.5 PC 与动态实例", 2)
    add_para(doc, "runtime应使用正常循环中的少量 PIM intrinsic，而不是在初始化时JIT展开成几万条不同PC的机器指令。不同tile通常共享同一个动态PC；mb/kb仅写入分析metadata。这样不会人为给PC-based predictor制造“一条PC只对应一个页面”的便利模式。")

    heading(doc, "7.6 Trace 生成工作流", 2)
    workflow = [
        "加载真实模型并将目标 Linear/MatMul节点替换为 PIM custom operator；",
        "模型初始化时分配并packing weights，生成PIMPlan；",
        "进入 decode ROI，启用CPU访存与VM event采集；",
        "每次operator调用绑定真实x/y VA，执行TraceBackend；",
        "发出PIM_OP后在屏蔽区进行shadow reference，维持功能正确；",
        "合并事件流，运行结构检查和数值检查；",
        "固定trace版本、model manifest、schedule policy和allocator seed，供后续模拟复现。",
    ]
    for item in workflow:
        add_number(doc, item, number_id)

    heading(doc, "8. 评估设计", 1, page_break=True)
    heading(doc, "8.1 Workload 组织", 2)
    add_para(doc, "主结果应来自端到端 autoregressive decode，而非单个孤立 GEMV。建议至少包含多种 hidden size、FFN expansion和attention结构的公开 Transformer/LLM，并覆盖以下线性层：")
    for item in [
        "Q/K/V projections 和 output projection；",
        "FFN gate/up/down projections；",
        "不同 token位置和连续多 token执行；",
        "batch=1为主，batch=2/4作为边界敏感性；",
        "prefill明确走GEMM fallback，不把非目标阶段强行包装成GEMV。",
    ]:
        add_bullet(doc, item, bullet_id)

    heading(doc, "8.2 比较对象", 2)
    add_table(doc,
              ["类别", "建议基线", "回答的问题"],
              [
                  ("Translation", "Demand-only DTLB/STLB/PTW", "PIM launch在没有准备机制时的真实阻塞"),
                  ("Generic prefetch", "next-page/stride/近期TLB prefetcher", "是否仅靠传统地址流模式即可解决"),
                  ("PIM-aware", "ISA footprint + fixed 4KB", "仅利用语义、但不支持多页大小的效果"),
                  ("Proposed", "ISA footprint + page-size-aware prediction/coalescing + PIM-TB", "完整机制收益"),
                  ("Oracle", "perfect page-size/translation readiness", "可达到的上界与剩余瓶颈"),
              ], [1700, 3300, 4360])

    heading(doc, "8.3 主要指标", 2)
    metrics = [
        "端到端 decode latency、tokens/s和CPU IPC；",
        "每条PIM指令从operand ready到PIM launch的translation stall；",
        "DTLB/STLB MPKI、PTW数量、page-walk memory traffic与walk queue占用；",
        "prefetch accuracy、coverage、timeliness、late/unused translations；",
        "普通CPU memory accesses受到的TLB污染和PTW干扰；",
        "PIM-TB命中率、容量/端口敏感性和合并率；",
        "4KB、2MB、1GB、混合页面及promotion/demotion场景；",
        "初始化期packing/plan generation开销与steady-state摊销。",
    ]
    for m in metrics:
        add_bullet(doc, m, bullet_id)

    heading(doc, "8.4 必须完成的敏感性矩阵", 2)
    add_table(doc,
              ["维度", "取值", "目的"],
              [
                  ("Schedule", "AS、OS、BOS；多个G", "证明收益不依赖单一人为循环顺序"),
                  ("Layout", "AiM packed主线、另一合法tile order、general-stride fallback", "排除为连续VPN定制layout"),
                  ("Page size", "4KB、2MB、1GB、mixed", "验证page-size agnostic与SEESAW式预测"),
                  ("TLB", "容量、associativity、ports、STLB层级", "说明收益不是某个弱基线偶然造成"),
                  ("PTW", "walkers、walk cache、内存延迟", "量化translation burst对共享资源的压力"),
                  ("Concurrency", "单请求、多请求/ASID", "检查PIM-TB隔离与服务场景鲁棒性"),
                  ("Alignment", "自然allocator偏移、allocation-aligned", "确认结果不依赖人为page alignment"),
              ], [1750, 3400, 4210])

    heading(doc, "9. 工程实现建议", 1, page_break=True)
    heading(doc, "9.1 最小可交付模块", 2)
    modules = [
        ("libpimblas", "BLAS-like API、GemvProblem/TensorDesc、eligibility和fallback"),
        ("pim_packer", "BF16 weight持久化packing、layout metadata和tail padding"),
        ("pimplan", "schedule/layout/epilogue policy，relative offsets与序列化manifest"),
        ("pim_intrin", "PIM_TILECFG/PIM_GEMV intrinsic或marker ABI"),
        ("backend_ref", "BF16 storage、FP32 accumulation、BF16 output reference"),
        ("backend_trace", "PIM_OP/VM event生成与shadow区过滤"),
        ("backend_gem5", "自定义ISA、footprint generator、PIM-TB/PTW模型"),
        ("tracecheck", "allocation范围、tile覆盖、phase、映射事件和determinism检查"),
        ("framework", "PyTorch custom op或ONNX EP，真实LLM decode集成"),
    ]
    add_table(doc, ["模块", "职责"], modules, [2300, 7060])

    heading(doc, "9.2 建议实施顺序", 2)
    steps = [
        "先完成纯C++ GemvProblem、weight packer、PIMPlan和CPU reference；用随机shape验证正确性。",
        "实现三种schedule，证明它们产生相同tile multiset和相同数值结果。",
        "实现TraceBackend并使用真实malloc/mmap VA；先生成单operator trace，再接framework。",
        "接入一个真实decoder，区分model initialization和decode ROI，过滤shadow execution。",
        "在模拟器中实现自定义PIM event/ISA和固定4KB translation baseline。",
        "加入page-size-aware footprint与PIM-TB，再扩展2MB/1GB/mixed page model。",
        "加入普通CPU memory trace/PTW竞争，最后做多ASID和页变化敏感性。",
    ]
    for s in steps:
        add_number(doc, s, number_id)

    heading(doc, "9.3 自动验证", 2)
    for text in [
        "Numerical test：随机/极值BF16、M/K tails、alpha/beta快速路径与fallback。",
        "Coverage test：每个W element被恰好一个逻辑tile覆盖，padding不被当作有效数据。",
        "Address test：每个trace VA位于对应allocation；LayoutIntervals与packer一致。",
        "Schedule equivalence：AS/OS/BOS的(tile mb,kb)多重集合相同。",
        "Trace determinism：相同seed、allocator policy、plan和输入产生可重放事件序列。",
        "No-leak test：model/layer/token/mb/kb分析标签不得进入predictor接口。",
        "Page-size replay：相同VA trace在4KB、2MB、1GB和mixed页表下均能正确构建translation requests。",
    ]:
        add_bullet(doc, text, bullet_id)

    heading(doc, "10. 预期审稿问题与防守", 1, page_break=True)
    add_table(doc,
              ["潜在质疑", "危险做法", "建议回答/证据"],
              [
                  ("trace是合成的", "只用公式生成绝对VA", "真实模型调用+真实allocation VA；公式仅生成plan offset；同一plan驱动reference/trace/ISA"),
                  ("ISA为predictor定制", "固定page-aligned连续tiles", "tile由32×32 datapath和AiM packing决定；自然alignment；多schedule/layout敏感性"),
                  ("为什么不是大页即可", "只跑4KB并回避superpage", "同一机制支持4KB/2MB/1GB/mixed；报告大页下剩余启动/覆盖问题"),
                  ("为何不用普通TLB prefetcher", "只比demand-only", "比较next-page/stride/近期prefetcher，突出ISA精确footprint和burst合并"),
                  ("软件栈不现实", "手写离线双循环", "BLAS-like接口、AiM初始化期packing/plan、PyTorch/ONNX真实decode、工业AiM软件栈依据"),
                  ("累加语义不完整", "不说明result何时写", "FP32内部partial state；首次验证结果页；last-K BF16写回；实现细节不作为贡献"),
                  ("物理布局未解决", "声称VA连续等于bank正确", "明确PIM region allocator/PA mapping假设；translation与placement分别建模"),
                  ("收益来自loop order", "只跑K-major", "AS/OS/BOS和多个G；selector不含TLB信息；保持相同tile multiset"),
              ], [2250, 2750, 4360], font_size=8.8)

    heading(doc, "11. 论文贡献与章节组织建议", 1, page_break=True)
    heading(doc, "11.1 推荐贡献表述", 2)
    add_number(doc, "发现 coarse-grained、VA-based PIM ISA产生 translation bursts：一个operator暴露可精确推导的多区域footprint，但传统demand TLB路径无法保证在PIM launch前就绪。", number_id)
    add_number(doc, "提出 page-size-aware bulk translation preparation：利用PIM ISA operands和TILECFG生成虚拟区间，预测/识别实际页面大小，合并请求并存入隔离的PIM-TB。", number_id)
    add_number(doc, "提出可复现的AiM-inspired PIMPlan软件栈，将真实LLM operator execution转换为ISA-faithful、runtime-VA traces，并验证不同合法layout/schedule。", number_id)
    add_number(doc, "在真实LLM decode、普通CPU访存竞争和4KB/2MB/1GB/mixed pages下进行端到端评估。", number_id)

    heading(doc, "11.2 推荐论文结构", 2)
    add_table(doc,
              ["章节", "主要内容", "软件栈篇幅建议"],
              [
                  ("1 Introduction", "PIM GEMV的translation burst与现有TLB缺口", "一段说明trace/软件挑战"),
                  ("2 Background", "AiM、VA-based PIM ISA、TLB与多页大小", "简述AiM runtime和tiling"),
                  ("3 Motivation", "真实PIMPlan traces上的translation stall与资源竞争", "明确trace不是CPU BLAS trace"),
                  ("4 Design", "footprint generator、page-size predictor、PIM-TB、启动/异常", "只引用plan暴露的operand/config"),
                  ("5 Software Stack", "BLAS-like frontend、packing、PIMPlan、三backend", "约1-1.5页，可作为亮点"),
                  ("6 Methodology", "模型、trace、页表、基线和指标", "详细说明schedule/layout/page sensitivity"),
                  ("7 Evaluation", "性能、translation、污染、敏感性、开销", "展示三schedule结论一致"),
                  ("8 Related Work", "PIM VM、TLB prefetch、AiM软件栈", "区分SEESAW与translation prefetch"),
              ], [1650, 4930, 2780])

    heading(doc, "11.3 软件贡献应如何定调", 2)
    add_callout(doc, "推荐表述", "A reproducible, predictor-independent lowering and trace-generation methodology for a virtual-address-based AiM-style PIM ISA.")
    add_para(doc, "不要写成“我们设计了通用PIM compiler”。更安全的表述是“为尚不存在的VA-based AiM ISA提供可执行functional model、初始化期plan compiler和真实VA trace backend”，并开源plan schema、packer、reference、trace checker和workload manifests。")

    heading(doc, "12. 当前仍需钉死的设计决定", 1, page_break=True)
    add_table(doc,
              ["问题", "推荐默认", "必须做的敏感性/说明"],
              [
                  ("Accumulator slots G", "从DDR5-AiM hardware context读取；无数据时参数化", "G=1/2/4/8或容量扫描"),
                  ("Primary schedule", "独立cost model选择BOS", "强制AS/OS/BOS"),
                  ("Tile间layout", "与primary schedule匹配的AiM tile-major packing", "另一合法tile order和general-stride fallback"),
                  ("alpha/beta", "fast path支持1与0/1", "其他值fallback或epilogue处理"),
                  ("result页准备时机", "first-K验证与准备，last-K实际BF16写回", "报告提前持有translation的容量压力"),
                  ("Page sizes", "4KB/2MB/1GB/mixed统一接口", "SEESAW式size prediction准确率与错误代价"),
                  ("Physical placement", "PIM-capable region allocator + MC mapping假设", "与translation贡献明确分离"),
                  ("并发", "PIM-TB以ASID/VMID标记", "多请求和shootdown场景"),
              ], [2400, 3760, 3200])

    heading(doc, "附录 A：具体 Shape 示例", 1, page_break=True)
    heading(doc, "A.1 FFN up/gate 类 GEMV：M=11008, K=4096", 2)
    m, k = 11008, 4096
    mt, kt = math.ceil(m/32), math.ceil(k/32)
    inst = mt*kt
    weight_bytes = m*k*2
    add_equation(doc, f"Mtiles={mt}, Ktiles={kt}, PIM_GEMV count={inst:,}")
    add_para(doc, f"权重为 {weight_bytes:,} bytes（约 {weight_bytes/1024/1024:.1f} MiB），恰好由 {inst:,} 个2KB interior tiles组成。若连续packed allocation使用4KB页，权重覆盖约 {math.ceil(weight_bytes/4096):,} 个页面；若使用2MB页，覆盖约 {math.ceil(weight_bytes/(2*1024*1024))} 个页面。这里页数由allocation映射决定，不改变instruction count。")
    add_para(doc, "若G=4，runtime一次保持4个输出tile（128个FP32 partial elements），对每个output group遍历128个K tiles。真实matrix VA序列由packed layout与group schedule共同决定；x VA在每个group中重复访问，y VA从first-K开始准备、last-K写回。")

    heading(doc, "A.2 FFN down 类 GEMV：M=4096, K=11008", 2)
    m2, k2 = 4096, 11008
    mt2, kt2 = math.ceil(m2/32), math.ceil(k2/32)
    add_equation(doc, f"Mtiles={mt2}, Ktiles={kt2}, PIM_GEMV count={mt2*kt2:,}")
    add_para(doc, "虽然总tile数与上一例相同，但Ktiles明显更多、Mtiles更少。Output-stationary会延长单个accumulator的存活时间；activation-stationary则需要同时处理较少的output tiles。该形状差异正是不能固定一种loop order的原因。")

    heading(doc, "附录 B：示例 Trace 记录", 1, page_break=True)
    add_code(doc, "# header\ntrace_version=1 model=<manifest-id> schedule=BOS G=4\npage_policy=external tile_k=32 tile_m=32 dtype=bf16 acc=fp32\n\nVM_MAP asid=12 va=0x00007f20... len=90177536 perm=R pim=1\nPIM_OP seq=18342 pc=0x401a70 asid=12 cfg=0x03 phase=FIRST\n       A=0x00007f20... X=0x00007f80... Y=0x00007f81...\n       valid_rows=32 valid_cols=32\nPIM_OP seq=18343 pc=0x401a70 asid=12 cfg=0x03 phase=ACC ...\nPROMOTE asid=12 va_region=0x00007f20... old=4K new=2M epoch=91")
    add_para(doc, "model/layer/token/mb/kb等标签应放在独立analysis sidecar中，不进入architectural predictor输入。若simulator需要把事件与operator对应，可在离线结果阶段按seq关联。")

    heading(doc, "附录 C：主要资料来源", 1, page_break=True)
    sources = [
        ("[1] Netlib/LAPACK: SGEMV reference and interface.", "https://netlib.org/lapack/explore-html/d7/dda/group__gemv_ga0d35d880b663ad18204bb23bd186e380.html"),
        ("[2] BLIS Typed API: GEMV semantics and generalized strides.", "https://github.com/flame/blis/blob/master/docs/BLISTypedAPI.md"),
        ("[3] BLIS Kernel Guide: dotxf/axpyf dependencies for GEMV.", "https://github.com/flame/blis/blob/master/docs/KernelsHowTo.md"),
        ("[4] Van Zee and van de Geijn, BLIS: A Framework for Generating BLAS-like Libraries.", "https://www.cs.utexas.edu/~flame/pubs/flawn66.pdf"),
        ("[5] NVIDIA CUTLASS 3.x GEMM API: scheduler, mainloop and epilogue decomposition.", "https://docs.nvidia.com/cutlass/4.3.3/media/docs/cpp/gemm_api_3x.html"),
        ("[6] SK hynix, System Architecture and Software Stack for GDDR6-AiM, Hot Chips 34.", "https://hc34.hotchips.org/assets/program/posters/hc34.SKhynix.YongkeeKwon.v03.pdf"),
        ("[7] SK hynix, AiMX Platform whitepaper.", "https://mis-prod-koce-producthomepage-cdn-01-blob-ep.azureedge.net/web/SK-20230906072731613.pdf"),
        ("[8] He et al., Newton: A DRAM-Maker's Accelerator-in-Memory Architecture for Machine Learning, MICRO 2020.", "https://microarch.org/micro53/papers/738300a372.pdf"),
        ("[9] Ahn et al., PIM-enabled Instructions: A Low-overhead, Locality-aware PIM Architecture, ISCA 2015.", "https://doi.org/10.1145/2749469.2750385"),
        ("[10] Parasar et al., SEESAW: Using Superpages to Improve VIPT Caches, ISCA 2018.", "https://mayank-parasar.github.io/website/papers/seesaw_isca2018.pdf"),
    ]
    for label, url in sources:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(5)
        add_hyperlink(p, label, url)

    heading(doc, "结语", 1)
    add_para(doc, "这套设计的价值不在于软件层多复杂，而在于每一层的职责可被审稿人审计：BLAS决定语义，AiM硬件决定tile与buffer约束，PIMPlan决定可复现lowering，真实运行决定VA，OS/MMU决定页面大小和映射，translation predictor只在最后消费这些事实。只有保持这种单向依赖，软件栈和trace才能真正为地址翻译主贡献提供可信基础。")

    # Core properties and save.
    doc.core_properties.title = "面向 LLM 推理的 DDR5-AiM PIM-GEMV 软件栈、Lowering 与 Trace 方法学"
    doc.core_properties.subject = "ISCA research design note"
    doc.core_properties.author = "Anonymous"
    doc.core_properties.keywords = "PIM, GEMV, LLM inference, virtual memory, TLB, trace, AiM"
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build_document())
