import secrets
import uuid

from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

LANGS = [("uz", "O‘zbekcha"), ("ru", "Русский"), ("en", "English")]
PROVIDERS = [("gemini", "Gemini"), ("openai", "OpenAI · GPT"), ("anthropic", "Anthropic · Claude"), ("demo", "Demo")]
USER_ROLES = [("student", "Student"), ("teacher", "Teacher")]


def short_token():
    return secrets.token_urlsafe(24)


class User(AbstractUser):
    phone = models.CharField(max_length=13, unique=True, null=True, blank=True)
    telegram_id = models.BigIntegerField(unique=True, null=True, blank=True)
    lang = models.CharField(max_length=2, choices=LANGS, default="uz")
    demo = models.BooleanField(default=False)
    role = models.CharField(max_length=10, choices=USER_ROLES, default="student")
    field_of_study = models.CharField(max_length=150, blank=True)  # For students
    subject_expertise = models.CharField(max_length=150, blank=True)  # For teachers
    institution = models.CharField(max_length=200, blank=True)
    academic_level = models.CharField(max_length=50, blank=True)  # Bachelor, Master, PhD, etc.
    course = models.CharField(max_length=20, blank=True)  # Students
    group = models.CharField(max_length=40, blank=True)  # Students
    department = models.CharField(max_length=150, blank=True)  # Teachers
    position = models.CharField(max_length=100, blank=True)  # Teachers

    def __str__(self):
        return self.get_full_name() or self.username


class LocalizedName(models.Model):
    name_uz = models.CharField(max_length=100)
    name_ru = models.CharField(max_length=100)
    name_en = models.CharField(max_length=100)
    active = models.BooleanField(default=True)

    class Meta:
        abstract = True

    def name(self, lang):
        return getattr(self, f"name_{lang}", self.name_uz)

    def __str__(self):
        return self.name_uz


class Plan(LocalizedName):
    code = models.SlugField(unique=True, max_length=35)
    price = models.PositiveIntegerField(default=0)
    quota = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    access = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(2)])
    days = models.PositiveSmallIntegerField(default=30, validators=[MinValueValidator(1), MaxValueValidator(365)])

    class Meta:
        ordering = ["price", "pk"]


class SiteConfig(models.Model):
    card_number = models.CharField(max_length=23, blank=True, validators=[RegexValidator(r"\A(?:[0-9]{16}|[0-9]{4}(?: [0-9]{4}){3})\Z")])
    card_owner = models.CharField(max_length=100, blank=True)
    provider = models.CharField(max_length=12, choices=PROVIDERS, blank=True)
    model_override = models.CharField(max_length=120, blank=True)
    signup_enabled = models.BooleanField(default=True)
    generation_enabled = models.BooleanField(default=True)
    sales_enabled = models.BooleanField(default=True)
    instructions = models.TextField(blank=True, max_length=3000)

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def __str__(self):
        return "PROVIA"


class AccessRequest(models.Model):
    token = models.CharField(max_length=48, unique=True, default=short_token, editable=False)
    phone = models.CharField(max_length=13)
    first = models.CharField(max_length=100, blank=True)
    last = models.CharField(max_length=100, blank=True)
    lang = models.CharField(max_length=2, choices=LANGS)
    signup = models.BooleanField(default=True)
    profile = models.JSONField(default=dict, blank=True)  # Role and study details given at signup
    telegram_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE)
    used = models.BooleanField(default=False)
    expires = models.DateTimeField()
    created = models.DateTimeField(auto_now_add=True)


class Order(models.Model):
    class State(models.TextChoices):
        NEW = "new", "Awaiting receipt"
        REVIEW = "review", "In review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    token = models.CharField(max_length=48, unique=True, default=short_token, editable=False)
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    plan = models.ForeignKey(Plan, null=True, on_delete=models.SET_NULL)
    plan_name = models.CharField(max_length=100)
    price = models.PositiveIntegerField()
    quota = models.PositiveSmallIntegerField()
    access = models.PositiveSmallIntegerField()
    days = models.PositiveSmallIntegerField()
    card_number = models.CharField(max_length=23)
    card_owner = models.CharField(max_length=100)
    status = models.CharField(max_length=10, choices=State, default=State.NEW)
    receipt_id = models.CharField(max_length=255, blank=True)
    receipt_unique_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    receipt_type = models.CharField(max_length=12, blank=True)
    opened = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    submitted = models.DateTimeField(null=True, blank=True)
    reviewed = models.DateTimeField(null=True, blank=True)
    reviewed_by_telegram_id = models.BigIntegerField(null=True, blank=True)
    reviewer = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="payment_reviews")
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created"]


class Subscription(models.Model):
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    order = models.OneToOneField(Order, on_delete=models.PROTECT)
    starts = models.DateTimeField()
    ends = models.DateTimeField()

    class Meta:
        ordering = ["-ends"]


class Thesis(models.Model):
    class Kind(models.TextChoices):
        THESIS = "thesis", "Thesis"
        PRESENTATION = "presentation", "Presentation"
        REPORT = "report", "Report"
        QUIZ = "quiz", "Quiz"
        CROSSWORD = "crossword", "Crossword"
        INDEPENDENT = "independent", "Independent work"

    class State(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Generating"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    subscription = models.ForeignKey(Subscription, null=True, on_delete=models.PROTECT)
    layout = models.JSONField()
    kind = models.CharField(max_length=16, choices=Kind, default=Kind.THESIS)
    size = models.PositiveSmallIntegerField(default=0)
    topic = models.CharField(max_length=220)
    language = models.CharField(max_length=2, choices=LANGS)
    brief = models.TextField(max_length=4500)
    institution = models.CharField(max_length=160, blank=True)
    supervisor = models.CharField(max_length=100, blank=True)
    sources = models.TextField(max_length=5000, blank=True)
    depth = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=10, choices=State, default=State.QUEUED, db_index=True)
    content = models.JSONField(default=dict, blank=True)
    stage = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=40, blank=True)
    lease = models.CharField(max_length=48, blank=True)
    expires = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    archived = models.BooleanField(default=False)
    reference_document = models.FileField(upload_to='reference_docs/', null=True, blank=True)  # User uploaded design
    reference_topic = models.CharField(max_length=300, blank=True)  # Old topic to replace in the cover
    design_analysis = models.JSONField(default=dict, blank=True)  # AI analysis of uploaded design
    created = models.DateTimeField(auto_now_add=True)
    changed = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created"]
        indexes = [models.Index(fields=["user", "subscription", "status"])]


class ProjectVersion(models.Model):
    project = models.ForeignKey(Thesis, on_delete=models.CASCADE, related_name="versions")
    content = models.JSONField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]
        indexes = [models.Index(fields=["project", "-id"])]

class Ticket(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    subject = models.CharField(max_length=120)
    body = models.TextField(max_length=3000)
    reply = models.TextField(max_length=3000, blank=True)
    created = models.DateTimeField(auto_now_add=True)


class Notice(models.Model):
    chat = models.BigIntegerField()
    method = models.CharField(max_length=20)
    data = models.JSONField()
    attempts = models.PositiveIntegerField(default=0)
    due = models.DateTimeField(default=timezone.now)
    sent = models.DateTimeField(null=True, blank=True)


class BotCursor(models.Model):
    offset = models.BigIntegerField(default=0)
