from io import BytesIO
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.shared import Pt, RGBColor
from pptx import Presentation
from pptx.dml.color import RGBColor as SlideColor
from pptx.util import Inches, Pt as SlidePt

from .ai import process_one
from .models import Thesis, User

OLD_TOPIC = "Bozor iqtisodiyoti asoslari"
OLD_TEXT = "Eski mavzuga oid uzun matn: talab va taklif qonunlari bozorda narx shakllanishini belgilaydi. "


def sample_deck():
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)

    def slide(title, body=None, closing=False):
        page = deck.slides.add_slide(deck.slide_layouts[6])
        page.background.fill.solid()
        page.background.fill.fore_color.rgb = SlideColor(0x0F, 0x3D, 0x3E)
        band = page.shapes.add_shape(1, 0, 0, Inches(.35), deck.slide_height)
        band.fill.solid()
        band.fill.fore_color.rgb = SlideColor(0xE0, 0x9F, 0x3E)
        for text, box, size in ((title, (1, .7, 11.3, 1.4), 40), (body, (1, 2.6, 11.3, 3.8), 22)):
            if text:
                run = page.shapes.add_textbox(*map(Inches, box)).text_frame
                run.word_wrap = True
                run.text = text
                run.paragraphs[0].runs[0].font.size = SlidePt(size)
                run.paragraphs[0].runs[0].font.name = "Georgia"
                run.paragraphs[0].runs[0].font.color.rgb = SlideColor(0xF6, 0xF1, 0xE7)

    slide(OLD_TOPIC)
    slide("Talab qonuni", OLD_TEXT)
    slide("Taklif qonuni", OLD_TEXT)
    slide("E’tiboringiz uchun rahmat")
    stream = BytesIO()
    deck.save(stream)
    return stream.getvalue()


def sample_paper():
    document = Document()
    document.styles["Normal"].font.name = "Times New Roman"
    document.styles["Normal"].font.size = Pt(14)

    def line(text, size=14, center=True):
        paragraph = document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.JUSTIFY
        run = paragraph.add_run(text)
        run.font.size = Pt(size)
        return paragraph

    line("TOSHKENT AXBOROT TEXNOLOGIYALARI UNIVERSITETI")
    line("REFERAT", 26)
    line(f"Mavzu: {OLD_TOPIC}", 18)
    line("Bajardi: Aliyev M.").add_run().add_break(WD_BREAK.PAGE)
    for title in ("KIRISH", "1. Talab va taklif", "XULOSA"):
        heading = document.add_heading(title, 1)
        heading.runs[0].font.color.rgb = RGBColor(0x7A, 0x1F, 0x1F)
        line(OLD_TEXT * 3, center=False)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


@override_settings(DEBUG=True, SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False)
class Features(TestCase):
    def setUp(self):
        import tempfile
        self.media = tempfile.TemporaryDirectory()
        settings = override_settings(MEDIA_ROOT=self.media.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.addCleanup(self.media.cleanup)

    def demo(self, role):
        self.client.post(reverse("demo_login"), {"role": role})
        return User.objects.latest("pk")

    def create(self, kind, size, name=None, data=None, **extra):
        payload = {"request_id": str(uuid4()), "topic": "Suvning tabiatda aylanishi", "language": "uz",
                   "size": size, **extra}
        if data:
            payload["reference_document"] = SimpleUploadedFile(name, data)
        return self.client.post(reverse("new_kind", args=[kind]), payload)

    def result(self, work):
        response = self.client.get(reverse("download", args=[work.pk]))
        return BytesIO(b"".join(response.streaming_content))

    def test_slides_keep_uploaded_design(self):
        self.demo("student")
        self.assertEqual(self.create("presentation", 6, "old.pptx", sample_deck()).status_code, 302)
        self.assertTrue(process_one())
        work = Thesis.objects.get()
        deck = Presentation(self.result(work))
        texts = [" ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame) for slide in deck.slides]
        self.assertEqual(len(deck.slides), 1 + 6 + 1 + 1)  # cover, content, sources, closing
        self.assertIn(work.topic, texts[0])
        self.assertIn("rahmat", texts[-1])
        self.assertNotIn("Eski mavzuga", " ".join(texts))
        self.assertNotIn(OLD_TOPIC, " ".join(texts))
        for slide in deck.slides:
            self.assertEqual(slide.background.fill.fore_color.rgb, SlideColor(0x0F, 0x3D, 0x3E))
        run = next(s for s in deck.slides[1].shapes if s.has_text_frame and s.text_frame.text).text_frame
        self.assertEqual(run.paragraphs[0].runs[0].font.name, "Georgia")

    def test_report_keeps_uploaded_design(self):
        self.demo("student")
        self.assertEqual(self.create("report", 3, "old.docx", sample_paper()).status_code, 302)
        self.assertTrue(process_one())
        work = Thesis.objects.get()
        document = Document(self.result(work))
        text = "\n".join(p.text for p in document.paragraphs)
        self.assertIn(f"Mavzu: {work.topic}", text)
        self.assertIn("Bajardi: Aliyev M.", text)
        self.assertNotIn(OLD_TOPIC, text)
        self.assertNotIn("Eski mavzuga", text)
        headings = [p for p in document.paragraphs if p.style.name == "Heading 1"]
        self.assertEqual(headings[0].text, "KIRISH")
        self.assertTrue(headings[1].text.startswith("1. "))  # the sample numbers its sections
        self.assertEqual(headings[0].runs[0].font.color.rgb, RGBColor(0x7A, 0x1F, 0x1F))

    def test_bad_upload_is_refused(self):
        self.demo("student")
        response = self.create("presentation", 6, "old.pptx", b"not a presentation")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["reference_document"])
        self.assertFalse(Thesis.objects.exists())

    def test_teacher_panel_hides_diploma(self):
        teacher = self.demo("teacher")
        Thesis.objects.create(user=teacher, kind="thesis", topic="Old diploma", layout={}, language="uz")
        for route in ("home", "workspace", "new", "works", "services", "help"):
            response = self.client.get(reverse(route))
            self.assertNotContains(response, "Diplom ishi")
            self.assertNotContains(response, "Old diploma")
        self.assertRedirects(self.client.get(reverse("new_kind", args=["thesis"])), reverse("new"))
        self.assertContains(self.client.get(reverse("workspace")), "O‘qituvchi paneli")

    def test_registration_requires_role_details(self):
        response = self.client.post(reverse("access"), {
            "first": "A", "last": "B", "phone": "901112233", "role": "teacher", "institution": "TATU",
        })
        self.assertEqual(response.status_code, 200)  # subject is missing

    def test_admin_sees_user_work(self):
        member = self.demo("student")
        self.create("presentation", 6, "old.pptx", sample_deck())
        self.create("quiz", 8)
        process_one()
        User.objects.create_superuser("boss", password="x")
        work = Thesis.objects.get(kind="presentation")
        self.assertEqual(self.client.get(reverse("control_work", args=[work.pk])).status_code, 403)
        self.client.force_login(User.objects.get(username="boss"))
        self.assertContains(self.client.get(reverse("user_activity", args=[member.pk])), work.topic)
        self.assertContains(self.client.get(reverse("control_work", args=[work.pk])), "The Water Cycle")
        for route in ("control_docx", "control_reference"):
            response = self.client.get(reverse(route, args=[work.pk]))
            self.assertEqual(response.status_code, 200)
            b"".join(response.streaming_content)

    def test_profile_offers_levels_and_keeps_role(self):
        user = self.demo("student")
        response = self.client.get(reverse("profile"))
        self.assertContains(response, 'value="bachelor"')
        data = {"first_name": "A", "last_name": "B", "username": "learner", "role": "student",
                "institution": "TATU", "field_of_study": "IT", "academic_level": "bachelor", "course": "3"}
        self.assertRedirects(self.client.post(reverse("profile"), data), reverse("profile"))
        self.client.post(reverse("profile"), {**data, "role": "teacher", "subject_expertise": "Math"})
        user.refresh_from_db()
        self.assertEqual((user.role, user.academic_level, user.course), ("student", "bachelor", "3"))
