import re
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from .i18n import tr
from .models import AccessRequest, Notice, Order, Plan, SiteConfig, Subscription, Thesis, User


class FlowError(Exception):
    pass


def normalize_phone(value):
    if not re.fullmatch(r"[+0-9 ()-]+", value, flags=re.ASCII):
        return ""
    digits = re.sub(r"[^0-9]", "", value)
    if len(digits) == 9:
        digits = "998" + digits
    return "+" + digits if len(digits) == 12 and digits.startswith("998") else ""


def grant_for(user):
    now = timezone.now()
    sub = Subscription.objects.filter(user=user, starts__lte=now, ends__gt=now).select_related("order").first()
    if sub:
        return sub, sub.order, sub.order.quota, sub.order.access
    plan = Plan.objects.filter(code="free", active=True, price=0).first()
    return None, plan, plan.quota if plan else 0, 0


def allowance(user):
    sub, plan, limit, access = grant_for(user)
    used = Thesis.objects.filter(user=user, subscription=sub).exclude(status__in=(Thesis.State.FAILED, Thesis.State.CANCELLED)).count()
    return sub, plan, max(limit - used, 0), access


@transaction.atomic
def create_thesis(user, data, retry=None):
    user = User.objects.select_for_update().get(pk=user.pk, is_active=True)
    request_id = data.pop("request_id", None)
    if request_id:
        existing = Thesis.objects.filter(pk=request_id, user=user).first()
        if existing:
            return existing
        if Thesis.objects.filter(pk=request_id).exists():
            raise FlowError("permission_error")
    sub, _, remaining, access = allowance(user)
    if not remaining:
        raise FlowError("quota_error")
    if retry:
        locked = Thesis.objects.select_for_update().get(pk=retry.pk, user=user)
        diploma_paused = locked.kind == Thesis.Kind.THESIS and not settings.LEGACY_DIPLOMA_WORKER_ENABLED
        if locked.status not in (Thesis.State.FAILED, Thesis.State.CANCELLED) or diploma_paused or locked.depth > access:
            raise FlowError("permission_error")
        locked.subscription = sub
        locked.status = "queued"
        locked.stage = 0
        locked.attempts = 0
        locked.error = ""
        locked.expires = None
        locked.archived = False
        if data:
            if locked.layout.get("research") is None:
                locked.layout["research"] = {}
            locked.layout["research"].update(keywords=data.get("search_terms", ""), dois=data.get("dois", []))
        locked.save(update_fields=[
            "subscription", "status", "stage", "attempts", "error", "expires", "archived", "layout", "changed",
        ])
        return locked
    if data.get("kind", Thesis.Kind.THESIS) == Thesis.Kind.THESIS:
        raise FlowError("thesis_paused")
    snapshot = {"color": "14213D", "accent": "B8935A", "font": "Calibri", "cover": "rule", "focus": "Academic"}
    snapshot["research"] = {"keywords": data.pop("search_terms", ""), "dois": data.pop("dois", [])}
    return Thesis.objects.create(pk=request_id or uuid4(), user=user, subscription=sub, layout=snapshot, depth=access, **data)


def telegram_admin_id():
    raw = settings.TELEGRAM_ADMIN_ID or settings.TELEGRAM_ADMIN_CHAT_ID
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if 0 < value < 2**63 else None


@transaction.atomic
def create_order(user, code, lang):
    user = User.objects.select_for_update().get(pk=user.pk, is_active=True)
    existing = Order.objects.filter(user=user, status__in=["new", "review"]).first()
    if existing:
        return existing, False
    plan = Plan.objects.filter(code=code, active=True, price__gt=0).first()
    config = SiteConfig.current()
    if not plan or not config.sales_enabled:
        raise FlowError("permission_error")
    demo = settings.DEBUG and user.demo
    if not demo and not all((settings.TELEGRAM_BOT_USERNAME, settings.TELEGRAM_BOT_TOKEN,
                             config.card_number, config.card_owner, user.telegram_id)):
        raise FlowError("setup_error")
    return Order.objects.create(
        user=user, plan=plan, plan_name=plan.name(lang), price=plan.price,
        quota=plan.quota, access=plan.access, days=plan.days,
        card_number=config.card_number if not demo else "0000 0000 0000 0000",
        card_owner=config.card_owner if not demo else "PROVIA DEMO",
    ), True


@transaction.atomic
def verify_contact(attempt_id, telegram_id, contact):
    attempt = AccessRequest.objects.select_for_update().get(pk=attempt_id)
    if (attempt.expires <= timezone.now() or attempt.used or attempt.telegram_id != telegram_id
            or contact.get("user_id") != telegram_id or normalize_phone(contact.get("phone_number", "")) != attempt.phone):
        return False
    if attempt.user_id:
        return attempt.user.is_active and attempt.user.telegram_id == telegram_id
    user = User.objects.filter(phone=attempt.phone).first()
    if user is None:
        if not attempt.signup or not SiteConfig.current().signup_enabled:
            return False
        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    username=f"tg_{telegram_id}", first_name=attempt.first, last_name=attempt.last,
                    phone=attempt.phone, telegram_id=telegram_id, lang=attempt.lang, **attempt.profile,
                )
        except IntegrityError:
            user = User.objects.filter(phone=attempt.phone, telegram_id=telegram_id).first()
    if (user is None or not user.is_active or user.is_staff or user.is_superuser
            or user.has_usable_password() or user.telegram_id != telegram_id):
        return False
    if attempt.signup and attempt.profile:
        User.objects.filter(pk=user.pk).update(**attempt.profile)
    attempt.user = user
    attempt.save(update_fields=["user"])
    return True


def notify(chat, message, **options):
    if chat:
        Notice.objects.create(chat=chat, method="sendMessage", data={"text": message, **options})


@transaction.atomic
def receive_receipt(order, file, kind):
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.status != "new" or not order.opened:
        return False
    try:
        with transaction.atomic():
            order.receipt_id = file["file_id"]
            order.receipt_unique_id = file["file_unique_id"]
            order.receipt_type = kind
            order.status = "review"
            order.submitted = timezone.now()
            order.save(update_fields=["receipt_id", "receipt_unique_id", "receipt_type", "status", "submitted"])
    except IntegrityError:
        return False
    admin_id = telegram_admin_id()
    review_chat = admin_id or settings.TELEGRAM_ADMIN_CHAT_ID
    if review_chat and kind != "demo":
        url = f"{settings.APP_URL}/control/payments/#{order.pk}"
        caption = f"PROVIA #{order.pk} · {order.plan_name}\n{order.price:,} UZS\n{order.user} · {order.user.phone}"
        buttons = []
        if admin_id:
            buttons.append([
                {"text": "Tasdiqlash", "callback_data": f"review:approve:{order.pk}"},
                {"text": "Rad etish", "callback_data": f"review:reject:{order.pk}"},
            ])
        if url.startswith("https://"):
            buttons.append([{"text": "PROVIA · Admin", "url": url}])
        params = {"caption": caption, "photo" if kind == "photo" else "document": order.receipt_id}
        if buttons:
            params["reply_markup"] = {"inline_keyboard": buttons}
        Notice.objects.create(
            chat=int(review_chat), method="sendPhoto" if kind == "photo" else "sendDocument", data=params,
        )
    return True


@transaction.atomic
def decide_order(order_id, reviewer, approve, notes, *, telegram_id=None):
    if telegram_id is not None:
        if telegram_id != telegram_admin_id():
            raise FlowError("permission_error")
        reviewer = User.objects.filter(telegram_id=telegram_id, is_superuser=True, is_active=True).first()
    elif reviewer is None or not reviewer.is_active or not reviewer.is_superuser:
        raise FlowError("permission_error")
    owner = Order.objects.only("user_id").get(pk=order_id)
    user = User.objects.select_for_update().get(pk=owner.user_id)
    order = Order.objects.select_for_update().get(pk=order_id)
    if order.status != "review":
        raise FlowError("permission_error")
    now = timezone.now()
    if approve:
        latest_end = Subscription.objects.filter(user=user, ends__gt=now).aggregate(end=Max("ends"))["end"]
        start = latest_end or now
        Subscription.objects.create(user=user, order=order, starts=start, ends=start + timedelta(days=order.days))
    order.status = "approved" if approve else "rejected"
    order.reviewed, order.reviewer, order.notes = now, reviewer, notes
    order.reviewed_by_telegram_id = telegram_id
    order.save(update_fields=["status", "reviewed", "reviewer", "notes", "reviewed_by_telegram_id"])
    if not user.demo:
        notify(user.telegram_id, f"PROVIA #{order.pk} · {tr(order.status, user.lang)}" + (f"\n{notes}" if notes else ""))
