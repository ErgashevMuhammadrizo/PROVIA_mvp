from dataclasses import dataclass
from uuid import UUID

from django import forms
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .exports import download_work
from .i18n import tr
from .models import Notice, Plan, SiteConfig, Subscription, Thesis, Ticket, User
from .views import feedback, lang, superuser


class PlanForm(forms.ModelForm):
    class Meta:
        model = Plan
        fields = ("code", "name_uz", "name_ru", "name_en", "price", "quota", "days", "active")

    def clean(self):
        data = super().clean()
        code, price = data.get("code"), data.get("price")
        if self.instance.pk and self.instance.code == "free" and code != "free":
            self.add_error("code", tr("admin_free_code", self.language))
        if code and price is not None and (code == "free") != (price == 0):
            self.add_error("price", tr("admin_free_price", self.language))
        return data


@dataclass(frozen=True)
class Section:
    model: type
    title: str
    columns: tuple
    search: tuple
    detail: tuple = ()
    editable: tuple = ()
    create: bool = False
    related: tuple = ()


SECTIONS = {
    "users": Section(User, "users", ("username", "first_name", "last_name", "role", "phone", "is_active"),
                     ("username", "first_name", "last_name", "phone", "telegram_id"),
                     ("username", "phone", "telegram_id", "is_superuser", "demo"),
                     ("first_name", "last_name", "role", "institution", "field_of_study", "academic_level", "course",
                      "group", "subject_expertise", "department", "position", "is_active")),
    "works": Section(Thesis, "works", ("topic", "kind", "user", "status", "stage", "created"),
                     ("topic", "user__username", "user__phone"),
                     ("topic", "kind", "user", "status", "stage", "error", "language", "brief", "created"),
                     ("archived",), related=("user",)),
    "generations": Section(
        Thesis, "generation_jobs", ("topic", "kind", "user", "status", "stage", "attempts", "changed"),
        ("topic", "user__username", "error"),
        ("topic", "kind", "status", "stage", "attempts", "error", "created", "changed", "expires"),
        related=("user",),
    ),
    "plans": Section(Plan, "plans", ("name_uz", "code", "price", "quota", "days", "active"),
                     ("name_uz", "name_ru", "name_en", "code"), create=True, editable=PlanForm.Meta.fields),
    "subscriptions": Section(Subscription, "billing", ("user", "order", "starts", "ends"),
                             ("user__username", "user__phone", "order__plan_name"), related=("user", "order")),
    "tickets": Section(Ticket, "support", ("subject", "user", "created"), ("subject", "user__username"),
                       ("subject", "user", "body", "created"), ("reply",), related=("user",)),
    "notifications": Section(Notice, "admin_notices", ("chat", "method", "attempts", "due", "sent"), ("chat",)),
}


def section_for(name):
    if name not in SECTIONS:
        raise Http404
    return SECTIONS[name]


def field_label(model, name, language):
    labels = {"username": "username", "first_name": "first", "last_name": "last",
              "is_active": "admin_active", "role": "role", "institution": "institution",
              "field_of_study": "field_of_study", "academic_level": "academic_level", "course": "course",
              "group": "group", "subject_expertise": "subject_expertise", "department": "department",
              "position": "position", "is_superuser": "admin", "telegram_id": "admin_chat"}
    return tr(labels[name], language) if name in labels else str(model._meta.get_field(name).verbose_name).capitalize()


def field_value(obj, name, language):
    value = getattr(obj, name)
    if name in {"status", "kind", "role"}:
        return tr(value, language)
    if name == "order":
        return f"#{value.pk} · {value.plan_name}"
    if isinstance(value, bool):
        return tr("yes" if value else "no", language)
    return value


@superuser
def section_list(request, section):
    spec = section_for(section)
    rows = spec.model.objects.order_by(*spec.model._meta.ordering, "pk")
    if spec.related:
        rows = rows.select_related(*spec.related)
    query = request.GET.get("q", "").strip()[:100]
    if query:
        filters = Q()
        for name in spec.search:
            filters |= Q(**{f"{name}__icontains": query})
        rows = rows.filter(filters)
    states = Thesis.State.values if section == "generations" else []
    state = request.GET.get("state", "")
    if state in states:
        rows = rows.filter(status=state)
    page = Paginator(rows, 24).get_page(request.GET.get("page"))
    language = lang(request)
    return render(request, "manage_list.html", {
        "section": section, "title_key": spec.title, "can_create": spec.create, "query": query, "page": page,
        "states": states, "state": state,
        "columns": [field_label(spec.model, name, language) for name in spec.columns],
        "rows": [(row, [field_value(row, name, language) for name in spec.columns]) for row in page],
    })


def render_editor(request, section, title_key, form, details=(), obj=None, can_delete=False):
    return render(request, "manage_edit.html", {
        "section": section, "title_key": title_key, "form": form, "details": details, "obj": obj, "can_delete": can_delete,
    })


@superuser
@require_http_methods(["GET", "POST"])
def section_edit(request, section, pk=None):
    spec = section_for(section)
    if pk is None and not spec.create:
        raise Http404
    if pk is not None:
        try:
            pk = UUID(pk) if spec.model is Thesis else int(pk)
        except ValueError:
            raise Http404 from None
    obj = get_object_or_404(spec.model, pk=pk) if pk is not None else None
    can_delete = isinstance(obj, Plan) and obj.code != "free"
    if request.method == "POST" and request.POST.get("action") == "delete":
        if not can_delete or request.POST.get("confirm_delete") != "yes":
            raise Http404
        spec.model.objects.filter(pk=obj.pk, code=obj.code).delete()
        feedback(request, "saved_ok", "success")
        return redirect("control_list", section=section)
    editable = spec.editable
    if isinstance(obj, User) and (obj.is_superuser or obj.is_staff):
        editable = ()
    form = None
    if editable:
        model_form = PlanForm if spec.model is Plan else forms.modelform_factory(spec.model, fields=editable)
        form = model_form(request.POST if request.method == "POST" else None, instance=obj)
        form.language = lang(request)
        for name, field in form.fields.items():
            field.label = field_label(spec.model, name, form.language)
        if request.method == "POST" and form.is_valid():
            if isinstance(obj, User):
                User.objects.filter(pk=obj.pk, is_superuser=False, is_staff=False).update(**form.cleaned_data)
            elif isinstance(obj, (Thesis, Ticket)):
                spec.model.objects.filter(pk=obj.pk).update(**form.cleaned_data)
            else:
                form.save()
            feedback(request, "saved_ok", "success")
            return redirect("control_list", section=section)
    elif request.method == "POST":
        raise Http404
    names = spec.detail or (spec.columns if form is None else ())
    details = [(field_label(spec.model, name, lang(request)), field_value(obj, name, lang(request))) for name in names]
    return render_editor(request, section, spec.title, form, details, obj=obj, can_delete=can_delete)


@superuser
@require_http_methods(["GET", "POST"])
def control_settings(request):
    settings_form = forms.modelform_factory(SiteConfig, fields=(
        "signup_enabled", "generation_enabled", "sales_enabled", "provider", "model_override",
        "card_number", "card_owner", "instructions",
    ))
    form = settings_form(request.POST if request.method == "POST" else None, instance=SiteConfig.current())
    if request.method == "POST" and form.is_valid():
        form.save()
        feedback(request, "saved_ok", "success")
        return redirect("control_settings")
    return render_editor(request, "settings", "settings", form)


@superuser
def work_docx(request, pk):
    work = get_object_or_404(Thesis, pk=pk, status="ready")
    return download_work(work)


@superuser
def work_answers(request, pk):
    work = get_object_or_404(Thesis, pk=pk, status="ready", kind__in=("quiz", "crossword"))
    return download_work(work, solution=True)


@superuser
def work_reference(request, pk):
    """The file the user uploaded as a design sample."""
    work = get_object_or_404(Thesis, pk=pk)
    if not work.reference_document:
        raise Http404
    try:
        stream = work.reference_document.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    extension = work.reference_document.name.rsplit(".", 1)[-1]
    return FileResponse(stream, as_attachment=True, filename=f"reference-{work.pk}.{extension}")
