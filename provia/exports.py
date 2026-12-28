from io import BytesIO

from docx import Document
from docx.enum.table import WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.shared import Cm, Pt, RGBColor
from django.http import FileResponse, Http404
from pptx import Presentation
from pptx.dml.color import RGBColor as SlideColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt as SlidePt

from .academic import ESSAYS, citations
from .documents import element, page_number, paragraph_border, render_docx
from .i18n import tr
from .replica import REFERENCE_TYPES, DesignError, render_replica


DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def download_work(work, solution=False):
    author = work.user.get_full_name() if work.user_id else ""
    file_type = "docx"
    if work.reference_document:
        file_type = REFERENCE_TYPES[work.kind]
        try:
            stream = render_replica(work)
        except (FileNotFoundError, DesignError):
            raise Http404("The design sample is missing or unreadable.") from None
    elif work.kind == "thesis":
        stream = render_docx(work, author)
    elif work.kind == "presentation":
        stream, file_type = make_slides(work, author), "pptx"
    else:
        stream = make_docx(work, author, solution)
    suffix = "-answers" if solution else ""
    return FileResponse(stream, as_attachment=True, content_type=PPTX_TYPE if file_type == "pptx" else DOCX_TYPE,
                        filename=f"provia-{work.kind}-{work.pk}{suffix}.{file_type}")


def serialize(document):
    stream = BytesIO()
    document.save(stream)
    stream.seek(0)
    return stream


def add_link(paragraph, text, url):
    relationship = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    link = element("hyperlink")
    link.set("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", relationship)
    run = element("r")
    properties = element("rPr")
    properties.append(element("color", val="5B3AB4"))
    properties.append(element("u", val="single"))
    run.append(properties)
    node = element("t")
    node.text = text
    run.append(node)
    link.append(run)
    paragraph._p.append(link)


def bibliography(doc, work):
    doc.add_heading(tr("references", work.language), level=1)
    for number, source in enumerate(work.content["sources"], 1):
        paragraph = doc.add_paragraph()
        paragraph.add_run(f"[{number}] {source['title']} · {source['origin']}  ")
        add_link(paragraph, tr("open_source", work.language), source["url"])


def make_docx(work, author, solution):
    doc = Document()
    doc.core_properties.title = work.topic
    doc.core_properties.author = author
    doc.core_properties.subject = tr(work.kind, work.language)
    language = work.language
    style_color = work.layout.get("color", "5737B5")
    normal = doc.styles["Normal"]
    normal.font.name = work.layout.get("font", "Times New Roman")
    normal.font.size = Pt(12)
    normal.paragraph_format.line_spacing = 1.35
    normal.paragraph_format.space_after = Pt(6)
    for name, size in (("Title", 30), ("Heading 1", 19), ("Heading 2", 14)):
        style = doc.styles[name]
        style.font.name, style.font.size = normal.font.name, Pt(size)
        style.font.color.rgb = RGBColor.from_string(style_color)
    page = doc.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin, page.right_margin = Cm(2.5), Cm(2)
    page.top_margin, page.bottom_margin = Cm(2), Cm(2)
    page.header.paragraphs[0].add_run("PROVIA  /  " + tr(work.kind, language)).bold = True
    footer = page.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    page_number(footer)
    doc.add_paragraph(tr("answer_key" if solution else work.kind, language).upper()).runs[0].bold = True
    title = doc.add_heading(work.topic, 0)
    if work.kind in ESSAYS:
        title.paragraph_format.space_before = Pt(84)
        title.paragraph_format.space_after = Pt(24)
        cover = work.layout.get("cover", "classic")
        accent = work.layout.get("accent", "C6AA72")
        if cover in {"rule", "band", "folio"}:
            paragraph_border(title, accent, "top")
        elif cover in {"editorial", "frame"}:
            paragraph_border(title, accent, "left")
    for value in (work.institution, author, work.supervisor):
        if value:
            doc.add_paragraph(value)
    if work.content.get("demo"):
        doc.add_paragraph(tr("demo_academic", language))

    if work.kind in ESSAYS:
        intro = tr("introduction", language)
        conclusion = tr("conclusion", language)
        doc.add_page_break()
        doc.add_heading(tr("contents_title", language), 1)
        for label in [intro, *(section["title"] for section in work.content["sections"]), conclusion]:
            doc.add_paragraph(label, style="List Bullet")
        doc.add_page_break()
        sections = [(intro, work.content["introduction"]),
                    *((section["title"], section["paragraphs"]) for section in work.content["sections"]),
                    (conclusion, work.content["conclusion"])]
        for title, paragraphs in sections:
            doc.add_heading(title, 1)
            for entry in paragraphs:
                p = doc.add_paragraph(f"{entry['text']} {citations(entry['refs'])}")
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    elif work.kind == "quiz":
        render_questions(doc, work, solution)
    elif work.kind == "crossword":
        render_crossword(doc, work, solution)
    bibliography(doc, work)
    return serialize(doc)


def render_questions(doc, work, solution):
    for number, question in enumerate(work.content["questions"], 1):
        doc.add_heading(f"{number}. {question['question']}", 2)
        if solution:
            correct = question["correct"]
            doc.add_paragraph(f"{'ABCD'[correct]}. {question['options'][correct]}")
            doc.add_paragraph(f"{question['explanation']} {citations(question['refs'])}")
        else:
            for index, option in enumerate(question["options"]):
                line = doc.add_paragraph(f"{'ABCD'[index]}. {option}")
                line.paragraph_format.keep_with_next = index != 3


def render_crossword(doc, work, solution):
    grid = work.content["grid"]
    table = doc.add_table(rows=len(grid), cols=len(grid[0]))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    cell_size = Cm(min(0.9, 15 / len(grid[0])))
    for column in table.columns:
        column.width = cell_size
    for index, row in enumerate(grid):
        line = table.rows[index]
        line.height_rule, line.height = WD_ROW_HEIGHT_RULE.EXACTLY, cell_size
        line._tr.get_or_add_trPr().append(element("cantSplit"))
        for column, value in enumerate(row):
            cell = line.cells[column]
            cell.width = cell_size
            cell._tc.get_or_add_tcPr().append(element("shd", fill="24183D" if value is None else "F4F0FF"))
            if value is not None:
                paragraph = cell.paragraphs[0]
                paragraph.paragraph_format.space_before = paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.0
                if value["number"]:
                    run = paragraph.add_run(str(value["number"]) + " ")
                    run.font.size, run.font.superscript = Pt(6), True
                if solution:
                    paragraph.add_run(value["letter"]).font.size = Pt(9)
    for direction in ("across", "down"):
        doc.add_heading(tr(direction, work.language), 2)
        for clue in work.content["clues"]:
            if clue["direction"] == direction:
                answer = f"  —  {clue['answer']} {citations(clue['refs'])}" if solution else ""
                doc.add_paragraph(f"{clue['number']}. {clue['clue']} ({clue['length']}){answer}")


def make_slides(work, author):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    deck.core_properties.title, deck.core_properties.author = work.topic, author
    lang = work.language
    accent = SlideColor.from_string(work.layout.get("accent", "C1A6FF"))
    white, muted = SlideColor.from_string("F8F9FC"), SlideColor.from_string("DCE4EE")
    palette = SlideColor.from_string(work.layout.get("color", "101827"))
    background = SlideColor(*(round(value * 0.52) for value in palette))
    font = work.layout.get("font", "Aptos")
    cover_style = work.layout.get("cover", "classic")

    def accent_block(slide, x, y, width, height):
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(width), Inches(height))
        shape.fill.solid()
        shape.fill.fore_color.rgb = accent
        shape.line.fill.background()
        return shape

    def textbox(slide, text, x, y, width, height, size, color=white, bold=False, url=None):
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(width), Inches(height))
        frame = box.text_frame
        frame.word_wrap = True
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = frame.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT
        run = p.add_run()
        run.text = text
        run.font.name, run.font.size, run.font.color.rgb, run.font.bold = font, SlidePt(size), color, bold
        if url:
            run.hyperlink.address = url

    def page(label):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = background
        textbox(slide, label, .72, .43, 11.8, .39, 14, accent, True)
        textbox(slide, f"PROVIA  /  {len(deck.slides):02d}", .72, 6.94, 10.5, .34, 11, muted)
        return slide

    cover = page(tr(work.kind, lang).upper())
    title_x, title_y, title_width, title_height = {
        "classic": (.75, 1.45, 11.65, 3.12),
        "rule": (.75, 1.35, 11.65, 3.12),
        "band": (.75, 1.7, 10.5, 2.5),
        "editorial": (1.15, 1.2, 10.1, 3.5),
        "frame": (1.2, 1.55, 10.65, 2.8),
        "folio": (.75, 2.0, 11.65, 2.3),
    }.get(cover_style, (.75, 1.45, 11.65, 3.12))
    decorations = {
        "rule": ((.75, 1.16, 3.2, .06),),
        "band": ((.75, 1.2, 11.83, .18),),
        "editorial": ((.75, 1.4, .1, 2.9),),
        "frame": ((.75, 1.23, 11.83, .04), (.75, 4.65, 11.83, .04)),
        "folio": ((.75, 1.62, 1.75, .1),),
    }
    for position in decorations.get(cover_style, ()):
        accent_block(cover, *position)
    textbox(cover, work.topic, title_x, title_y, title_width, title_height,
            42 if len(work.topic) < 115 else 33, bold=True)
    details = "  •  ".join(item for item in (author, work.institution, work.supervisor) if item)
    textbox(cover, details, .78, 5.25, 11.45, .5, 19, muted)
    if work.content.get("demo"):
        textbox(cover, tr("demo_academic", lang), .78, 6.15, 11.45, .55, 13, accent)
    for slide_data in work.content["slides"]:
        slide = page(tr(work.kind, lang).upper())
        textbox(slide, slide_data["title"], .72, 1.02, 11.8, 1.2, 36, bold=True)
        for index, item in enumerate(slide_data["bullets"]):
            y = 2.55 + index * 1.2
            textbox(slide, "•", .76, y, .43, .99, 29, accent)
            textbox(slide, f"{item['text']}  {citations(item['refs'])}", 1.28, y, 11.05, .99, 23)
    sources = work.content["sources"]
    for first in range(0, len(sources), 4):
        slide = page(tr("references", lang).upper())
        textbox(slide, tr("references", lang), .72, .95, 11.8, .85, 35, bold=True)
        for offset, source in enumerate(sources[first:first + 4], 1):
            textbox(slide, f"[{first+offset}] {source['title']} · {source['origin']}", .76, 2 + .99*(offset-1),
                    11.55, .86, 17, accent, url=source["url"])
    return serialize(deck)
