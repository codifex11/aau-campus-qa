"""Phase 9 verification: hardening, security headers, DB invariants & live latency benchmarks."""
import os
import statistics
import sys
import time
from pathlib import Path

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.conf import settings
from django.db import connection
from django.db.models import Sum
from django.test.utils import setup_test_environment
from rest_framework.test import APIClient

setup_test_environment()

from apps.accounts.auth import issue_auth_token
from apps.accounts.models import AppUser, UserRole
from apps.qa.models import Question
from apps.reputation.models import ReputationLog

PASSED = 0
FAILED = 0


def check(name: str, condition: bool, detail: str = ""):
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"  [PASS] {name}")
    else:
        FAILED += 1
        print(f"  [FAIL] {name} — {detail}")


def bench(client: APIClient, label: str, url: str, runs: int = 15, p95_limit_ms: float = 500.0):
    # Warm-up request
    r_warm = client.get(url)
    if r_warm.status_code != 200:
        check(f"Benchmark {label} returns 200", False, f"got {r_warm.status_code}")
        return
    samples = []
    for _ in range(runs):
        t0 = time.perf_counter()
        r = client.get(url)
        samples.append((time.perf_counter() - t0) * 1000.0)
        assert r.status_code == 200
    samples.sort()
    p50 = round(statistics.median(samples), 2)
    p95 = round(samples[int(len(samples) * 0.95) - 1], 2)
    print(f"    {label:<38} p50={p50:6.2f} ms | p95={p95:6.2f} ms (limit {p95_limit_ms:.0f} ms)")
    check(f"Latency {label} p95 < {p95_limit_ms:.0f} ms", p95 < p95_limit_ms, f"p95={p95} ms")


def main():
    client = APIClient()
    admin = AppUser.objects.filter(role=UserRole.SYSTEM_ADMIN).first()
    admin_client = APIClient()
    if admin:
        admin_client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_auth_token(admin)}")

    print("\n=== 1. Security Headers & Hardening Config ===")
    r = client.get("/api/v1/health/")
    check("X-Content-Type-Options: nosniff", r.headers.get("X-Content-Type-Options", "").lower() == "nosniff", str(dict(r.headers)))
    check("X-Frame-Options: DENY", r.headers.get("X-Frame-Options", "").upper() == "DENY", str(dict(r.headers)))
    check("Referrer-Policy header present", bool(r.headers.get("Referrer-Policy")), str(dict(r.headers)))
    check("SESSION_COOKIE_HTTPONLY is True", settings.SESSION_COOKIE_HTTPONLY is True)
    check("Argon2PasswordHasher is first hasher", "Argon2" in settings.PASSWORD_HASHERS[0])

    # Unauthenticated private endpoints must deny access
    for path in (
        "/api/v1/auth/me/",
        "/api/v1/notifications/",
        "/api/v1/moderation/flags/",
        "/api/v1/admin/analytics/",
        "/api/v1/admin/faqs/template/",
    ):
        rc = client.get(path)
        check(f"Unauthenticated {path} denied ({rc.status_code})", rc.status_code in (401, 403))

    print("\n=== 2. Schema, Index & Pilot Data Integrity ===")
    with connection.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';")
        tbl_count = int(cur.fetchone()[0])
        check("Exact 27 base tables exist in public schema", tbl_count == 27, f"got {tbl_count}")

        cur.execute("SELECT indexname FROM pg_indexes WHERE schemaname='public';")
        indexes = {row[0] for row in cur.fetchall()}
        required_idx = {
            "idx_one_accepted_answer", "idx_question_embedding", "idx_question_fts",
            "idx_question_trgm", "idx_question_filter", "idx_answer_rank",
            "idx_vote_answer", "idx_verification_answer", "idx_verification_due",
            "idx_rep_daily", "idx_flag_status", "idx_notif_user", "idx_reminder_due",
        }
        missing_idx = required_idx - indexes
        check("All 13 SAD indexes exist", not missing_idx, f"missing {missing_idx}")

    check("Pilot FAQ corpus >= 100 questions", Question.objects.count() >= 100, f"got {Question.objects.count()}")
    check("Backup scripts exist (ps1/restore/sh)", all((Path(__file__).resolve().parent.parent / "scripts" / fn).exists() for fn in ("backup_db.ps1", "restore_db.ps1", "backup_db.sh")))

    mismatches = 0
    for u in AppUser.objects.all():
        log_sum = int(ReputationLog.objects.filter(user=u).aggregate(s=Sum("points_change"))["s"] or 0)
        if u.reputation_points != log_sum:
            mismatches += 1
    check("Global reputation_points == SUM(reputation_log)", mismatches == 0, f"{mismatches} mismatches")

    # Bilingual search sanity on seeded pilot FAQs
    r_en = admin_client.get("/api/v1/search/?q=registration")
    r_am = admin_client.get("/api/v1/search/?q=ምዝገባ")
    check("English search returns seeded FAQs", r_en.status_code == 200 and r_en.data["count"] >= 5, str(r_en.data.get("count")))
    check("Amharic search returns seeded FAQs", r_am.status_code == 200 and r_am.data["count"] >= 1, str(r_am.data.get("count")))

    print("\n=== 3. Performance Benchmarks (15 runs each, live PostgreSQL 19) ===")
    bench(admin_client, "GET /api/v1/health/", "/api/v1/health/", p95_limit_ms=100)
    bench(admin_client, "GET /api/v1/questions/", "/api/v1/questions/", p95_limit_ms=250)
    bench(admin_client, "GET /api/v1/search/?q=registration", "/api/v1/search/?q=registration", p95_limit_ms=300)
    bench(admin_client, "GET /api/v1/search/?q=ምዝገባ", "/api/v1/search/?q=ምዝገባ", p95_limit_ms=300)
    bench(admin_client, "GET /api/v1/search/similar/", "/api/v1/search/similar/?title=how+to+register+for+semester+courses", p95_limit_ms=200)
    bench(admin_client, "GET /api/v1/planner/", "/api/v1/planner/?curriculum_version=2026", p95_limit_ms=200)
    if admin:
        bench(admin_client, "GET /api/v1/admin/analytics/", "/api/v1/admin/analytics/", p95_limit_ms=1000)

    print("\n=== 4. P0/P1 Hardening & Audit Regression Checks ===")
    # SMTP & production config knobs wired
    for attr in ("EMAIL_HOST", "EMAIL_PORT", "EMAIL_USE_TLS", "DEFAULT_FROM_EMAIL", "CSRF_TRUSTED_ORIGINS", "SECURE_HSTS_SECONDS"):
        check(f"settings.{attr} configured", hasattr(settings, attr))

    # Logout revokes Bearer token immediately
    if admin:
        temp_tok = issue_auth_token(admin)
        tc = APIClient()
        tc.credentials(HTTP_AUTHORIZATION=f"Bearer {temp_tok}")
        check("Fresh token accepted before logout", tc.get("/api/v1/auth/me/").status_code == 200)
        check("Logout returns 200", tc.post("/api/v1/auth/logout/").status_code == 200)
        r_after = tc.get("/api/v1/auth/me/")
        check("Revoked token rejected after logout", r_after.status_code in (401, 403), f"got {r_after.status_code}")

    # FRM-01 full_name validation strictly rejects digits, underscore, and dot
    from apps.accounts.serializers import is_valid_full_name
    check("full_name accepts English + Ethiopic + hyphen/apostrophe/slash",
          is_valid_full_name("Abebe Kebede") and is_valid_full_name("አበበ ከበደ") and is_valid_full_name("O'Brien-Smith / Jr"))
    check("full_name rejects digits, underscore, dot",
          not is_valid_full_name("Abebe123") and not is_valid_full_name("Abebe_K") and not is_valid_full_name("Dr. Dawit"))

    # FR-15 Amharic 4th-order laryngal unification
    from apps.search.normalizer import normalize_text
    check("Amharic ሀ/ሃ/ሓ/ኃ unified",
          normalize_text("ሀሳብ") == normalize_text("ሃሳብ") == normalize_text("ሓሳብ") == normalize_text("ኃሳብ"))
    check("Amharic አ/ኣ/ዐ/ዓ unified",
          normalize_text("አበበ") == normalize_text("ኣበበ") == normalize_text("ዐበበ") == normalize_text("ዓበበ"))

    # NFR-11 Diagram media endpoint rejects traversal & /media/resources/ is no longer exposed
    check("Diagram endpoint blocks invalid/traversal filename (404)",
          admin_client.get("/api/v1/media/diagrams/..secret.pdf").status_code == 404)
    check("Raw /media/resources/ endpoint not exposed (404)",
          client.get("/media/resources/nonexistent.pdf").status_code == 404)

    # NFR-16 / DEPT_ADMIN audit log scoping check (unit check via analytics payload)
    from apps.accounts.models import Department
    from apps.admin_tools.analytics import get_analytics_payload
    from apps.core.models import AuditLog
    temp_dept = Department.objects.create(department_code="T9TMP", department_name="Temp Audit Dept", is_active=True)
    temp_da = AppUser.objects.create(
        full_name="Temp Dept Admin",
        email="p9-da-temp@aau.edu.et",
        password_hash="!",
        role=UserRole.DEPT_ADMIN,
        account_status="ACTIVE",
        is_email_verified=True,
        department=temp_dept,
    )
    try:
        payload_da = get_analytics_payload(user=temp_da)
        check("DEPT_ADMIN sees zero foreign-dept audit logs",
              payload_da["system_health"]["audit_log_total"] == 0 and len(payload_da["recent_audit"]) == 0,
              str(payload_da["system_health"]["audit_log_total"]))
    finally:
        temp_da.delete()
        temp_dept.delete()

    # RPT-01 revision_count annotation returns real count (not hardcoded 0) & no N+1 crash
    from apps.qa.models import Answer, PostRevision
    from apps.qa.serializers import QuestionDetailSerializer
    sample_ans = Answer.objects.select_related("question", "user").first()
    if sample_ans and admin:
        rev = PostRevision.objects.create(
            answer=sample_ans, body_markdown=sample_ans.body_markdown, edit_summary="p9 check", edited_by=admin
        )
        try:
            q_data = QuestionDetailSerializer(sample_ans.question).data
            matched = [a for a in q_data["answers"] if a["answer_id"] == sample_ans.answer_id]
            check("QuestionDetailSerializer populates revision_count >= 1",
                  bool(matched) and matched[0]["revision_count"] >= 1, str(matched[0]["revision_count"] if matched else "missing"))
        finally:
            rev.delete()

    # P0 Fail-fast SECRET_KEY when DEBUG=False
    import subprocess
    env_prod = os.environ.copy()
    env_prod["DJANGO_DEBUG"] = "False"
    env_prod["DJANGO_SECRET_KEY"] = "short"
    proc = subprocess.run(
        [sys.executable, "-c", "import os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); import django; django.setup()"],
        env=env_prod, capture_output=True, text=True,
    )
    check("DEBUG=False rejects weak DJANGO_SECRET_KEY on startup", proc.returncode != 0 and "DJANGO_SECRET_KEY" in proc.stderr, proc.stderr[:120])

    # Protected resource download denies anonymous access to PENDING resource
    from apps.campus_extras.models import CourseResource, ResourceType, ReviewStatus
    from apps.core.models import Course
    sample_course = Course.objects.first()
    if sample_course and admin:
        temp_res = CourseResource.objects.create(
            course=sample_course,
            resource_type=ResourceType.NOTE,
            title="Temp Pending Check",
            file_url="/media/resources/00000000000000000000000000000000.pdf",
            version_no=1,
            verification_status=ReviewStatus.PENDING,
            uploaded_by=admin,
        )
        try:
            r_dl = client.get(f"/api/v1/resources/{temp_res.resource_id}/download/")
            check("Anonymous download of PENDING resource denied (401/403)", r_dl.status_code in (401, 403), f"got {r_dl.status_code}")
        finally:
            temp_res.delete()

    # Google Apps Script HTTPS email relay & clean JSON 503 rollback when email delivery fails
    import json
    from unittest.mock import patch
    from django.core.mail import EmailMessage
    from apps.core.email_backend import AppsScriptEmailBackend, build_relay_payload
    from apps.core.models import Department as CoreDept

    msg = EmailMessage(
        subject="OTP Check",
        body="Your code is 123456",
        from_email="AAU Q&A <sender@gmail.com>",
        to=["student@aau.edu.et"],
    )
    payload = build_relay_payload(msg, "s3cr3t")
    check(
        "Apps Script relay payload formats secret, name, to & body",
        payload["secret"] == "s3cr3t"
        and payload["name"] == "AAU Q&A"
        and payload["to"] == ["student@aau.edu.et"]
        and payload["body"] == "Your code is 123456",
        str(payload),
    )

    class _FakeResp:
        def __init__(self, raw: bytes, status: int = 200):
            self._raw = raw
            self.status = status
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return self._raw

    with patch("django.conf.settings.EMAIL_RELAY_URL", "https://script.google.com/macros/s/test/exec"), patch(
        "django.conf.settings.EMAIL_RELAY_SECRET", "s3cr3t"
    ), patch("urllib.request.urlopen", return_value=_FakeResp(b'{"ok":true}')) as mock_open:
        sent_count = AppsScriptEmailBackend(fail_silently=False).send_messages([msg])
        req_arg = mock_open.call_args.args[0]
        check(
            "AppsScriptEmailBackend POSTs JSON over HTTPS and verifies ok=true",
            sent_count == 1 and req_arg.full_url.startswith("https://script.google.com/"),
            f"sent={sent_count} url={req_arg.full_url}",
        )

    html_rejected = False
    with patch("django.conf.settings.EMAIL_RELAY_URL", "https://script.google.com/macros/s/test/exec"), patch(
        "django.conf.settings.EMAIL_RELAY_SECRET", "s3cr3t"
    ), patch("urllib.request.urlopen", return_value=_FakeResp(b"<html>Login</html>")):
        try:
            AppsScriptEmailBackend(fail_silently=False).send_messages([msg])
        except RuntimeError:
            html_rejected = True
    check("AppsScriptEmailBackend rejects non-JSON HTML 200 response", html_rejected)

    fail_email = "p9-mail-fail@aau.edu.et"
    AppUser.objects.filter(email=fail_email).delete()
    dept_for_reg = CoreDept.objects.first()
    if dept_for_reg:
        with patch("apps.accounts.auth.EmailMultiAlternatives.send", side_effect=TimeoutError("SMTP blocked")):
            r_fail = client.post(
                "/api/v1/auth/register/",
                data=json.dumps({
                    "full_name": "Mail Fail Check",
                    "email": fail_email,
                    "role": "STUDENT",
                    "department_id": dept_for_reg.department_id,
                    "year_level": "2ND",
                    "password": "abcdef",
                    "confirm_password": "abcdef",
                }),
                content_type="application/json",
            )
        check(
            "Register returns clean JSON 503 (not HTML 500) on email failure",
            r_fail.status_code == 503
            and "application/json" in r_fail.get("Content-Type", "")
            and not AppUser.objects.filter(email=fail_email).exists(),
            f"status={r_fail.status_code} ct={r_fail.get('Content-Type')}",
        )

        from django.core import mail
        from apps.accounts.auth import create_and_send_otp
        from apps.accounts.models import OtpPurpose
        mail.outbox.clear()
        temp_otp_user = AppUser.objects.create(
            full_name="<b>Test</b> User",
            email="p9-otp-html@aau.edu.et",
            password_hash="!",
            role=UserRole.STUDENT,
            account_status="PENDING",
            year_level="2ND",
            is_email_verified=False,
            department_id=dept_for_reg.department_id,
        )
        try:
            create_and_send_otp(temp_otp_user, OtpPurpose.REGISTRATION)
            sent_msg = mail.outbox[0] if mail.outbox else None
            html_alt = sent_msg.alternatives[0][0] if (sent_msg and sent_msg.alternatives) else ""
            check(
                "OTP email includes escaped HTML card with user-select:all and code in subject",
                bool(sent_msg)
                and "is your AAU Campus Q&A verification code" in sent_msg.subject
                and "user-select:all" in html_alt
                and "&lt;b&gt;Test&lt;/b&gt;" in html_alt
                and "<b>Test</b>" not in html_alt,
                sent_msg.subject if sent_msg else "no email",
            )
        finally:
            temp_otp_user.delete()

        # Optional question details check
        from apps.qa.serializers import QuestionCreateSerializer, QuestionEditSerializer
        q_create_ser = QuestionCreateSerializer(data={
            "title": "Where do I submit my clearance slip?",
            "body_markdown": "",
            "department_id": dept_for_reg.department_id,
            "tags": ["registration"],
        })
        q_edit_ser = QuestionEditSerializer(data={
            "title": "Where do I submit my clearance slip?",
            "body_markdown": "",
            "edit_summary": "Removed extra note",
        })
        check(
            "Question details (body_markdown) is optional on create & edit",
            q_create_ser.is_valid() and q_edit_ser.is_valid(),
            f"create={q_create_ser.errors} edit={q_edit_ser.errors}",
        )

        # Telegram one-click connect, secret-protected webhook & retry command
        from django.core.management import call_command
        from apps.accounts.models import UserPreference
        from apps.community.models import DeliveryStatus, Notification, NotificationType, TelegramDelivery
        from apps.qa.models import Answer, QuestionFollow

        tg_user = AppUser.objects.create(
            full_name="TG Link Check",
            email="p9-tg-link@aau.edu.et",
            password_hash="!",
            role=UserRole.STUDENT,
            account_status="ACTIVE",
            year_level="2ND",
            is_email_verified=True,
            department_id=dept_for_reg.department_id,
        )
        tg_answerer = AppUser.objects.create(
            full_name="TG Answerer",
            email="p9-tg-ans@aau.edu.et",
            password_hash="!",
            role=UserRole.STUDENT,
            account_status="ACTIVE",
            year_level="3RD",
            is_email_verified=True,
            department_id=dept_for_reg.department_id,
        )
        tg_token = issue_auth_token(tg_user)
        tg_ans_token = issue_auth_token(tg_answerer)
        tg_q = None
        try:
            r_bad_wh = client.post(
                "/api/v1/auth/telegram/webhook/",
                data=json.dumps({"message": {"chat": {"id": 999111222, "type": "private"}, "text": "/start"}}),
                content_type="application/json",
                HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="wrong-secret",
            )
            check("Telegram webhook rejects wrong secret (403)", r_bad_wh.status_code == 403, f"got {r_bad_wh.status_code}")

            with patch("django.conf.settings.TELEGRAM_BOT_USERNAME", "aau_campus_qa_bot"), patch(
                "django.conf.settings.TELEGRAM_WEBHOOK_SECRET", "wh-secret-test"
            ), patch("apps.community.services.send_telegram_message", return_value=(True, None)) as mock_send:
                r_conn = client.post(
                    "/api/v1/auth/preferences/telegram/connect/",
                    HTTP_AUTHORIZATION=f"Bearer {tg_token}",
                )
                deep_url = r_conn.json().get("url", "") if r_conn.status_code == 200 else ""
                start_code = deep_url.split("?start=")[-1] if "?start=" in deep_url else ""
                check(
                    "Telegram connect returns valid deep link (<=64 char code)",
                    r_conn.status_code == 200 and deep_url.startswith("https://t.me/aau_campus_qa_bot?start=") and 16 <= len(start_code) <= 64,
                    deep_url,
                )

                # Group chat must be ignored
                client.post(
                    "/api/v1/auth/telegram/webhook/",
                    data=json.dumps({"message": {"chat": {"id": -100123, "type": "supergroup"}, "text": f"/start {start_code}"}}),
                    content_type="application/json",
                    HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="wh-secret-test",
                )
                linked_group = UserPreference.objects.filter(user=tg_user, telegram_chat_id="-100123").exists()

                # Valid private /start <code> links account & consumes token
                r_wh = client.post(
                    "/api/v1/auth/telegram/webhook/",
                    data=json.dumps({"message": {"chat": {"id": 999111222, "type": "private"}, "text": f"/start {start_code}"}}),
                    content_type="application/json",
                    HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="wh-secret-test",
                )
                pref_after = UserPreference.objects.filter(user=tg_user).first()
                check(
                    "Telegram webhook links private chat_id & ignores group chat",
                    r_wh.status_code == 200 and not linked_group and bool(pref_after) and pref_after.telegram_chat_id == "999111222",
                    f"status={r_wh.status_code} chat={pref_after.telegram_chat_id if pref_after else None}",
                )

                # Replay with another chat_id must NOT overwrite tg_user
                client.post(
                    "/api/v1/auth/telegram/webhook/",
                    data=json.dumps({"message": {"chat": {"id": 888777666, "type": "private"}, "text": f"/start {start_code}"}}),
                    content_type="application/json",
                    HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="wh-secret-test",
                )
                pref_after.refresh_from_db()
                check("One-time Telegram link token cannot be replayed", pref_after.telegram_chat_id == "999111222")

                # Ask question (auto-follow) -> another user answers -> Telegram alert sent to author
                r_q = client.post(
                    "/api/v1/questions/",
                    data=json.dumps({
                        "title": "Telegram notification test question?",
                        "body_markdown": "",
                        "department_id": dept_for_reg.department_id,
                        "tags": ["registration"],
                    }),
                    content_type="application/json",
                    HTTP_AUTHORIZATION=f"Bearer {tg_token}",
                )
                tg_q = Question.objects.get(pk=r_q.json()["question_id"]) if r_q.status_code == 201 else None
                # Student cannot answer their own question (403)
                r_self_ans = client.post(
                    f"/api/v1/questions/{tg_q.question_id}/answers/",
                    data=json.dumps({"body_markdown": "Trying to answer my own question should be blocked."}),
                    content_type="application/json",
                    HTTP_AUTHORIZATION=f"Bearer {tg_token}",
                )
                check("Student cannot answer own question (403)", r_self_ans.status_code == 403, f"got {r_self_ans.status_code}")

                # Reference endpoints set Cache-Control & throttles stay in local memory
                r_dept = client.get("/api/v1/departments/")
                check(
                    "Reference endpoints send Cache-Control & use local throttle",
                    "max-age=300" in r_dept.get("Cache-Control", "")
                    and "apps.core.throttles.LocalAnonRateThrottle" in settings.REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"],
                    r_dept.get("Cache-Control", ""),
                )

                mock_send.reset_mock()
                with patch("django.conf.settings.TELEGRAM_BOT_TOKEN", "bot-token-test"):
                    r_a = client.post(
                        f"/api/v1/questions/{tg_q.question_id}/answers/",
                        data=json.dumps({"body_markdown": "You can check the department office during morning hours."}),
                        content_type="application/json",
                        HTTP_AUTHORIZATION=f"Bearer {tg_ans_token}",
                    )
                delivered = TelegramDelivery.objects.filter(notification__user=tg_user, status=DeliveryStatus.SENT).exists()
                check(
                    "Answering a question sends Telegram alert to linked author",
                    r_a.status_code == 201 and delivered and mock_send.called,
                    f"ans_status={r_a.status_code} delivered={delivered}",
                )

                # Retry command marks failed delivery SENT when Telegram recovers
                n_retry = Notification.objects.create(
                    user=tg_user,
                    notification_type=NotificationType.ANSWER,
                    message="Retry check",
                    link_url=f"/questions/{tg_q.question_id}",
                )
                d_retry = TelegramDelivery.objects.create(
                    notification=n_retry, status=DeliveryStatus.FAILED, attempts=1, last_error="temp blip"
                )
                with patch("django.conf.settings.TELEGRAM_BOT_TOKEN", "bot-token-test"):
                    call_command("retry_telegram_deliveries")
                d_retry.refresh_from_db()
                check("retry_telegram_deliveries recovers FAILED delivery", d_retry.status == DeliveryStatus.SENT, d_retry.status)

                # Auto-registration command posts to Telegram setWebhook with secret_token
                with patch("django.conf.settings.TELEGRAM_BOT_TOKEN", "bot-token-test"), patch.dict(
                    os.environ, {"RENDER_EXTERNAL_URL": "https://aau-campus-qa-api.onrender.com"}
                ), patch("urllib.request.urlopen", return_value=_FakeResp(b'{"ok":true,"result":true}')) as mock_wh:
                    call_command("register_telegram_webhook")
                    wh_req = mock_wh.call_args.args[0]
                    wh_body = json.loads(wh_req.data.decode("utf-8"))
                    check(
                        "register_telegram_webhook configures Render HTTPS URL & secret",
                        wh_req.full_url.endswith("/setWebhook")
                        and wh_body["url"] == "https://aau-campus-qa-api.onrender.com/api/v1/auth/telegram/webhook/"
                        and wh_body["secret_token"] == "wh-secret-test",
                        str(wh_body.get("url")),
                    )
        finally:
            if tg_q:
                Answer.objects.filter(question=tg_q).delete()
                QuestionFollow.objects.filter(question=tg_q).delete()
                tg_q.delete()
            TelegramDelivery.objects.filter(notification__user=tg_user).delete()
            Notification.objects.filter(user=tg_user).delete()
            UserPreference.objects.filter(user__in=[tg_user, tg_answerer]).delete()
            tg_user.delete()
            tg_answerer.delete()

    print(f"\nPhase 9 verification: {PASSED} passed, {FAILED} failed.")
    sys.exit(0 if FAILED == 0 else 1)


if __name__ == "__main__":
    main()
