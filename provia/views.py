from datetime import timedelta
from functools import wraps
from uuid import uuid4

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .account import ProfileForm, password_form, save_profile
from .academic import ESSAYS, WORK_TYPES
from .ai import available
from .bot import receipt_stream
from .documents import LABELS
from .editing import EDITABLE_KINDS, BlockForm, editable_blocks, restore_version, save_block
from .exports import DOCX_TYPE, PPTX_TYPE, download_work
from .i18n import tr
from .models import AccessRequest, LANGS, Order, Plan, SiteConfig, Subscription, Thesis, Ticket, User, short_token
from .quality import check_document
from .research import DOI_PATTERN
from .replica import REFERENCE_TYPES, analyze, DesignError
from .roles import LEVELS, is_teacher, read_profile, work_types_for
from .services import FlowError, allowance, create_order, create_thesis, decide_order, normalize_phone, receive_receipt


def lang(request):
    return request.LANGUAGE_CODE


def feedback(request, key, level="error"):
    getattr(messages, level)(request, tr(key, lang(request)))


def config():
    return SiteConfig.current()


def visible_plans():
    return Plan.objects.filter(active=True).filter(Q(price__gt=0) | Q(code="free", price=0))


def home(request):
    return render(request, "home.html", {"plans": visible_plans(), "work_types": public_work_types(request)})


def public_work_types(request):
    return work_types_for(request.user) if request.user.is_authenticated else WORK_TYPES


def information(request, page):
    return render(request, "information.html", {"page": page, "work_types": public_work_types(request)})


def plans(request):
    return render(request, "plans.html", {"plans": visible_plans()})


def login_destination(user):
    if user.is_superuser:
        return "control"
    return "workspace" if user.has_usable_password() or user.demo else "profile"


def credential_login(request):
    if request.user.is_authenticated:
        return redirect(login_destination(request.user))
    target = request.POST.get("next", request.GET.get("next", ""))
    if not url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        target = ""
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        limit_key = "provia:login:" + request.META.get("REMOTE_ADDR", "unknown")
        cache.add(limit_key, 0, timeout=300)
        if cache.get(limit_key, 0) >= 15:
            feedback(request, "login_limited")
        else:
            user = authenticate(request, username=username, password=password) if 0 < len(username) <= 150 and 0 < len(password) <= 4096 else None
            if user is not None:
                login(request, user)
                request.session.set_expiry(None if request.POST.get("remember") == "1" else 0)
                cache.delete(limit_key)
                return redirect("control" if user.is_superuser else target or "workspace")
            try:
                cache.incr(limit_key)
            except ValueError:
                cache.add(limit_key, 1, timeout=300)
            feedback(request, "login_invalid")
    return render(request, "access.html", {"mode": "login", "target": target})


def access(request):
    mode = request.POST.get("mode", request.GET.get("mode", "signup"))
    if mode == "login":
        return credential_login(request)
    if request.user.is_authenticated:
        return redirect(login_destination(request.user))
    signup = mode != "activate"
    if request.method == "POST":
        phone = normalize_phone(request.POST.get("phone", "").strip())
        first, last = (request.POST.get(key, "").strip() for key in ("first", "last"))
        profile, complete = read_profile(request.POST) if signup else ({}, True)
        
        if not phone:
            feedback(request, "phone_invalid")
        elif signup and (not first or not last or max(len(first), len(last)) > 100):
            feedback(request, "field_error")
        elif signup and not profile:
            feedback(request, "role_required")
        elif not complete:
            feedback(request, "profile_incomplete")
        elif not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_BOT_USERNAME or (signup and not config().signup_enabled):
            feedback(request, "setup_error")
        elif AccessRequest.objects.filter(phone=phone, created__gte=timezone.now() - timedelta(minutes=10)).count() >= 8:
            feedback(request, "auth_error")
        else:
            attempt = AccessRequest.objects.create(
                phone=phone, first=first[:100] if signup else "", last=last[:100] if signup else "",
                lang=lang(request), signup=signup, expires=timezone.now() + timedelta(minutes=10), profile=profile,
            )
            request.session["access_token"] = attempt.token
            return redirect("wait_access")
    return render(request, "access.html", {"signup": signup, "mode": "signup" if signup else "activate",
                                           "demo": settings.DEBUG, "levels": LEVELS})


def current_attempt(request):
    return AccessRequest.objects.filter(token=request.session.get("access_token", "")).first()


def wait_access(request):
    attempt = current_attempt(request)
    if not attempt or attempt.used:
        return redirect("access")
    return render(request, "wait.html", {
        "attempt": attempt, "expired": attempt.expires <= timezone.now(),
        "bot_url": f"https://t.me/{settings.TELEGRAM_BOT_USERNAME}?start=a_{attempt.token}",
    })


def check_access(request):
    attempt = current_attempt(request)
    if not attempt or attempt.expires <= timezone.now() or attempt.used:
        return JsonResponse({"state": "expired"})
    return JsonResponse({"state": "verified" if attempt.user_id else "waiting"})


@require_POST
def finish_access(request):
    with transaction.atomic():
        attempt = AccessRequest.objects.select_for_update().filter(
            token=request.session.get("access_token", ""), used=False, expires__gt=timezone.now(),
        ).first()
        if not attempt or not attempt.user_id:
            feedback(request, "auth_error")
            return redirect("wait_access")
        user = User.objects.select_for_update().get(pk=attempt.user_id)
        if not user.is_active or user.is_superuser or user.is_staff or user.has_usable_password():
            attempt.used = True
            attempt.save(update_fields=["used"])
            feedback(request, "login_hint")
            return redirect("login")
        attempt.used = True
        attempt.save(update_fields=["used"])
        user.lang = lang(request)
        user.save(update_fields=["lang"])
        request.session.pop("access_token", None)
        login(request, user)
    return redirect(login_destination(user))


@require_POST
def demo_login(request):
    if not settings.DEBUG:
        raise Http404
    if request.user.is_authenticated:
        return redirect("workspace")
    user = User.objects.create_user(
        username="demo_" + short_token(), demo=True, first_name="Demo", lang=lang(request),
        role="teacher" if request.POST.get("role") == "teacher" else "student",
    )
    login(request, user)
    return redirect("workspace")


@require_POST
def signout(request):
    logout(request)
    return redirect("home")


@require_POST
def change_language(request):
    language = request.POST.get("language")
    target = request.POST.get("next", "/")
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        target = "/"
    response = redirect(target)
    if language in dict(LANGS):
        response.set_cookie(settings.LANGUAGE_COOKIE_NAME, language, max_age=31536000, samesite="Lax", secure=request.is_secure())
        if request.user.is_authenticated:
            User.objects.filter(pk=request.user.pk).update(lang=language)
    return response


@login_required
def workspace(request):
    sub, plan, remaining, _ = allowance(request.user)
    projects = own_projects(request.user)
    return render(request, "workspace.html", {
        "plan": plan, "remaining": remaining, "sub": sub,
        "ready_count": projects.filter(status="ready", archived=False).count(),
        "works": projects.filter(archived=False)[:5], "work_types": work_types_for(request.user),
        "profile_missing": not request.user.institution,
    })


def own_projects(user):
    projects = Thesis.objects.filter(user=user)
    return projects.exclude(kind=Thesis.Kind.THESIS) if is_teacher(user) else projects


@login_required
def works(request, default_kind=""):
    archived = request.GET.get("archived") == "1"
    kind = request.GET.get("kind", default_kind)
    query = request.GET.get("q", "").strip()[:100]
    sort = request.GET.get("sort", "newest")
    projects = own_projects(request.user).filter(archived=archived)
    if kind in Thesis.Kind.values:
        projects = projects.filter(kind=kind)
    if query:
        projects = projects.filter(topic__icontains=query)
    ordering = {"oldest": ("created", "pk"), "title": ("topic", "pk")}
    projects = projects.order_by(*ordering.get(sort, ("-created", "pk")))
    page = Paginator(projects, 20).get_page(request.GET.get("page"))
    return render(request, "works.html", {
        "works": page, "page": page, "archived": archived, "kind": kind, "query": query, "sort": sort,
        "work_types": work_types_for(request.user),
    })


class SourceForm(forms.Form):
    search_terms = forms.CharField(required=False, max_length=150)
    dois = forms.CharField(required=False, max_length=800, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, language, **kwargs):
        super().__init__(*args, **kwargs)
        self.locale = language
        self.fields["search_terms"].label = tr("search_terms", language)
        self.fields["search_terms"].help_text = tr("search_terms_hint", language)
        self.fields["dois"].label = tr("doi_label", language)
        self.fields["dois"].help_text = tr("doi_hint", language)

    def clean_dois(self):
        lines = [line.strip() for line in self.cleaned_data["dois"].splitlines() if line.strip()]
        dois = [line.removeprefix("https://doi.org/").removeprefix("http://doi.org/") for line in lines]
        if len(dois) > 4 or not all(DOI_PATTERN.fullmatch(doi) for doi in dois):
            raise forms.ValidationError(tr("invalid_doi", self.locale))
        return list(dict.fromkeys(dois))


class AcademicForm(SourceForm):
    request_id = forms.UUIDField(widget=forms.HiddenInput)
    topic = forms.CharField(min_length=5, max_length=220)
    language = forms.ChoiceField(choices=LANGS)
    size = forms.TypedChoiceField(coerce=int)
    reference_document = forms.FileField(required=False)
    reference_topic = forms.CharField(required=False, max_length=300)
    institution = forms.CharField(required=False, max_length=160)
    supervisor = forms.CharField(required=False, max_length=100)
    brief = forms.CharField(required=False, max_length=4500, widget=forms.Textarea(attrs={"rows": 4}))
    field_order = ("request_id", "topic", "language", "size", "reference_document", "reference_topic", "institution",
                   "supervisor", "brief", "search_terms", "dois")

    def __init__(self, *args, language, access_level, kind, **kwargs):
        super().__init__(*args, language=language, **kwargs)
        sizes = WORK_TYPES[kind]["sizes"]
        self.fields["size"].choices = [(size, f"{size} {tr(kind + '_unit', language)}") for size in sizes]
        extension = REFERENCE_TYPES.get(kind)
        if extension:
            self.extension = extension
            upload = self.fields["reference_document"]
            upload.label = tr("reference_document", language)
            upload.help_text = tr("reference_help_" + extension, language)
            upload.widget.attrs["accept"] = "." + extension
            self.fields["reference_topic"].help_text = tr("reference_topic_help", language)
        else:
            del self.fields["reference_document"], self.fields["reference_topic"]
        labels = {"language": "languages", "size": "work_size", "topic": "project_topic"}
        for name, field in self.fields.items():
            if name not in {"search_terms", "dois", "reference_document"}:
                field.label = tr(labels.get(name, name), language)

    def clean_reference_document(self):
        upload = self.cleaned_data.get("reference_document")
        if upload:
            try:
                analyze(upload, self.extension)
            except DesignError as error:
                raise forms.ValidationError(tr(str(error), self.locale)) from None
            upload.name = f"{uuid4().hex}.{self.extension}"
        return upload


@login_required
def new_thesis(request, kind=None):
    work_types = work_types_for(request.user)
    if kind is None:
        if request.method != "GET":
            raise Http404
        return render(request, "choose_work.html", {"work_types": work_types})
    if kind == "thesis":
        if is_teacher(request.user):
            feedback(request, "teacher_no_thesis")
            return redirect("new")
        return render(request, "thesis_coming.html")
    if kind not in work_types:
        raise Http404

    _, _, remaining, access_level = allowance(request.user)
    cfg = config()
    enabled = cfg.generation_enabled and ((settings.DEBUG and request.user.demo) or available(cfg, request.user))
    submitted = request.method == "POST"
    form = AcademicForm(
        request.POST if submitted else None, request.FILES if submitted else None,
        language=lang(request), access_level=access_level, kind=kind,
        initial={"language": lang(request), "size": WORK_TYPES[kind]["sizes"][0], "request_id": uuid4(),
                 "institution": request.user.institution},
    )
    if is_teacher(request.user):
        del form.fields["supervisor"]
    if submitted:
        if not enabled:
            feedback(request, "setup_error")
        elif form.is_valid():
            try:
                data = {**form.cleaned_data, "kind": kind}
                if not data.get("reference_document"):
                    data.pop("reference_document", None)
                    data.pop("reference_topic", None)
                project = create_thesis(request.user, data)
                return redirect("thesis", pk=project.pk)
            except FlowError as error:
                feedback(request, str(error))
    return render(request, "new.html", {
        "kind": kind, "spec": WORK_TYPES[kind], "form": form, "remaining": remaining, "enabled": enabled,
    })


@login_required
def revise_sources(request, pk):
    project = get_object_or_404(Thesis.objects.exclude(kind="thesis"), user=request.user, pk=pk,
                                   status="failed", error="source_error")
    research = project.layout.get("research", {})
    form = SourceForm(request.POST if request.method == "POST" else None, language=lang(request), initial={
        "search_terms": research.get("keywords", ""), "dois": "\n".join(research.get("dois", [])),
    })
    if request.method == "POST" and form.is_valid():
        cfg = config()
        if not cfg.generation_enabled or not available(cfg, request.user):
            feedback(request, "setup_error")
        else:
            try:
                create_thesis(request.user, form.cleaned_data, retry=project)
                return redirect("thesis", pk=pk)
            except FlowError as error:
                feedback(request, str(error))
    return render(request, "revise_sources.html", {"work": project, "form": form})


def document_fields(content, language):
    _, _, _, abstract, keywords, _, intro, conclusion, refs, appendix, _ = LABELS[language]
    yield "abstract", abstract, content["abstract"], ("abstract",), False
    yield "keywords", keywords, "\n".join(content["keywords"]), ("keywords",), True
    yield "introduction", intro, "\n\n".join(content["introduction"]), ("introduction",), True
    for ci, chapter in enumerate(content["chapters"]):
        yield f"c{ci}", f"{ci + 1}. {chapter['title']}", chapter["title"], ("chapters", ci, "title"), False
        for si, item in enumerate(chapter["sections"]):
            prefix = f"{ci + 1}.{si + 1}"
            key = f"c{ci}s{si}"
            yield key, f"{prefix}. {item['title']}", item["title"], ("chapters", ci, "sections", si, "title"), False
            yield key + "p", f"{prefix} · {item['title']}", "\n\n".join(item["paragraphs"]), (
                "chapters", ci, "sections", si, "paragraphs",
            ), True
    for name, label in [("conclusion", conclusion), ("appendix", appendix), ("references", refs)]:
        yield name, label, "\n\n".join(content[name]), (name,), True


@login_required
def thesis(request, pk):
    work = get_object_or_404(own_projects(request.user), pk=pk)
    if work.kind != "thesis":
        return render(request, "project.html", {"work": work, "spec": WORK_TYPES[work.kind],
                                                "essay": work.kind in ESSAYS})
    fields = list(document_fields(work.content, work.language)) if work.status == "ready" else []
    return render(request, "thesis.html", {
        "work": work, "fields": fields, "legacy_generation": settings.LEGACY_DIPLOMA_WORKER_ENABLED,
    })


@login_required
def edit_project_block(request, pk, index):
    work = get_object_or_404(Thesis, user=request.user, pk=pk, status=Thesis.State.READY, kind__in=EDITABLE_KINDS)
    blocks = editable_blocks(work)
    if index >= len(blocks):
        raise Http404
    block = blocks[index]
    form = BlockForm(
        request.POST if request.method == "POST" else None,
        block=block, language=lang(request), initial={"revision": work.changed.isoformat()},
    )
    status = 200
    if request.method == "POST" and form.is_valid():
        if save_block(work, index, form.cleaned_data):
            feedback(request, "saved_ok", "success")
            return redirect("thesis", pk=pk)
        form.add_error(None, tr("edit_conflict", lang(request)))
        status = 409
    return render(request, "project_edit.html", {"work": work, "form": form, "heading": block[0]}, status=status)


@login_required
def project_versions(request, pk):
    work = get_object_or_404(Thesis, pk=pk, user=request.user, status=Thesis.State.READY, kind__in=EDITABLE_KINDS)
    if request.method == "POST":
        version_id = request.POST.get("version", "")
        if not version_id.isascii() or not version_id.isdecimal() or len(version_id) > 18:
            raise Http404
        restored = restore_version(work, int(version_id), request.POST.get("revision", ""))
        if restored is None:
            raise Http404
        if restored:
            feedback(request, "saved_ok", "success")
            return redirect("thesis", pk=work.pk)
        feedback(request, "edit_conflict")
        return redirect("project_versions", pk=work.pk)
    versions = Paginator(work.versions.defer("content"), 15).get_page(request.GET.get("page"))
    return render(request, "project_versions.html", {"work": work, "versions": versions,
                                                     "revision": work.changed.isoformat()})


@login_required
def project_review(request, page):
    projects = Thesis.objects.filter(
        user=request.user, status=Thesis.State.READY, archived=False,
    ).exclude(kind=Thesis.Kind.THESIS)
    if page == "sources":
        projects = projects.filter(content__sources__isnull=False)
    results = Paginator(projects, 10).get_page(request.GET.get("page"))
    reviews = [(work, check_document(work.content) if page == "quality" else work.content.get("sources", []))
               for work in results]
    return render(request, "project_review.html", {"page": page, "results": results, "reviews": reviews})


@login_required
def practice_quiz(request, pk):
    work = get_object_or_404(Thesis, user=request.user, pk=pk, status=Thesis.State.READY, kind=Thesis.Kind.QUIZ)
    questions = work.content["questions"]
    form = forms.Form(request.POST if request.method == "POST" else None)
    for index, question in enumerate(questions, 1):
        form.fields[str(index)] = forms.TypedChoiceField(
            label=f"{index}. {question['question']}",
            choices=list(enumerate(question["options"])),
            coerce=int, widget=forms.RadioSelect,
        )
    results = None
    if request.method == "POST" and form.is_valid():
        results = []
        for index, question in enumerate(questions, 1):
            selected = form.cleaned_data[str(index)]
            correct = question["correct"]
            results.append({
                "question": question["question"], "passed": selected == correct,
                "answer": question["options"][correct], "explanation": question["explanation"],
            })
    return render(request, "practice_quiz.html", {
        "work": work, "form": form, "results": results,
        "score": sum(item["passed"] for item in results or []), "total": len(questions),
    })


@login_required
def thesis_status(request, pk):
    work = get_object_or_404(Thesis, user=request.user, pk=pk)
    return JsonResponse({"state": work.status, "progress": work.stage, "label": tr(work.status, lang(request))})


@login_required
def download(request, pk):
    work = get_object_or_404(own_projects(request.user), pk=pk, status="ready")
    return download_work(work)


@login_required
def download_answers(request, pk):
    work = get_object_or_404(Thesis, user=request.user, pk=pk, status="ready", kind__in=("quiz", "crossword"))
    return download_work(work, solution=True)


@login_required
@require_POST
def thesis_action(request, pk):
    work = get_object_or_404(Thesis, user=request.user, pk=pk)
    action = request.POST.get("action")
    if action in {"archive", "restore"}:
        Thesis.objects.filter(pk=pk).update(archived=action == "archive")
        return redirect("works")
    if action == "cancel" and (work.kind != Thesis.Kind.THESIS or settings.LEGACY_DIPLOMA_WORKER_ENABLED):
        changed = Thesis.objects.filter(pk=pk, user=request.user, status__in=("queued", "running")).update(
            status=Thesis.State.CANCELLED, lease="", expires=None, error="", changed=timezone.now(),
        )
        feedback(request, "cancelled" if changed else "permission_error", "success" if changed else "error")
        return redirect("thesis", pk=pk)
    if action == "retry" and work.kind == Thesis.Kind.THESIS and not settings.LEGACY_DIPLOMA_WORKER_ENABLED:
        feedback(request, "thesis_paused")
    elif action == "retry":
        cfg = config()
        if not cfg.generation_enabled or not ((settings.DEBUG and request.user.demo) or available(cfg, request.user)):
            feedback(request, "setup_error")
        else:
            try:
                create_thesis(request.user, {}, retry=work)
            except FlowError as error:
                feedback(request, str(error))
    elif action == "save" and work.kind == "thesis" and work.status == "ready":
        for key, _, _, path, multiple in document_fields(work.content, work.language):
            value = request.POST.get(key, "").strip()
            needed = key not in {"appendix", "references"}
            valid = (not needed or bool(value)) and len(value) <= (160 if path[-1] == "title" else 16000)
            if not valid:
                feedback(request, "field_error")
                return redirect("thesis", pk=pk)
            node = work.content
            for part in path[:-1]:
                node = node[part]
            node[path[-1]] = [line.strip() for line in value.splitlines() if line.strip()] if multiple else value
        work.save(update_fields=["content", "changed"])
        feedback(request, "saved_ok", "success")
    else:
        feedback(request, "permission_error")
    return redirect("thesis", pk=pk)


@login_required
def profile(request):
    needs_password = not request.user.has_usable_password() and not request.user.demo
    role_locked = bool(request.user.institution)
    submitted = request.POST if request.method == "POST" else None
    profile_form = ProfileForm(submitted, instance=request.user, language=lang(request))
    password_requested = submitted is not None and not request.user.demo and (
        needs_password or any(submitted.get(name) for name in ("old_password", "new_password1", "new_password2"))
    )
    credentials = password_form(request.user, submitted if password_requested else None, lang(request),
                                profile_form if password_requested else None)
    if submitted is not None:
        profile_valid = profile_form.is_valid()
        password_valid = not password_requested or credentials.is_valid()
        if profile_valid and password_valid:
            user = save_profile(profile_form, credentials if password_requested else None)
            if user is not None:
                if password_requested:
                    update_session_auth_hash(request, user)
                feedback(request, "saved_ok", "success")
                return redirect("workspace" if needs_password else "profile")
    return render(request, "profile.html", {
        "profile_form": profile_form, "credentials": credentials, "needs_password": needs_password,
        "role_locked": role_locked, "levels": LEVELS,
    })


@login_required
def billing(request):
    subscriptions = Subscription.objects.filter(user=request.user, ends__gt=timezone.now()).select_related("order")
    return render(request, "billing.html", {"orders": Order.objects.filter(user=request.user), "subscriptions": subscriptions})


@login_required
@require_POST
def buy(request, code):
    try:
        order, created = create_order(request.user, code, lang(request))
    except FlowError as error:
        feedback(request, str(error))
        return redirect("plans")
    if not created and (not order.plan_id or order.plan.code != code):
        feedback(request, "pending_order")
    elif order.status == "new" and not (settings.DEBUG and request.user.demo):
        return redirect(f"https://t.me/{settings.TELEGRAM_BOT_USERNAME}?start=p_{order.token}")
    return redirect("order", pk=order.pk)


@login_required
def order_detail(request, pk):
    order = get_object_or_404(Order, pk=pk, user=request.user)
    return render(request, "order.html", {
        "order": order, "deadline": order.submitted + timedelta(hours=24) if order.submitted else None,
        "bot_url": f"https://t.me/{settings.TELEGRAM_BOT_USERNAME}?start=p_{order.token}",
        "demo": settings.DEBUG and request.user.demo,
    })


@login_required
def order_status(request, pk):
    order = get_object_or_404(Order, pk=pk, user=request.user)
    return JsonResponse({"state": order.status})


@login_required
@require_POST
def order_action(request, pk):
    order = get_object_or_404(Order, pk=pk, user=request.user)
    if request.POST.get("action") == "cancel":
        Order.objects.filter(pk=pk, status="new").update(status="cancelled")
    elif settings.DEBUG and request.user.demo and request.POST.get("action") == "demo":
        Order.objects.filter(pk=pk, status="new").update(opened=timezone.now())
        sample_id = f"demo_{order.token}"
        receive_receipt(order, {"file_id": sample_id, "file_unique_id": sample_id}, "demo")
    else:
        feedback(request, "permission_error")
    return redirect("order", pk=pk)


@login_required
def support(request):
    if request.method == "POST":
        subject, body = (request.POST.get(key, "").strip() for key in ("subject", "body"))
        if subject and body and len(subject) <= 120 and len(body) <= 3000:
            Ticket.objects.create(user=request.user, subject=subject, body=body)
            feedback(request, "saved_ok", "success")
            return redirect("support")
        feedback(request, "field_error")
    return render(request, "support.html", {"tickets": Ticket.objects.filter(user=request.user).order_by("-created")})


def superuser(view):
    @login_required
    @wraps(view)
    def protected(request, *args, **kwargs):
        if not request.user.is_active or not request.user.is_superuser:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return protected


@superuser
def control(request):
    today = timezone.localdate()
    start = today - timedelta(days=13)
    totals = dict(Thesis.objects.filter(created__date__gte=start).annotate(day=TruncDate("created"))
                  .values("day").annotate(n=Count("pk")).values_list("day", "n"))
    peak = max([1, *totals.values()])
    activity = [{"day": day, "count": totals.get(day, 0), "height": round(100 * totals.get(day, 0) / peak, 2)}
                for day in (start + timedelta(days=n) for n in range(14))]
    
    # Recent user activity
    recent_users = User.objects.filter(is_staff=False, is_superuser=False).order_by("-date_joined")[:10]
    
    # User statistics by role
    student_count = User.objects.filter(role='student', is_staff=False).count()
    teacher_count = User.objects.filter(role='teacher', is_staff=False).count()
    
    return render(request, "control.html", {
        "counts": {
            "users": User.objects.filter(demo=False, is_staff=False).count(), 
            "works": Thesis.objects.count(),
            "ready": Thesis.objects.filter(status="ready").count(),
            "review": Order.objects.filter(status="review").count(),
            "students": student_count,
            "teachers": teacher_count,
        },
        "activity": activity, 
        "recent_orders": Order.objects.select_related("user")[:6],
        "recent_users": recent_users,
    })


@superuser
def payments(request):
    cutoff = timezone.now() - timedelta(hours=24)
    orders = Order.objects.select_related("user", "reviewer").order_by("-submitted", "-created")
    pending = orders.filter(status="review")
    history = Paginator(orders.exclude(status="review"), 30).get_page(request.GET.get("page"))
    return render(request, "payments.html", {"pending": pending, "history": history, "cutoff": cutoff})


@superuser
@require_POST
def payment_decision(request, pk):
    get_object_or_404(Order, pk=pk)
    action = request.POST.get("action")
    if action not in {"approve", "reject"}:
        raise Http404
    try:
        decide_order(pk, request.user, action == "approve", request.POST.get("notes", "").strip()[:300])
        feedback(request, "saved_ok", "success")
    except FlowError as error:
        feedback(request, str(error))
    return redirect("payments")


@superuser
def receipt(request, pk):
    order = get_object_or_404(Order, pk=pk)
    if not order.receipt_id:
        raise Http404
    if order.receipt_type == "demo":
        return HttpResponse("PROVIA demo receipt", content_type="text/plain")
    try:
        remote = receipt_stream(order.receipt_id)
    except (OSError, ValueError, KeyError):
        return HttpResponse(tr("setup_error", lang(request)), status=502)
    response = FileResponse(remote, as_attachment=True, filename=f"provia-receipt-{pk}", content_type="application/octet-stream")
    response["X-Content-Type-Options"] = "nosniff"
    return response


@superuser
def user_activity(request, user_id):
    """Everything one person has made, ordered and asked."""
    person = get_object_or_404(User, pk=user_id, is_staff=False, is_superuser=False)
    works = Thesis.objects.filter(user=person).order_by("-created", "pk")
    counts = dict(works.order_by().values_list("kind").annotate(n=Count("pk")))
    stats = {
        "total": works.count(), "ready": works.filter(status="ready").count(),
        "progress": works.filter(status__in=["queued", "running"]).count(),
        "failed": works.filter(status="failed").count(),
    }
    kind = request.GET.get("kind", "")
    if kind in Thesis.Kind.values:
        works = works.filter(kind=kind)
    page = Paginator(works, 20).get_page(request.GET.get("page"))
    return render(request, "admin_user_activity.html", {
        "person": person, "works": page, "page": page, "stats": stats, "kind": kind,
        "kinds": [(value, counts[value]) for value in Thesis.Kind.values if value in counts],
        "subscriptions": Subscription.objects.filter(user=person).select_related("order")[:10],
        "orders": Order.objects.filter(user=person)[:10],
        "tickets": Ticket.objects.filter(user=person).order_by("-created")[:10],
        "now": timezone.now(),
    })


@superuser
def work_view(request, pk):
    """Read-only view of a user's document for the administrator."""
    work = get_object_or_404(Thesis.objects.select_related("user"), pk=pk)
    fields = []
    if work.kind == "thesis" and work.status == "ready":
        fields = [(label, value) for _, label, value, _, _ in document_fields(work.content, work.language)]
    return render(request, "admin_work.html", {
        "work": work, "essay": work.kind in ESSAYS, "fields": fields,
        "spec": WORK_TYPES.get(work.kind, {"format": "DOCX"}),
    })
