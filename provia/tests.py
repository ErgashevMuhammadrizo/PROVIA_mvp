import json
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from docx import Document
from pptx import Presentation

from .academic import DEMO_SOURCE, DEMO_WORDS, WORK_TYPES
from .ai import process_one, provider_text
from .i18n import tr
from .bot import handle
from .models import AccessRequest, Notice, Order, Plan, SiteConfig, Subscription, Thesis, User
from .services import allowance, create_thesis


@override_settings(DEBUG=True, LEGACY_DIPLOMA_WORKER_ENABLED=False, SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False,
                   TELEGRAM_ADMIN_ID="", TELEGRAM_BOT_TOKEN="test", TELEGRAM_BOT_USERNAME="proviatest",
                   TELEGRAM_ADMIN_CHAT_ID="701", AI_PROVIDER="gemini",
                   AI_MODELS={"gemini": ("fake", "test-model")})
class ProviaFlows(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_superuser("staff", password="test-password")
        self.admin_client = Client()
        self.admin_client.force_login(self.admin)

    @staticmethod
    def telegram(sender, **payload):
        return {"message": {"from": {"id": sender}, "chat": {"id": sender, "type": "private"}, **payload}}

    def signup(self, phone="901234567", telegram_id=440, client=None):
        client = client or self.client
        response = client.post(reverse("access"), {"first": "Muhammadrizo", "last": "Aliyev", "phone": phone, "role": "student",
                                                  "institution": "TATU", "field_of_study": "Economics",
                                                  "academic_level": "bachelor", "course": "2"})
        self.assertRedirects(response, reverse("wait_access"))
        attempt = AccessRequest.objects.get(phone="+998" + phone)
        with patch("provia.bot.send"):
            handle(self.telegram(telegram_id, text=f"/start a_{attempt.token}"))
            handle(self.telegram(telegram_id, contact={"user_id": telegram_id + 1, "phone_number": phone}))
            self.assertEqual(client.get(reverse("check_access")).json()["state"], "waiting")
            handle(self.telegram(telegram_id, contact={"user_id": telegram_id, "phone_number": "998" + phone}))
        self.assertEqual(client.get(reverse("check_access")).json()["state"], "verified")
        self.assertRedirects(client.post(reverse("finish_access")), reverse("profile"))
        self.assertEqual(client.get(reverse("check_access")).json()["state"], "expired")
        return User.objects.get(telegram_id=telegram_id)

    def test_telegram_registration_login_and_browser_binding(self):
        user = self.signup()
        stranger = Client()
        self.assertEqual(stranger.get(reverse("check_access")).json()["state"], "expired")
        self.client.post(reverse("logout"))
        response = self.client.post(reverse("access"), {"mode": "activate", "phone": "90 123 45 67"})
        self.assertRedirects(response, reverse("wait_access"))
        attempt = AccessRequest.objects.order_by("-created").first()
        with patch("provia.bot.send"):
            handle(self.telegram(user.telegram_id, text=f"/start a_{attempt.token}"))
            handle(self.telegram(user.telegram_id, contact={"user_id": user.telegram_id, "phone_number": user.phone}))
        self.assertRedirects(self.client.post(reverse("finish_access")), reverse("profile"))
        self.assertEqual(User.objects.filter(phone=user.phone).count(), 1)
        self.assertContains(self.client.get(reverse("profile")), "new_password1")
        password = "Strong-grape.44-cloud"
        response = self.client.post(reverse("profile"), {
            "first_name": user.first_name, "last_name": user.last_name, "username": "member.rizo",
            "new_password1": password, "new_password2": password,
        })
        self.assertRedirects(response, reverse("workspace"))
        user.refresh_from_db()
        self.assertTrue(user.check_password(password))
        self.client.post(reverse("logout"))
        self.assertRedirects(self.client.post(reverse("login"), {
            "username": user.username, "password": password,
        }), reverse("workspace"))
        self.assertEqual(self.client.get(reverse("control")).status_code, 403)
        self.assertRedirects(stranger.post(reverse("login"), {
            "username": self.admin.username, "password": "test-password",
        }), reverse("control"))


    def test_real_flow_simulated_telegram_receipt_and_approve(self):
        user = self.signup()
        cfg = SiteConfig.current()
        cfg.card_number, cfg.card_owner = "1111 2222 3333 4444", "PROVIA TEST"
        cfg.save()
        response = self.client.post(reverse("buy", args=["pro"]))
        order = Order.objects.get(user=user)
        self.assertEqual(response.url, f"https://t.me/proviatest?start=p_{order.token}")
        self.assertEqual(order.price, 59000)
        Plan.objects.filter(code="pro").update(price=73000)
        with patch("provia.bot.send") as send:
            handle(self.telegram(user.telegram_id + 1, text=f"/start p_{order.token}"))
            self.assertNotIn(cfg.card_number, str(send.call_args))
            handle(self.telegram(user.telegram_id, text=f"/start p_{order.token}"))
            self.assertIn(cfg.card_number, str(send.call_args))
            photo = [{"file_id": "receipt1", "file_unique_id": "uniq1", "file_size": 200}]
            handle(self.telegram(user.telegram_id, photo=photo))
            handle(self.telegram(user.telegram_id, photo=photo))
        self.assertEqual(Notice.objects.filter(chat=701).count(), 1)
        order.refresh_from_db()
        self.assertEqual(order.status, "review")
        self.assertEqual(self.client.get(reverse("order_status", args=[order.pk])).json()["state"], "review")
        decision = reverse("payment_decision", args=[order.pk])
        self.assertEqual(self.client.post(decision, {"action": "approve"}).status_code, 403)
        self.assertEqual(Subscription.objects.count(), 0)
        for _ in range(2):
            self.admin_client.post(decision, {"action": "approve"})
        self.assertEqual(Subscription.objects.count(), 1)
        self.assertEqual(allowance(user)[2:], (5, 1))
        self.assertEqual(Notice.objects.filter(chat=user.telegram_id).count(), 1)
        self.assertEqual(self.admin_client.get(reverse("payments")).status_code, 200)

    @override_settings(TELEGRAM_ADMIN_ID="702")
    def test_bot_purchase_and_telegram_admin_decision(self):
        user = self.signup()
        SiteConfig.objects.filter(pk=1).update(card_number="1111 2222 3333 4444", card_owner="PROVIA TEST")

        def callback(uid, data):
            return {"callback_query": {"id": "cb", "from": {"id": uid}, "data": data,
                                       "message": {"chat": {"id": uid, "type": "private"}}}}

        with patch("provia.bot.telegram"), patch("provia.bot.send") as send:
            handle(self.telegram(user.telegram_id, text="/plans"))
            self.assertIn("buy:pro", str(send.call_args))
            handle(callback(user.telegram_id, "buy:pro"))
            order = Order.objects.get(user=user)
            handle(self.telegram(user.telegram_id, photo=[
                {"file_id": "rc", "file_unique_id": "rc-unique", "file_size": 500},
            ]))
            notice = Notice.objects.get(chat=702)
            self.assertEqual(notice.method, "sendPhoto")
            self.assertIn(f"review:approve:{order.pk}", str(notice.data["reply_markup"]))
            handle(callback(701, f"review:approve:{order.pk}"))
            self.assertFalse(Subscription.objects.exists())
            handle(callback(702, f"review:approve:{order.pk}"))
            handle(callback(702, f"review:approve:{order.pk}"))
        order.refresh_from_db()
        self.assertEqual(order.reviewed_by_telegram_id, 702)
        self.assertEqual(order.status, "approved")
        self.assertEqual(Subscription.objects.count(), 1)

    def test_language_and_custom_admin_forms(self):
        user = self.signup()
        catalog = reverse("works")
        self.assertRedirects(self.client.post(reverse("set_language"), {
            "language": "en", "next": catalog,
        }), catalog)
        self.assertContains(self.client.get(catalog), 'lang="en"')
        user.refresh_from_db()
        self.assertEqual(user.lang, "en")
        settings_url = reverse("control_settings")
        self.assertRedirects(self.admin_client.post(settings_url, {
            "card_number": "1111 2222 3333 4444", "card_owner": "PROVIA",
            "provider": "gemini", "model_override": "test-model",
            "sales_enabled": "on", "signup_enabled": "on", "generation_enabled": "on",
        }), settings_url)
        self.assertEqual(SiteConfig.current().model_override, "test-model")
        plans = reverse("control_list", args=["plans"])
        self.assertRedirects(self.admin_client.post(reverse("control_add", args=["plans"]), {
            "code": "trial-pro", "name_uz": "Sinov PRO", "name_ru": "Trial PRO", "name_en": "Trial PRO",
            "price": 20000, "quota": 1, "days": 7, "active": "on",
        }), plans)
        plan = Plan.objects.get(code="trial-pro")
        self.assertRedirects(self.admin_client.post(reverse("control_edit", args=["plans", plan.pk]), {
            "action": "delete", "confirm_delete": "yes",
        }), plans)
        free = Plan.objects.get(code="free")
        self.assertEqual(self.admin_client.post(reverse("control_edit", args=["plans", free.pk]), {
            "action": "delete", "confirm_delete": "yes",
        }).status_code, 404)
        self.assertTrue(Plan.objects.filter(pk=free.pk).exists())

    def test_demo_job_idempotency_permissions_and_docx(self):
        self.client.post(reverse("demo_login"))
        user = User.objects.get(demo=True)
        payload = {
            "request_id": str(uuid4()), "topic": "Methods for improving public service delivery",
            "brief": "Compare the published methods and propose an evaluation framework.",
            "language": "en", "size": 3,
        }
        for _ in range(2):
            self.assertEqual(self.client.post(reverse("new_kind", args=["report"]), payload).status_code, 302)
        self.assertEqual(Thesis.objects.filter(user=user).count(), 1)
        self.assertTrue(process_one())
        work = Thesis.objects.get()
        self.assertEqual(work.status, "ready")
        document = self.client.get(reverse("download", args=[work.pk]))
        self.assertIn("wordprocessingml", document["Content-Type"])
        paragraphs = Document(BytesIO(b"".join(document.streaming_content))).paragraphs
        self.assertIn(payload["topic"], [line.text for line in paragraphs])
        guest = Client()
        guest.post(reverse("demo_login"))
        self.assertEqual(guest.get(reverse("download", args=[work.pk])).status_code, 404)
        self.assertEqual(allowance(user)[2], 0)
        self.assertEqual(self.client.get(reverse("thesis", args=[work.pk])).status_code, 200)

    def test_public_and_admin_pages_render_in_three_languages(self):
        for language in ("uz", "ru", "en"):
            self.admin_client.cookies["django_language"] = language
            for route in ("home", "plans", "services", "about", "help", "control", "payments", "control_settings"):
                self.assertEqual(self.admin_client.get(reverse(route)).status_code, 200, route)
            for section in ("users", "works", "generations", "plans", "subscriptions", "tickets", "notifications"):
                self.assertEqual(self.admin_client.get(reverse("control_list", args=[section])).status_code, 200)
            self.assertEqual(Client().get(reverse("access")).status_code, 200)
        self.assertEqual(self.client.get("/templates/").status_code, 404)

    def test_all_academic_types_queue_render_and_export(self):
        free = Plan.objects.get(code="free")
        free.quota = 6
        free.save()
        self.client.post(reverse("demo_login"))
        work_url = reverse("new")
        self.assertContains(self.client.get(work_url), tr("thesis_paused"))
        for kind, product in WORK_TYPES.items():
            with self.subTest(kind=kind):
                kind_url = reverse("new_kind", args=[kind])
                self.assertContains(self.client.get(kind_url), product["format"])
                work_id = uuid4()
                payload = {"request_id": work_id, "topic": "The Water Cycle", "size": product["sizes"][0],
                           "language": "en"}
                self.assertRedirects(self.client.post(kind_url, payload), reverse("thesis", args=[work_id]))
                self.assertTrue(process_one())
                work = Thesis.objects.get(pk=work_id)
                self.assertEqual(work.status, "ready", work.error)
                self.assertContains(self.client.get(reverse("thesis", args=[work_id])), "antiplag.uz")
                response = self.client.get(reverse("download", args=[work_id]))
                data = BytesIO(b"".join(response.streaming_content))
                if kind == "presentation":
                    self.assertEqual(len(Presentation(data).slides), work.size + 2)
                else:
                    exported = Document(data)
                    self.assertEqual(exported.core_properties.title, work.topic)
                    if kind == "crossword":
                        self.assertTrue(exported.tables)
                        self.assertEqual(len(work.content["clues"]), work.size)
                        self.assertEqual(len({clue["direction"] for clue in work.content["clues"]}), 2)
                if kind in {"quiz", "crossword"}:
                    solution = self.client.get(reverse("download_answers", args=[work_id]))
                    self.assertIn("-answers.docx", solution["Content-Disposition"])
                    Document(BytesIO(b"".join(solution.streaming_content)))
        self.assertContains(self.client.get(reverse("new_kind", args=["thesis"])), tr("thesis_paused"))
        self.client.post(reverse("new_kind", args=["thesis"]), payload)
        self.assertFalse(Thesis.objects.filter(kind="thesis").exists())

    def test_old_ready_theses_are_still_downloadable(self):
        from .ai import demo_content
        user = self.signup()
        work = Thesis.objects.create(user=user, topic="Old project", language="en",
                                     layout={"name_uz": "A", "name_ru": "A", "name_en": "A", "color": "14213D", "accent": "B8935A",
                                             "cover": "rule", "font": "Calibri", "focus": ""}, status="ready")
        work.content = demo_content(work)
        work.save(update_fields=["content"])
        self.assertContains(self.client.get(reverse("thesis", args=[work.pk])), "Old project")
        doc = self.client.get(reverse("download", args=[work.pk]))
        self.assertEqual(Document(BytesIO(b"".join(doc.streaming_content))).core_properties.title, "Old project")

    def test_worker_uses_cited_source_text_for_all_types(self):
        user = self.signup()
        Plan.objects.filter(code="free").update(quota=8)
        source = {**DEMO_SOURCE, "excerpt": (
            "The water cycle describes how water moves between the atmosphere and the Earth's surface. "
            "Processes include rainfall, evaporation and accumulation in rivers and other bodies of water."
        )}
        paragraphs = {"paragraphs": [
            {"text": "Patterns of water movement help explain how liquids and gases circulate through natural systems "
                     "and why their distribution changes across different places.", "refs": [1]},
            {"text": "Examining changes between different stores connects local patterns with a larger system "
                     "and provides a way to organize the observations in this report.", "refs": [1]},
        ]}
        titles = {"titles": ["Stores of water", "Movement between stores", "Observing local patterns"]}
        tasks = {
            "report": [titles, *([paragraphs] * 5)],
            "independent": [titles, *([paragraphs] * 5)],
            "presentation": [{"slides": [{"title": f"Water cycle theme {index}", "bullets": [
                {"text": "Evaporation distributes moisture across the atmosphere.", "refs": [1]},
                {"text": "Rivers move water within drainage basins.", "refs": [1]},
            ]} for index in range(6)]}],
            "quiz": [{"questions": [{"question": f"Which of these describes water movement, example {index}?",
                                    "options": ["Evaporation", "Photosynthesis", "Fusion", "Gravity only"],
                                    "correct": 0, "explanation": "Water changes from liquid to a gas during evaporation.",
                                    "refs": [1]} for index in range(8)]}],
            "crossword": [{"entries": [{"answer": answer, "clue": clue, "refs": [1]}
                for answer, clue in DEMO_WORDS if len(answer) <= 12 and answer not in {"WATER", "RAIN"}][:12]}],
        }
        for kind, responses in tasks.items():
            with self.subTest(kind=kind):
                work = create_thesis(user, {"topic": "The water cycle", "brief": "", "language": "en",
                                          "kind": kind, "size": WORK_TYPES[kind]["sizes"][0]})
                with patch("provia.academic.lookup", return_value=[source]), patch(
                    "provia.ai.provider_text", side_effect=[json.dumps(item) for item in responses],
                ) as api:
                    self.assertTrue(process_one())
                    self.assertEqual(api.call_count, len(responses))
                work.refresh_from_db()
                self.assertEqual((work.status, work.stage), ("ready", 100), work.error)
                self.assertEqual(work.content["sources"], [{k: v for k, v in source.items() if k != "excerpt"}])

    def test_missing_sources_and_invalid_citations_fail_without_publication(self):
        user = self.signup()
        work = create_thesis(user, {"topic": "Water cycle", "language": "en", "kind": "presentation",
                                  "size": 6})
        with patch("provia.academic.lookup", return_value=[]), patch("provia.ai.provider_text") as api:
            self.assertTrue(process_one())
            api.assert_not_called()
        work.refresh_from_db()
        self.assertEqual(work.error, "source_error")
        self.assertContains(self.client.get(reverse("thesis", args=[work.pk])), tr("revise_sources"))
        self.assertRedirects(self.client.post(reverse("revise_sources", args=[work.pk]), {
            "search_terms": "watershed", "dois": "https://doi.org/10.1234/example",
        }), reverse("thesis", args=[work.pk]))
        work.refresh_from_db()
        self.assertEqual(work.layout["research"]["dois"], ["10.1234/example"])
        invalid = {"slides": [{"title": "Water circulation", "bullets": [
            {"text": "This item has an invalid source number.", "refs": [99]},
            {"text": "A separate and valid point on the slide.", "refs": [1]},
        ]}] * 6}
        with patch("provia.academic.lookup", return_value=[DEMO_SOURCE]), patch(
            "provia.ai.provider_text", return_value=json.dumps(invalid),
        ), patch("time.sleep"):
            self.assertTrue(process_one())
        work.refresh_from_db()
        self.assertEqual(work.error, "output_error")
        self.assertEqual(self.client.get(reverse("download", args=[work.pk])).status_code, 404)

    def test_provider_protocols(self):
        replies = [
            ("gemini", {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "{}"}]}}]}, ":generateContent"),
            ("openai", {"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]}, "/chat/completions"),
            ("anthropic", {"stop_reason": "end_turn", "content": [{"type": "text", "text": "{}"}]}, "/v1/messages"),
        ]
        for provider, reply, suffix in replies:
            with self.subTest(provider=provider), patch("provia.ai.request_json", return_value=reply) as request:
                self.assertEqual(provider_text(provider, "token", "model", "prompt"), "{}")
                self.assertTrue(request.call_args.args[0].endswith(suffix))

    def test_cancel_returns_quota_and_retry_requeues(self):
        user = self.signup()
        work = Thesis.objects.create(user=user, kind="report", topic="Topic", layout={}, language="en")
        before = allowance(user)[2]
        url = reverse("thesis_action", args=[work.pk])
        stranger = Client()
        stranger.force_login(User.objects.create_user("stranger"))
        self.assertEqual(stranger.post(url, {"action": "cancel"}).status_code, 404)
        self.assertRedirects(self.client.post(url, {"action": "cancel"}), reverse("thesis", args=[work.pk]))
        work.refresh_from_db()
        self.assertEqual(work.status, Thesis.State.CANCELLED)
        self.assertFalse(process_one())
        self.assertEqual(allowance(user)[2], before + 1)
        self.client.post(url, {"action": "retry"})
        work.refresh_from_db()
        self.assertEqual(work.status, Thesis.State.QUEUED)
        self.assertEqual(allowance(user)[2], before)

    def test_edit_updates_only_selected_block_and_rejects_stale_write(self):
        user = self.signup()
        work = Thesis.objects.create(
            user=user, kind="report", topic="Topic", layout={}, language="en", status="ready",
            content={"introduction": [{"text": "Opening", "refs": [1]}],
                     "sections": [{"title": "Original", "paragraphs": [{"text": "Body", "refs": [2]}]}],
                     "conclusion": [{"text": "Closing", "refs": [1]}]},
        )
        url = reverse("edit_project_block", args=[work.pk, 1])
        self.assertContains(self.client.get(url), "Original")
        payload = {"revision": work.changed.isoformat(), "title": "Updated", "entry_0": "Edited body"}
        self.assertRedirects(self.client.post(url, payload), reverse("thesis", args=[work.pk]))
        self.assertEqual(self.client.post(url, payload).status_code, 409)
        work.refresh_from_db()
        self.assertEqual(work.content["sections"], [{"title": "Updated", "paragraphs": [{"text": "Edited body", "refs": [2]}]}])
        self.assertEqual(work.content["introduction"][0]["text"], "Opening")
        earlier = work.versions.get()
        self.assertEqual(earlier.content["sections"][0]["title"], "Original")
        history = reverse("project_versions", args=[work.pk])
        stranger = Client()
        stranger.force_login(User.objects.create_user("history-stranger"))
        self.assertEqual(stranger.post(history, {"version": earlier.pk, "revision": work.changed.isoformat()}).status_code, 404)
        self.assertRedirects(self.client.post(history, {
            "version": earlier.pk, "revision": work.changed.isoformat(),
        }), reverse("thesis", args=[work.pk]))
        work.refresh_from_db()
        self.assertEqual(work.content, earlier.content)
        self.assertEqual(work.versions.first().content["sections"][0]["title"], "Updated")

    def test_quiz_practice_scores_server_side(self):
        user = self.signup()
        work = Thesis.objects.create(
            user=user, kind="quiz", topic="Quiz", layout={}, language="en", status="ready",
            content={"questions": [{"question": "Question", "options": ["Wrong", "Right"],
                                    "correct": 1, "explanation": "Proof"}]},
        )
        url = reverse("practice_quiz", args=[work.pk])
        self.assertNotContains(self.client.get(url), "Proof")
        self.assertContains(self.client.post(url, {"1": 1}), "1 / 1")
        self.assertContains(self.client.post(url, {"1": 0}), "0 / 1")
        self.assertNotContains(self.client.post(url, {"1": 8}), "Proof")

    def test_project_review_uses_only_owner_documents(self):
        user = self.signup()
        owner_work = Thesis.objects.create(
            user=user, kind="report", topic="Owner report", layout={}, language="en", status="ready",
            content={"introduction": [{"text": "Sample", "refs": [1]}, {"text": " sample ", "refs": [9]}],
                     "sources": [{"title": "Project reference", "origin": "Crossref"}]},
        )
        Thesis.objects.create(
            user=User.objects.create_user("other"), kind="report", topic="Private report",
            layout={}, language="en", status="ready", content=owner_work.content,
        )
        sources = self.client.get(reverse("workspace_sources"))
        self.assertContains(sources, "Project reference")
        self.assertNotContains(sources, "Private report")
        quality = self.client.get(reverse("workspace_quality"))
        self.assertNotContains(quality, "Private report")
        self.assertEqual(quality.context["reviews"][0][1], {
            "quality_repeated": 1, "quality_missing": 0, "quality_invalid": 1, "quality_unused": 0,
        })

    def test_legacy_diploma_worker_requires_explicit_feature_flag(self):
        user = self.signup()
        work = Thesis.objects.create(user=user, kind="thesis", topic="Legacy draft", language="en", layout={})
        self.assertFalse(process_one())
        with self.settings(LEGACY_DIPLOMA_WORKER_ENABLED=True), patch("provia.ai.generate", return_value={"legacy": True}):
            self.assertTrue(process_one())
        work.refresh_from_db()
        self.assertEqual(work.status, Thesis.State.READY)
        self.assertEqual(work.content, {"legacy": True})
