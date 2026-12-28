from io import BytesIO

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from django.utils import timezone

from .i18n import tr

LABELS = {
    "uz": ("DIPLOM ISHI", "Muallif", "Ilmiy rahbar", "Annotatsiya", "Kalit so‘zlar", "Mundarija", "Kirish",
           "Xulosa", "Foydalanilgan adabiyotlar", "Ilova", "Manbalar kiritilmagan."),
    "ru": ("ДИПЛОМНАЯ РАБОТА", "Автор", "Научный руководитель", "Аннотация", "Ключевые слова", "Содержание",
           "Введение", "Заключение", "Список литературы", "Приложение", "Источники не указаны."),
    "en": ("THESIS", "Author", "Supervisor", "Abstract", "Keywords", "Contents", "Introduction",
           "Conclusion", "References", "Appendix", "No references supplied."),
}


def element(name, **attributes):
    node = OxmlElement("w:" + name)
    for key, value in attributes.items():
        node.set(qn("w:" + key), str(value))
    return node


def paragraph_border(paragraph, color, *sides):
    border = element("pBdr")
    for side in sides:
        border.append(element(side, val="single", sz=12, color=color, space=10))
    paragraph._p.get_or_add_pPr().append(border)


def page_number(paragraph):
    field = element("fldSimple", instr="PAGE")
    run = element("r")
    text = element("t")
    text.text = "1"
    run.append(text)
    field.append(run)
    paragraph._p.append(field)


def render_docx(thesis, author):
    doc = Document()
    content, layout = thesis.content, thesis.layout
    paper, by, supervisor, abstract, keywords, contents, introduction, conclusion, refs, appendix, no_refs = LABELS[thesis.language]
    color, accent, cover = layout["color"], layout["accent"], layout["cover"]
    doc.core_properties.title = thesis.topic
    doc.core_properties.author = author
    doc.core_properties.subject = layout["name_" + thesis.language]
    page = doc.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin, page.right_margin = Cm(3), Cm(2)
    page.top_margin, page.bottom_margin = Cm(2.2), Cm(2.2)
    page.different_first_page_header_footer = True

    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = layout["font"], Pt(12)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.first_line_indent = Cm(1.1)
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    for name, size in (("Heading 1", 17), ("Heading 2", 13), ("Title", 32)):
        style = doc.styles[name]
        style.font.name, style.font.size = layout["font"], Pt(size)
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.first_line_indent = Cm(0)
        style.paragraph_format.keep_with_next = True
    for name in ("Cover Meta", "Contents Line", "Reference Line"):
        style = doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = normal
        style.paragraph_format.first_line_indent = Cm(0)
        style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    header = page.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header.add_run(layout["name_" + thesis.language]).font.color.rgb = RGBColor.from_string(color)
    paragraph_border(header, accent, "bottom")
    footer = page.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    page_number(footer)

    alignment = WD_ALIGN_PARAGRAPH.LEFT if cover in {"editorial", "folio"} else WD_ALIGN_PARAGRAPH.CENTER
    if thesis.institution:
        p = doc.add_paragraph(thesis.institution, "Cover Meta")
        p.alignment = alignment
    eyebrow = doc.add_paragraph(paper, "Cover Meta")
    eyebrow.alignment = alignment
    eyebrow.paragraph_format.space_before = Pt(105 if cover == "classic" else 85)
    eyebrow.runs[0].bold = True
    eyebrow.runs[0].font.color.rgb = RGBColor.from_string(color)
    if cover == "rule":
        paragraph_border(eyebrow, color, "bottom")
    if cover == "band":
        eyebrow._p.get_or_add_pPr().append(element("shd", fill=accent))
    title = doc.add_paragraph(thesis.topic, "Title")
    title.alignment = alignment
    if cover == "frame":
        paragraph_border(title, color, "top", "left", "bottom", "right")
    if cover == "editorial":
        paragraph_border(title, color, "left")
    if cover == "folio":
        paragraph_border(title, color, "top")
    for value in [layout["name_" + thesis.language], f"{by}: {author}" if author else "",
                  f"{supervisor}: {thesis.supervisor}" if thesis.supervisor else ""]:
        if value:
            doc.add_paragraph(value, "Cover Meta").alignment = alignment
    year = doc.add_paragraph(str(timezone.localdate().year), "Cover Meta")
    year.alignment = alignment
    year.paragraph_format.space_before = Pt(65)
    doc.add_page_break()
    doc.add_heading(abstract, level=1)
    doc.add_paragraph(content["abstract"])
    doc.add_paragraph(f"{keywords}: " + ", ".join(content["keywords"]), "Cover Meta")
    doc.add_paragraph(tr("reference_note", thesis.language), "Cover Meta")

    front = doc.add_heading(contents, level=1)
    front.paragraph_format.page_break_before = True
    items = [(introduction, [])]
    for chapter_idx, chapter in enumerate(content["chapters"], 1):
        items.append((f"{chapter_idx}. {chapter['title']}", [
            f"{chapter_idx}.{idx}. {section['title']}" for idx, section in enumerate(chapter["sections"], 1)
        ]))
    items.extend([(conclusion, []), (refs, [])])
    if content["appendix"]:
        items.append((appendix, []))
    for entry, nested in items:
        doc.add_paragraph(entry, "Contents Line")
        for line in nested:
            doc.add_paragraph(line, "Contents Line").paragraph_format.left_indent = Cm(0.7)

    def section(title_text, paragraphs, new_page=True):
        heading = doc.add_heading(title_text, level=1)
        heading.paragraph_format.page_break_before = new_page
        for text in paragraphs:
            doc.add_paragraph(text)

    section(introduction, content["introduction"])
    for chapter_idx, chapter in enumerate(content["chapters"], 1):
        section(f"{chapter_idx}. {chapter['title']}", [])
        for idx, item in enumerate(chapter["sections"], 1):
            doc.add_heading(f"{chapter_idx}.{idx}. {item['title']}", level=2)
            for text in item["paragraphs"]:
                doc.add_paragraph(text)
    section(conclusion, content["conclusion"])
    section(refs, [])
    for idx, reference in enumerate(content["references"], 1):
        doc.add_paragraph(f"[{idx}] {reference}", "Reference Line")
    if not content["references"]:
        doc.add_paragraph(no_refs, "Reference Line")
    if content["appendix"]:
        section(appendix, content["appendix"])
    buffer = BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer
