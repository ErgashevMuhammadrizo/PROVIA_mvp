import re
from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from django.conf import settings
from django.utils import timezone

from .ai import request_json
from .i18n import tr
from .models import AccessRequest, Notice, Order, Plan, SiteConfig, User
from .services import FlowError, create_order, decide_order, receive_receipt, telegram_admin_id, verify_contact


def telegram(method, **payload):
    result = request_json(f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/{method}", {}, payload, timeout=40)
    return result["result"]


def receipt_stream(file_id):
    file = telegram("getFile", file_id=file_id)
    path = file["file_path"]
    return urlopen(f"https://api.telegram.org/file/bot{settings.TELEGRAM_BOT_TOKEN}/{path}", timeout=20)


def send(chat, body, **extra):
    telegram("sendMessage", chat_id=chat, text=body, **extra)


def send_due():
    for notice in Notice.objects.filter(sent__isnull=True, due__lte=timezone.now()).order_by("due")[:10]:
        try:
            telegram(notice.method, chat_id=notice.chat, **notice.data)
        except (URLError, TimeoutError, KeyError, ValueError):
            notice.attempts += 1
            notice.due = timezone.now() + timedelta(seconds=min(3600, 15 * 2 ** min(notice.attempts, 8)))
            notice.save(update_fields=["attempts", "due"])
        else:
            notice.sent = timezone.now()
            notice.save(update_fields=["sent"])


def private_sender(message, sender):
    chat = message.get("chat", {})
    return chat.get("type") == "private" and chat.get("id") == sender.get("id") and not sender.get("is_bot")


def language_for(user, sender):
    language = user.lang if user else (sender.get("language_code") or "uz").split("-")[0]
    return language if language in {"uz", "ru", "en"} else "uz"


def send_order(uid, order, lang):
    if order.status != "new":
        send(uid, f"PROVIA #{order.pk} · {tr(order.status, lang)}")
        return
    if not Order.objects.filter(pk=order.pk, status="new").update(opened=timezone.now()):
        order.refresh_from_db()
        send(uid, f"PROVIA #{order.pk} · {tr(order.status, lang)}")
        return
    send(uid, (
        f"PROVIA #{order.pk} · {order.plan_name}\n"
        f"{tr('amount', lang)}: {order.price:,} {tr('currency', lang)}\n"
        f"{tr('card', lang)}: {order.card_number}\n"
        f"{tr('card_owner', lang)}: {order.card_owner}\n\n"
        f"{tr('receipt_send', lang)}"
    ), reply_markup={"remove_keyboard": True})


def send_plans(uid, lang):
    plans = list(Plan.objects.filter(active=True, price__gt=0))
    if not SiteConfig.current().sales_enabled or not plans:
        send(uid, tr("unavailable", lang))
        return
    buttons = [[{
        "text": f"{plan.name(lang)} · {plan.price:,} {tr('currency', lang)}",
        "callback_data": f"buy:{plan.code}",
    }] for plan in plans]
    send(uid, tr("bot_pick_plan", lang), reply_markup={"inline_keyboard": buttons})


def send_admin(uid, lang):
    orders = Order.objects.filter(status="review")[:15]
    buttons = [[
        {"text": f"#{order.pk} · {tr('receipt', lang)}", "callback_data": f"review:view:{order.pk}"},
    ] for order in orders]
    if buttons:
        send(uid, tr("bot_pending", lang) + "\n" + "\n".join(
            f"#{order.pk} · {order.plan_name} · {order.price:,}" for order in orders
        ), reply_markup={"inline_keyboard": buttons})
    else:
        send(uid, tr("empty", lang))


def handle_callback(callback):
    message, sender = callback.get("message", {}), callback.get("from", {})
    if not private_sender(message, sender):
        return
    uid = sender["id"]
    user = User.objects.filter(telegram_id=uid, is_active=True).first()
    lang = language_for(user, sender)
    data = callback.get("data", "")
    review = re.fullmatch(r"review:(approve|reject|view):([0-9]{1,19})", data)
    purchase = re.fullmatch(r"buy:([-a-zA-Z0-9_]{1,35})", data)
    if review and int(review[2]) >= 2**63:
        review = None
    result = "permission_error"
    order = None
    receipt = None
    if review and uid == telegram_admin_id():
        order_id = int(review[2])
        if review[1] == "view":
            receipt = Order.objects.filter(pk=order_id, status="review", receipt_type__in=["photo", "document"]).first()
            result = "receipt" if receipt else "bot_order_closed"
        elif Order.objects.filter(pk=order_id).exists():
            try:
                decide_order(order_id, None, review[1] == "approve", "", telegram_id=uid)
                result = "approved" if review[1] == "approve" else "rejected"
            except FlowError:
                result = "bot_order_closed"
    elif purchase and user:
        try:
            order, _ = create_order(user, purchase[1], lang)
            result = "saved_ok"
        except FlowError as error:
            result = str(error)
    try:
        telegram("answerCallbackQuery", callback_query_id=callback["id"], text=tr(result, lang))
    except HTTPError as error:
        if error.code != 400:
            raise
    if receipt:
        kind = receipt.receipt_type
        telegram(
            "sendPhoto" if kind == "photo" else "sendDocument", chat_id=uid,
            caption=f"PROVIA #{receipt.pk} · {receipt.plan_name} · {receipt.price:,} {tr('currency', lang)}",
            reply_markup={"inline_keyboard": [[
                {"text": tr("approve", lang), "callback_data": f"review:approve:{receipt.pk}"},
                {"text": tr("reject", lang), "callback_data": f"review:reject:{receipt.pk}"},
            ]]},
            **{kind: receipt.receipt_id},
        )
    elif order:
        send_order(uid, order, lang)
    elif result in {"approved", "rejected"}:
        send(uid, f"PROVIA #{order_id} · {tr(result, lang)}")


def handle(update):
    if "callback_query" in update:
        handle_callback(update["callback_query"])
        return
    msg = update.get("message", {})
    sender = msg.get("from", {})
    if not private_sender(msg, sender):
        return
    uid = sender["id"]
    user = User.objects.filter(telegram_id=uid, is_active=True).first()
    lang = language_for(user, sender)
    words = msg.get("text", "").split()
    command = words[0].split("@")[0] if words else ""
    if command == "/id":
        send(uid, str(uid))
        return
    if command == "/admin":
        if uid == telegram_admin_id():
            send_admin(uid, lang)
        else:
            send(uid, tr("permission_error", lang))
        return
    if command == "/plans":
        if user:
            send_plans(uid, lang)
        else:
            send(uid, tr("bot_link", lang))
        return
    if command == "/payment" and user:
        order = Order.objects.filter(user=user, status__in=["new", "review"]).first()
        if order:
            send_order(uid, order, lang)
        else:
            send_plans(uid, lang)
        return
    active_requests = AccessRequest.objects.filter(expires__gt=timezone.now(), used=False)
    if command == "/start":
        token = words[1] if len(words) == 2 else ""
        if token.startswith("a_"):
            attempt = active_requests.filter(token=token[2:]).first()
            if attempt and not attempt.user_id:
                active_requests.filter(pk=attempt.pk, user__isnull=True).update(telegram_id=uid)
                send(uid, tr("first_contact", attempt.lang), reply_markup={
                    "keyboard": [[{"text": tr("share_contact", attempt.lang), "request_contact": True}]],
                    "resize_keyboard": True, "one_time_keyboard": True,
                })
                return
            if attempt and attempt.telegram_id == uid and attempt.user_id:
                send(uid, tr("verified", attempt.lang), reply_markup={"remove_keyboard": True})
                return
        if token.startswith("p_") and user:
            order = Order.objects.filter(token=token[2:], user=user).first()
            if order:
                send_order(uid, order, lang)
                return
        if not token and uid == telegram_admin_id():
            send(uid, tr("bot_admin_menu", lang))
        elif not token and user:
            send_plans(uid, lang)
        else:
            send(uid, tr("bot_link", lang))
        return

    if "contact" in msg:
        attempt = active_requests.filter(telegram_id=uid).order_by("-created").first()
        if attempt and verify_contact(attempt.pk, uid, msg["contact"]):
            send(uid, tr("verified", attempt.lang), reply_markup={"remove_keyboard": True})
        else:
            send(uid, tr("bad_contact", attempt.lang if attempt else lang))
        return

    if user and ("photo" in msg or "document" in msg):
        order = Order.objects.filter(user=user, status__in=["new", "review"], opened__isnull=False).order_by("-opened").first()
        if order and order.status == "review":
            send(uid, tr("review_hint", lang))
            return
        kind = "photo" if msg.get("photo") else "document"
        file = msg["photo"][-1] if kind == "photo" else msg.get("document", {})
        valid_type = kind == "photo" or file.get("mime_type") in {"application/pdf", "image/jpeg", "image/png", "image/webp"}
        if (order and file.get("file_id") and file.get("file_unique_id") and valid_type
                and 0 < file.get("file_size", 0) <= 10 * 1024 * 1024 and receive_receipt(order, file, kind)):
            send(uid, tr("review_hint", lang))
        else:
            send(uid, tr("receipt_bad", lang))
        return
    if user and Order.objects.filter(user=user, status="new", opened__isnull=False).exists():
        send(uid, tr("receipt_send", lang))
    else:
        send(uid, tr("bot_link", lang))
