"""Write new content into the user's own PPTX or DOCX so that its design is kept.

The uploaded file is the skeleton: slide backgrounds, pictures, shapes, fonts,
styles, page setup, headers and cover stay in place. Only the text changes.
"""
import math
import re
import zipfile
from collections import Counter
from copy import deepcopy
from io import BytesIO

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn as wq
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.oxml.ns import qn as aq
from pptx.slide import Slide

from .i18n import tr

REFERENCE_TYPES = {"presentation": "pptx", "report": "docx", "independent": "docx"}
MAX_UPLOAD = 15 * 1024 * 1024
MAX_UNPACKED = 150 * 1024 * 1024
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

PLAN_WORDS = re.compile(r"^\W*(reja|mundarija|план|содержание|оглавление|agenda|contents|outline)\b", re.I)
REF_WORDS = re.compile(r"(adabiyot|manbalar|литератур|источник|references|bibliography|sources)", re.I)
CLOSING_WORDS = re.compile(r"(rahmat|thank|спасибо|savollar|вопрос|questions)", re.I)
SECTION_WORDS = re.compile(
    r"^\W*(\d+[.)]?\s*)?(kirish|xulosa|reja|mundarija|asosiy qism|введение|заключение|содержание|план|"
    r"introduction|conclusion|contents|foydalanilgan|adabiyot|список|references)", re.I)
TOPIC_LABEL = re.compile(r"(mavzu\w*|тема|темы|topic|theme)", re.I)
NOT_TOPIC = re.compile(
    r"(universitet|institut|vazirli|fakultet|kafedra|kollej|litsey|maktab|referat|mustaqil ish|kurs ishi|"
    r"bajardi|tekshirdi|qabul qildi|guruh|университет|институт|министерств|факультет|кафедра|реферат|"
    r"самостоятельн|выполнил|проверил|group|university|faculty|department|ministry|submitted)", re.I)


class DesignError(Exception):  # The message is a translation key.
    pass


def open_reference(stream, extension):
    stream.seek(0)
    data = stream.read(MAX_UPLOAD + 1)
    stream.seek(0)
    if len(data) > MAX_UPLOAD:
        raise DesignError("reference_too_large")
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED:
                raise DesignError("reference_too_large")
        return (Presentation if extension == "pptx" else Document)(BytesIO(data))
    except DesignError:
        raise
    except Exception:
        raise DesignError("reference_" + extension + "_only") from None


def analyze(upload, extension, old_topic=""):
    """Reject files that cannot serve as a design sample."""
    if not upload.name.lower().endswith("." + extension):
        raise DesignError("reference_" + extension + "_only")
    document = open_reference(upload, extension)
    if extension == "pptx":
        classify(document)
        return
    body = DocumentParts(document)
    if body.body_proto is None:
        raise DesignError("reference_no_content")
    if body.cover and not topic_targets(body.cover, old_topic):
        raise DesignError("reference_no_topic")


def render_replica(work):
    extension = REFERENCE_TYPES[work.kind]
    with work.reference_document.open("rb") as stream:
        document = open_reference(stream, extension)
    author = work.user.get_full_name()
    document.core_properties.title = work.topic[:255]
    document.core_properties.author = author[:255]
    (render_deck if extension == "pptx" else render_paper)(document, work)
    output = BytesIO()
    document.save(output)
    output.seek(0)
    return output


# ---------------------------------------------------------------- presentations

def walk(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from walk(shape.shapes)
        else:
            yield shape


def placeholder_type(shape):
    return shape.placeholder_format.type if shape.is_placeholder else None


def font_size(shape, default):
    sizes = [run.font.size.pt for p in shape.text_frame.paragraphs for run in p.runs if run.font.size]
    return max(sizes) if sizes else default


def capacity(shape, default):
    size = font_size(shape, default)
    width, height = (shape.width or 0) / 12700, (shape.height or 0) / 12700
    if not width or not height:
        return 400
    return max(20, int(width / (size * 0.52)) * max(1, int(height / (size * 1.25))))


def position(shape):
    return (round((shape.top or 0) / 450000), shape.left or 0)


class SlideParts:
    def __init__(self, slide, repeated):
        texts = [s for s in walk(slide.shapes) if s.has_text_frame and s.text_frame.text.strip()]
        skip = {PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER}
        usable = [s for s in texts if placeholder_type(s) not in skip
                  and s.text_frame.text.strip().casefold() not in repeated
                  and any(c.isalpha() for c in s.text_frame.text)]
        titles = [s for s in usable if placeholder_type(s) in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE)]
        if not titles:
            short = [s for s in usable if len(s.text_frame.text) <= 160]
            titles = sorted(short, key=lambda s: (-font_size(s, 18), position(s)))
        self.title = titles[0] if titles else None
        rest = [s for s in usable if self.title is None or s._element is not self.title._element]
        bodies = [s for s in rest if len(s.text_frame.text.strip()) >= 35
                  or placeholder_type(s) in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT)
                  or len([p for p in s.text_frame.paragraphs if p.text.strip()]) > 1]
        labels = [s for s in rest if s not in bodies]
        if not bodies:
            bodies, labels = labels, []
        self.bodies = sorted(bodies, key=position)
        self.labels = sorted(labels, key=position)
        self.text = " ".join(s.text_frame.text for s in usable)
        self.has_data = any(getattr(s, "has_chart", False) or getattr(s, "has_table", False) for s in walk(slide.shapes))
        self.slide = slide


def classify(deck):
    slides = list(deck.slides)
    if not slides:
        raise DesignError("reference_no_content")
    seen = Counter()
    for slide in slides:
        seen.update({s.text_frame.text.strip().casefold() for s in walk(slide.shapes)
                     if s.has_text_frame and s.text_frame.text.strip()})
    repeated = {text for text, n in seen.items() if n >= max(3, len(slides) // 2 + 1) and len(text) <= 80}
    parts = [SlideParts(slide, repeated) for slide in slides]
    cover, rest = parts[0], parts[1:]
    closing = plan = None
    if rest and len(rest[-1].text) <= 160 and CLOSING_WORDS.search(rest[-1].text):
        closing = rest.pop()
    content = []
    for item in rest:
        heading = item.title.text_frame.text if item.title else ""
        if PLAN_WORDS.search(heading) and plan is None:
            plan = item
        elif not REF_WORDS.search(heading) and item.title is not None and item.bodies:
            content.append(item)
    if not content:
        raise DesignError("reference_no_content")
    preferred = [p for p in content if not p.has_data and len(p.bodies) <= 4]
    return cover, plan, preferred or content, closing


def slide_plan(reference, size):
    """Tell the model how many bullets each chosen slide design can hold."""
    with reference.open("rb") as stream:
        content = classify(open_reference(stream, "pptx"))[2]
    plan = []
    for index in range(size):
        parts = content[index % len(content)]
        slots = len(parts.bodies)
        exact = min(slots, 4) if slots > 1 else 0
        room = min(capacity(shape, 18) for shape in parts.bodies) // (1 if exact else 3)
        plan.append({"bullets": exact, "chars": max(45, min(160, room)), "labels": len(parts.labels) == slots})
    return plan


def fill(shape, lines, default=18):
    """Replace the text of a shape while keeping paragraph and character formatting."""
    body = shape.text_frame._txBody
    paragraphs = body.findall(aq("a:p"))
    filled = [p for p in paragraphs if "".join(t.text or "" for t in p.iter(aq("a:t"))).strip()]
    sample = max(filled or paragraphs, key=lambda p: len("".join(t.text or "" for t in p.iter(aq("a:t")))))
    paragraph_style = sample.find(aq("a:pPr"))
    runs = sample.findall(aq("a:r"))
    run_style = None
    marker = ""
    if runs:
        run_style = max(runs, key=lambda r: len(r.findtext(aq("a:t")) or "")).find(aq("a:rPr"))
        found = re.match(r"^\s*[•▪‣●–—-]\s+", runs[0].findtext(aq("a:t")) or "")
        marker = found.group(0) if found else ""
    if run_style is None:
        run_style = sample.find(aq("a:endParaRPr"))
    size = font_size(shape, default)
    length = sum(map(len, lines))
    room = capacity(shape, default)
    scale = max(0.6, math.sqrt(room / length)) if length > room else 1
    for paragraph in paragraphs:
        body.remove(paragraph)
    for line in lines or [""]:
        paragraph = body.makeelement(aq("a:p"), {})
        if paragraph_style is not None:
            paragraph.append(deepcopy(paragraph_style))
        run = paragraph.makeelement(aq("a:r"), {})
        properties = run.makeelement(aq("a:rPr"), {})
        if run_style is not None:
            for key, value in run_style.attrib.items():
                properties.set(key, value)
            for child in run_style:
                if child.tag not in (aq("a:hlinkClick"), aq("a:hlinkMouseOver")):
                    properties.append(deepcopy(child))
        if scale < 1:
            properties.set("sz", str(int(max(9, size * scale) * 100)))
        run.append(properties)
        text = run.makeelement(aq("a:t"), {})
        text.text = marker + line if line else ""
        run.append(text)
        paragraph.append(run)
        body.append(paragraph)


def clone_slide(deck, source):
    slide = deck.slides.add_slide(source.slide_layout)
    target = slide.part._element
    for child in list(target):
        target.remove(child)
    for child in source.part._element:
        target.append(deepcopy(child))
    mapping = {}
    for rel_id, rel in source.part.rels.items():
        kind = rel.reltype.rsplit("/", 1)[-1]
        if kind in {"slideLayout", "notesSlide", "slide", "comments"}:
            continue
        if rel.is_external:
            mapping[rel_id] = slide.part.relate_to(rel.target_ref, rel.reltype, is_external=True)
        else:
            mapping[rel_id] = slide.part.relate_to(rel.target_part, rel.reltype)
    dropped = []
    for node in target.iter():
        for key, value in node.attrib.items():
            if key.startswith("{" + R_NS + "}") and value:
                if value in mapping:
                    node.set(key, mapping[value])
                elif node.tag in (aq("a:hlinkClick"), aq("a:hlinkMouseOver")):
                    dropped.append(node)
    for node in dropped:
        node.getparent().remove(node)
    return Slide(target, slide.part)  # A fresh proxy: the old one still sees the replaced shape tree.


def keyed(slide, shape):
    """Find the copy of a source shape on a cloned slide."""
    return next(s for s in walk(slide.shapes) if s.shape_id == shape.shape_id)


def chunks(items, count):
    size, extra = divmod(len(items), count)
    start = 0
    for index in range(count):
        end = start + size + (index < extra)
        yield items[start:end]
        start = end


def write_slide(deck, parts, title, lines, labels=()):
    slide = clone_slide(deck, parts.slide)
    fill(keyed(slide, parts.title), [title], 32)
    if parts.bodies:
        for shape, group in zip(parts.bodies, chunks(lines, len(parts.bodies)), strict=True):
            fill(keyed(slide, shape), group)
    for index, shape in enumerate(parts.labels):
        value = labels[index] if len(parts.labels) == len(parts.bodies) and index < len(labels) else ""
        fill(keyed(slide, shape), [value] if value else [])
    return slide


def render_deck(deck, work):
    cover, plan, content, closing = classify(deck)
    originals = list(deck.slides._sldIdLst)
    by_slide = {deck.part.related_part(node.rId): node for node in originals}
    order = [by_slide[cover.slide.part]]

    def added(slide):
        order.append(next(n for n in deck.slides._sldIdLst if deck.part.related_part(n.rId) is slide.part))

    if cover.title is not None:
        fill(cover.title, [work.topic], 40)
    if work.reference_topic:
        for shape in walk(cover.slide.shapes):
            if shape.has_text_frame and work.reference_topic.casefold() in shape.text_frame.text.casefold():
                fill(shape, [work.topic], 32)
    slides = work.content["slides"]
    if plan is not None and plan.bodies:
        heading = plan.title.text_frame.text
        added(write_slide(deck, plan, heading, [slide["title"] for slide in slides]))
    for index, data in enumerate(slides):
        parts = content[index % len(content)]
        lines = [f"{b['text']} [{', '.join(map(str, b['refs']))}]" for b in data["bullets"]]
        added(write_slide(deck, parts, data["title"], lines, [b.get("label", "") for b in data["bullets"]]))
    sources = work.content.get("sources", [])
    listing = min(content, key=lambda p: (len(p.bodies), -max(capacity(s, 18) for s in p.bodies)))
    for first in range(0, len(sources), 4):
        lines = [f"[{number}] {s['title']} · {s['origin']}"
                 for number, s in enumerate(sources[first:first + 4], first + 1)]
        added(write_slide(deck, listing, tr("references", work.language), lines))
    if closing is not None:
        order.append(by_slide[closing.slide.part])

    listed = deck.slides._sldIdLst
    for node in list(listed):
        listed.remove(node)
        if node not in order:
            deck.part.drop_rel(node.rId)
    for node in order:
        listed.append(node)
    # Sections and custom shows point at removed slide ids and would make PowerPoint ask for repair.
    for node in list(deck.part._element.iter()):
        if node.tag == aq("p:custShowLst") or (node.tag == aq("p:ext") and any(
                child.tag.endswith("}sectionLst") for child in node)):
            node.getparent().remove(node)


# ---------------------------------------------------------------- documents

def text_of(node):
    return "".join(t.text or "" for t in node.iter(wq("w:t")))


def has_page_break(node):
    return any(br.get(wq("w:type")) == "page" for br in node.iter(wq("w:br"))) or node.find(
        f"{wq('w:pPr')}/{wq('w:sectPr')}") is not None


def starts_page(node):
    return node.find(f"{wq('w:pPr')}/{wq('w:pageBreakBefore')}") is not None or next(
        node.iter(wq("w:lastRenderedPageBreak")), None) is not None


class DocumentParts:
    def __init__(self, document):
        self.document = document
        self.styles = {s.style_id: s for s in document.styles if s.type == 1}
        self.elements = [e for e in document.element.body if e.tag != wq("w:sectPr")]
        self.cover_end = self.find_cover_end()
        self.cover = self.elements[:self.cover_end]
        self.rest = self.elements[self.cover_end:]
        paragraphs = [e for e in self.rest if e.tag == wq("w:p") and text_of(e).strip()]
        headings = [p for p in paragraphs if self.is_heading(p)]
        self.plan_title = next((p for p in headings if PLAN_WORDS.search(text_of(p))), None)
        self.plan_item = None
        if self.plan_title is not None:
            index = paragraphs.index(self.plan_title)
            self.plan_item = next(iter(paragraphs[index + 1:]), None)
        real = [p for p in headings if p is not self.plan_title and p is not self.plan_item]
        sections = [p for p in real if SECTION_WORDS.search(text_of(p))]
        ranked = sections or real
        self.numbers_sections = any(re.match(r"^\s*\d+[.)]\s", text_of(p)) for p in real)
        # reversed(): on equal score prefer the later one, contents lines come first.
        self.h1 = max(reversed(ranked), key=self.score) if ranked else None
        self.h2 = next((p for p in real if re.match(r"^\s*\d+\.\d+", text_of(p)) or self.level(p) == 2), self.h1)
        long = [p for p in paragraphs if len(text_of(p)) > 120 and self.level(p) is None]
        if long:
            signatures = Counter(self.signature(p) for p in long)
            common = signatures.most_common(1)[0][0]
            self.body_proto = next(p for p in long if self.signature(p) == common)
        else:
            plain = [p for p in paragraphs if len(text_of(p)) >= 40 and not self.is_heading(p)]
            self.body_proto = max(plain, key=lambda p: len(text_of(p))) if plain else None
        self.h1 = self.h1 if self.h1 is not None else self.body_proto
        self.h2 = self.h2 if self.h2 is not None else self.h1
        self.reference_item = self.body_proto
        for index, paragraph in enumerate(paragraphs[:-1]):
            if paragraph in headings and REF_WORDS.search(text_of(paragraph)):
                self.reference_item = paragraphs[index + 1]
        self.new_page = False
        if self.h1 is not None and self.h1 is not self.body_proto:
            index = self.rest.index(self.h1)
            self.new_page = starts_page(self.h1) or (index > 0 and has_page_break(self.rest[index - 1]))

    def find_cover_end(self):
        for index, element in enumerate(self.elements[:90]):
            if element.tag == wq("w:sdt") and index:
                return index
            if element.tag != wq("w:p"):
                continue
            text = text_of(element).strip()
            if index and (starts_page(element) or (index > 2 and text and (
                    self.level(element) is not None or SECTION_WORDS.search(text) and len(text) < 60))):
                return index
            if has_page_break(element):
                return index + 1
        return 0

    def style_of(self, paragraph):
        node = paragraph.find(f"{wq('w:pPr')}/{wq('w:pStyle')}")
        return self.styles.get(node.get(wq("w:val"))) if node is not None else None

    def level(self, paragraph):
        style = self.style_of(paragraph)
        if style is not None:
            found = re.match(r"heading (\d)", (style.name or "").lower())
            if found:
                return int(found.group(1))
        outline = paragraph.find(f"{wq('w:pPr')}/{wq('w:outlineLvl')}")
        return int(outline.get(wq("w:val"))) + 1 if outline is not None else None

    def is_bold(self, paragraph):
        runs = [r for r in paragraph.iter(wq("w:r")) if text_of(r).strip()]
        return bool(runs) and all(r.find(f"{wq('w:rPr')}/{wq('w:b')}") is not None for r in runs)

    def is_heading(self, paragraph):
        text = text_of(paragraph).strip()
        if self.level(paragraph) is not None:
            return True
        return len(text) <= 120 and not text.endswith((".", ";", ",")) and (
            self.is_bold(paragraph) or bool(SECTION_WORDS.search(text)) and len(text) < 60)

    def score(self, paragraph):
        align = paragraph.find(f"{wq('w:pPr')}/{wq('w:jc')}")
        return (3 * (self.level(paragraph) == 1) + 2 * self.is_bold(paragraph)
                + (align is not None and align.get(wq("w:val")) == "center") + text_of(paragraph).isupper())

    def signature(self, paragraph):
        style = self.style_of(paragraph)
        run = dominant_run(paragraph)
        values = [style.style_id if style is not None else ""]
        for node in (paragraph.find(wq("w:pPr")), run.find(wq("w:rPr")) if run is not None else None):
            if node is not None:
                values += [f"{child.tag}{sorted(child.attrib.items())}" for child in node
                           if child.tag not in (wq("w:rPr"), wq("w:lang"))]
        return "|".join(values)


def dominant_run(paragraph):
    runs = list(paragraph.iter(wq("w:r")))
    return max(runs, key=lambda r: len(text_of(r))) if runs else None


def make_paragraph(sample, text, new_page=False):
    paragraph = OxmlElement("w:p")
    properties = sample.find(wq("w:pPr"))
    properties = deepcopy(properties) if properties is not None else OxmlElement("w:pPr")
    for name in ("w:sectPr", "w:pageBreakBefore"):
        for node in properties.findall(wq(name)):
            properties.remove(node)
    paragraph.append(properties)
    if new_page:
        properties.get_or_add_pageBreakBefore()
    run = OxmlElement("w:r")
    source = dominant_run(sample)
    if source is not None and source.find(wq("w:rPr")) is not None:
        run.append(deepcopy(source.find(wq("w:rPr"))))
    node = OxmlElement("w:t")
    node.text = text
    node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    run.append(node)
    paragraph.append(run)
    return paragraph


def set_text(paragraph, value):
    """Keep the first run's formatting and put the whole value into it."""
    nodes = list(paragraph.iter(wq("w:t")))
    nodes[0].text = value
    nodes[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    for node in nodes[1:]:
        node.text = ""
    for br in list(paragraph.iter(wq("w:br"))):
        if br.get(wq("w:type")) != "page":
            br.getparent().remove(br)


def topic_targets(cover, old_topic=""):
    """Return (paragraph, start, end) spans of the cover that hold the old topic."""
    paragraphs = [p for element in cover for p in element.iter(wq("w:p")) if text_of(p).strip()]
    if old_topic:
        needle = old_topic.casefold().strip()
        return [(p, i, i + len(needle)) for p in paragraphs
                if (i := text_of(p).casefold().find(needle)) >= 0]
    for index, paragraph in enumerate(paragraphs):
        text = text_of(paragraph)
        label = TOPIC_LABEL.search(text)
        if not label:
            continue
        for nearby in paragraphs[index:index + 3]:
            quoted = re.search(r"[«“\"„]\s*([^«»“”\"„]{5,}?)\s*[»”\"“]", text_of(nearby))
            if quoted:
                return [(nearby, *quoted.span(1))]
        after = re.match(r"\s*:?\s*[-–—]?\s*", text[label.end():])
        start = label.end() + after.end()
        if len(text) - start >= 5:
            return [(paragraph, start, len(text))]
        if index + 1 < len(paragraphs):
            following = paragraphs[index + 1]
            return [(following, 0, len(text_of(following)))]
    candidates = [p for p in paragraphs if len(text_of(p).strip()) >= 8 and not NOT_TOPIC.search(text_of(p))]

    def size(paragraph):
        style = paragraph.find(f"{wq('w:pPr')}/{wq('w:pStyle')}")
        if style is not None and style.get(wq("w:val")) == "Title":
            return 1000
        sizes = [int(n.get(wq("w:val"))) for n in paragraph.iter(wq("w:sz"))]
        return max(sizes, default=0)

    if candidates:
        best = max(candidates, key=size)
        others = [size(p) for p in paragraphs if p is not best]
        # Only trust size when it clearly stands out.
        if size(best) > 0 and size(best) >= max(others, default=0) + 2:
            return [(best, 0, len(text_of(best)))]
    return []


def render_paper(document, work):
    parts = DocumentParts(document)
    if parts.body_proto is None:
        raise DesignError("reference_no_content")
    for paragraph, start, end in topic_targets(parts.cover, work.reference_topic):
        text = text_of(paragraph)
        new = work.topic.upper() if text[start:end].isupper() else work.topic
        set_text(paragraph, text[:start] + new + text[end:])
    if work.reference_topic:
        for section in document.sections:
            for area in (section.header, section.footer):
                for paragraph in area.paragraphs:
                    if work.reference_topic.casefold() in paragraph.text.casefold() and paragraph.runs:
                        set_text(paragraph._p, work.topic)

    body = document.element.body
    final = body.find(wq("w:sectPr"))
    if final is not None:  # Keep header and footer links defined by sections that are being removed.
        linked = {(n.tag, n.get(wq("w:type"))) for n in final
                  if n.tag in (wq("w:headerReference"), wq("w:footerReference"))}
        for element in reversed(parts.rest):
            for node in element.iter(wq("w:headerReference"), wq("w:footerReference")):
                key = (node.tag, node.get(wq("w:type")))
                if key not in linked:
                    linked.add(key)
                    final.insert(0, deepcopy(node))

    output = []
    pending_break = bool(parts.cover) and not has_page_break(parts.cover[-1])

    def add(sample, text, new_page=False):
        nonlocal pending_break
        output.append(make_paragraph(sample, text, new_page or pending_break))
        pending_break = False

    def numbered(sample):
        return sample.find(f"{wq('w:pPr')}/{wq('w:numPr')}") is not None

    def heading(sample, text, number=None, new_page=False):
        original = text_of(sample)
        if number and parts.numbers_sections and not numbered(sample):
            text = f"{number}. {text}"
        add(sample, text.upper() if original.isupper() else text, new_page)

    content = work.content
    language = work.language
    intro, conclusion = tr("introduction", language), tr("conclusion", language)
    references = tr("references", language)
    if parts.plan_title is not None:
        add(parts.plan_title, text_of(parts.plan_title))
        for entry in [intro, *(s["title"] for s in content["sections"]), conclusion, references]:
            add(parts.plan_item if parts.plan_item is not None else parts.body_proto, entry)
        pending_break = True

    def block(entries):
        for entry in entries:
            add(parts.body_proto, f"{entry['text']} [{', '.join(map(str, entry['refs']))}]")

    heading(parts.h1, intro)
    block(content["introduction"])
    for number, section in enumerate(content["sections"], 1):
        heading(parts.h1, section["title"], number, parts.new_page)
        block(section["paragraphs"])
    heading(parts.h1, conclusion, new_page=parts.new_page)
    block(content["conclusion"])
    heading(parts.h1, references, new_page=parts.new_page)
    for number, source in enumerate(content.get("sources", []), 1):
        prefix = "" if numbered(parts.reference_item) else f"[{number}] "
        add(parts.reference_item, f"{prefix}{source['title']} · {source['origin']}. {source['url']}")

    for element in parts.rest:
        body.remove(element)
    for element in output:
        if final is not None:
            final.addprevious(element)
        else:
            body.append(element)
