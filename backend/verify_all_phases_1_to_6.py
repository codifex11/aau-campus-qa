"""Comprehensive end-to-end verification suite covering Phases 1 through 6.

Tests database schema/indexes, auth/OTP/RBAC/tampered tokens, Q&A uploads/XSS/scoping,
voting/reputation (+200 cap & reversals)/verification/expiration, bilingual Amharic
search & similar-question latency, official notices/moderation/rollback/anti-abuse/
notifications/Telegram fallback, and cleans up all test records afterwards.
"""
import io
import os
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.db.models import Sum
from django.test.utils import setup_test_environment
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.auth import AUTH_COOKIE_NAME, issue_auth_token
from apps.accounts.models import (
    AccountStatus,
    AppUser,
    EmailOtp,
    OtpPurpose,
    UserPreference,
    UserRole,
)
from apps.community.models import ContentFlag, Notification, OfficialNotice, TelegramDelivery
from apps.community.services import attempt_telegram_delivery
from apps.core.models import AuditLog, Course, Department, Tag
from apps.qa.helpers import sanitize_markdown_text
from apps.qa.models import Answer, PostRevision, Question, QuestionFollow, QuestionTag
from apps.reputation.models import ReputationLog, Verification, Vote
from apps.search.normalizer import normalize_text

setup_test_environment()

PHASE_STATS: dict[str, list[int]] = {}
CURRENT_PHASE = "General"
FAILURES: list[str] = []


def phase(title: str):
    global CURRENT_PHASE
    CURRENT_PHASE = title
    PHASE_STATS.setdefault(title, [0, 0])
    print(f"\n==================== {title} ====================")


def check(name: str, condition: bool, detail: str = ""):
    stats = PHASE_STATS.setdefault(CURRENT_PHASE, [0, 0])
    if condition:
        stats[0] += 1
        print(f"  [PASS] {name}")
    else:
        stats[1] += 1
        FAILURES.append(f"{CURRENT_PHASE} :: {name} — {detail}")
        print(f"  [FAIL] {name} — {detail}")


def client_for(user: AppUser) -> APIClient:
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_auth_token(user)}")
    return c


def make_user(tag: str, prefix: str, role: str, dept: Department, aged_hours: int = 0) -> AppUser:
    u = AppUser.objects.create(
        email=f"{prefix}-{tag}@aau.edu.et",
        full_name=f"{prefix.upper()} {tag}",
        password_hash="argon2$dummy",
        role=role,
        account_status=AccountStatus.ACTIVE,
        year_level="3RD" if role == UserRole.STUDENT else None,
        is_email_verified=True,
        department=dept,
    )
    if aged_hours:
        new_ts = timezone.now() - timedelta(hours=aged_hours)
        AppUser.objects.filter(pk=u.pk).update(created_at=new_ts)
        u.refresh_from_db()
    return u


def main():
    tag = uuid.uuid4().hex[:8]
    created_users: list[AppUser] = []
    created_questions: list[int] = []
    created_notices: list[int] = []
    created_depts: list[int] = []
    saved_media_files: list[Path] = []
    anon_client = APIClient()

    try:
        # ------------------------------------------------------------------
        # PHASE 1: Foundation, Schema, Indexes, Extensions & Seed Data
        # ------------------------------------------------------------------
        phase("PHASE 1: Foundation, Schema & Seed Data")

        with connection.cursor() as cur:
            cur.execute("SELECT extname FROM pg_extension;")
            exts = {r[0] for r in cur.fetchall()}
            check("pgvector enabled", "vector" in exts, str(exts))
            check("pg_trgm enabled", "pg_trgm" in exts, str(exts))
            check("pgcrypto enabled", "pgcrypto" in exts, str(exts))

            from django.conf import settings as dj_settings
            check("Django TIME_ZONE is Africa/Addis_Ababa", dj_settings.TIME_ZONE == "Africa/Addis_Ababa", dj_settings.TIME_ZONE)

            cur.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';"
            )
            tables = {r[0] for r in cur.fetchall()}
            expected_tables = {
                "department", "course", "tag", "audit_log",
                "app_user", "email_otp", "user_preference",
                "question", "answer", "question_tag", "question_follow", "post_revision",
                "vote", "reputation_log", "verification",
                "official_notice", "content_flag", "notification", "telegram_delivery",
            }
            check("Core schema tables count >= 27", len(tables) >= 27, f"found {len(tables)}")
            missing = expected_tables - tables
            check("All Phase 1-6 domain tables exist", not missing, f"missing {missing}")

            cur.execute(
                "SELECT indexname FROM pg_indexes WHERE schemaname='public';"
            )
            indexes = {r[0] for r in cur.fetchall()}
            for idx in ("idx_question_embedding", "idx_question_fts", "idx_question_trgm", "idx_one_accepted_answer"):
                check(f"Index {idx} exists", idx in indexes, "missing")

        r = anon_client.get("/api/v1/health/")
        check("GET /api/v1/health/ returns 200 ok", r.status_code == 200 and r.data.get("status") == "ok", str(r.data))

        r = anon_client.get("/api/v1/departments/")
        check("GET /api/v1/departments/ contains IS", r.status_code == 200 and any(d["department_code"] == "IS" for d in r.data))
        dept_is = Department.objects.get(department_code="IS")

        # Content needs sign-in; only sign-up helpers and health stay public
        for path in ("/api/v1/questions/", "/api/v1/search/?q=registration", "/api/v1/search/similar/?title=registration",
                     "/api/v1/courses/", "/api/v1/tags/", "/api/v1/notices/", "/api/v1/experiences/",
                     "/api/v1/resources/", "/api/v1/forms/templates/", "/api/v1/deadlines/", "/api/v1/planner/"):
            code = anon_client.get(path).status_code
            check(f"Signed-out {path} denied ({code})", code in (401, 403))
        reader = client_for(make_user(tag, "reader", UserRole.STUDENT, dept_is))

        r = reader.get("/api/v1/courses/")
        check("GET /api/v1/courses/ >= 8 seeded", r.status_code == 200 and len(r.data) >= 8, f"got {len(r.data)}")
        course_is = Course.objects.filter(department=dept_is).first()

        r = reader.get("/api/v1/tags/")
        check("GET /api/v1/tags/ >= 10 seeded", r.status_code == 200 and len(r.data) >= 10, f"got {len(r.data)}")

        # Create a temporary second department to verify cross-department RBAC scoping
        dept_other = Department.objects.create(
            department_code=f"T{tag[:4].upper()}",
            department_name=f"Temp Test Dept {tag}",
        )
        created_depts.append(dept_other.department_id)

        # ------------------------------------------------------------------
        # PHASE 2: Accounts, OTP, RBAC, Auth & Preferences
        # ------------------------------------------------------------------
        phase("PHASE 2: Accounts, OTP, RBAC & Preferences")

        r = anon_client.post(
            "/api/v1/auth/register/",
            {"full_name": "Bad", "email": "not-aau@gmail.com", "password": "StrongPass1!", "role": "STUDENT", "department_id": dept_is.department_id, "year_level": "3RD"},
            format="json",
        )
        check("Reject non-@aau.edu.et email (400)", r.status_code == 400)

        r = anon_client.post(
            "/api/v1/auth/register/",
            {"full_name": "Weak", "email": f"wk-{tag}@aau.edu.et", "password": "123", "role": "STUDENT", "department_id": dept_is.department_id, "year_level": "3RD"},
            format="json",
        )
        check("Reject weak password (400)", r.status_code == 400)

        # Tampered bearer token rejected
        bad_c = APIClient()
        bad_c.credentials(HTTP_AUTHORIZATION="Bearer invalid.tampered.token")
        r = bad_c.get("/api/v1/auth/me/")
        check("Tampered Bearer token rejected (401/403)", r.status_code in (401, 403), f"got {r.status_code}")

        # Seeded admin login & cookie check
        r = anon_client.post(
            "/api/v1/auth/login/",
            {"email": "admin@aau.edu.et", "password": "AdminPass123"},
            format="json",
        )
        check("Seeded admin login returns 200", r.status_code == 200, f"got {r.status_code}")
        check("Login sets HttpOnly auth cookie", AUTH_COOKIE_NAME in r.cookies and bool(r.cookies[AUTH_COOKIE_NAME]["httponly"]))

        # Test users for Phases 2-6
        student_a = make_user(tag, "at-sa", UserRole.STUDENT, dept_is, aged_hours=72)
        student_b = make_user(tag, "at-sb", UserRole.STUDENT, dept_is, aged_hours=72)
        new_student = make_user(tag, "at-new", UserRole.STUDENT, dept_is, aged_hours=1)
        instructor_is = make_user(tag, "at-ins", UserRole.INSTRUCTOR, dept_is, aged_hours=72)
        dept_admin_other = make_user(tag, "at-da", UserRole.DEPT_ADMIN, dept_other, aged_hours=72)
        sys_admin = make_user(tag, "at-adm", UserRole.SYSTEM_ADMIN, dept_is, aged_hours=72)
        created_users.extend([student_a, student_b, new_student, instructor_is, dept_admin_other, sys_admin])

        # Register + verify OTP lockout (5 wrong attempts)
        reg_email = f"at-otp-{tag}@aau.edu.et"
        r = anon_client.post(
            "/api/v1/auth/register/",
            {
                "full_name": "OTP Test",
                "email": reg_email,
                "password": "StrongPass1!",
                "confirm_password": "StrongPass1!",
                "role": "STUDENT",
                "department_id": dept_is.department_id,
                "year_level": "2ND",
            },
            format="json",
        )
        check("Register OTP test student (201)", r.status_code == 201, f"got {r.status_code}: {r.data}")
        otp_user = AppUser.objects.get(email=reg_email)
        created_users.append(otp_user)
        check("Password hashed with Argon2", otp_user.password_hash.startswith("argon2$"), otp_user.password_hash[:15])

        for attempt in range(5):
            r = anon_client.post("/api/v1/auth/verify-otp/", {"email": reg_email, "otp_code": "000000"}, format="json")
        check("Wrong OTP rejected (400)", r.status_code == 400)
        otp_rec = EmailOtp.objects.filter(user=otp_user, purpose=OtpPurpose.REGISTRATION).order_by("-otp_id").first()
        check("OTP attempts counter reaches max (5)", otp_rec is not None and otp_rec.attempts >= 5, f"attempts={otp_rec.attempts if otp_rec else None}")

        # Preferences CRUD + Telegram link/unlink
        ca = client_for(student_a)
        cb = client_for(student_b)
        cnew = client_for(new_student)
        cins = client_for(instructor_is)
        cda_other = client_for(dept_admin_other)
        cadm = client_for(sys_admin)

        r = ca.patch(
            "/api/v1/auth/preferences/",
            {"preferred_language": "am", "alert_answer": True, "alert_accepted_verified": True, "alert_official_notice": True},
            format="json",
        )
        check("Preferences PATCH updates language & alerts", r.status_code == 200 and r.data.get("preferred_language") == "am", str(r.data))
        r = ca.post("/api/v1/auth/preferences/telegram/", {"telegram_chat_id": "99887766"}, format="json")
        check("Telegram link works", r.status_code == 200)
        r = ca.delete("/api/v1/auth/preferences/telegram/")
        check("Telegram unlink works", r.status_code == 200)

        # Re-link telegram for Phase 6 fallback test
        ca.post("/api/v1/auth/preferences/telegram/", {"telegram_chat_id": "11223344"}, format="json")
        UserPreference.objects.get_or_create(
            user=student_b,
            defaults={"alert_answer": True, "alert_accepted_verified": True, "alert_official_notice": True},
        )

        # ------------------------------------------------------------------
        # PHASE 3: Core Q&A Engine, Uploads, XSS Sanitization & Scoping
        # ------------------------------------------------------------------
        phase("PHASE 3: Core Q&A Engine & Security")

        # XSS sanitization unit check
        dirty = "<script>alert('xss')</script>Hello [link](javascript:alert(1)) <iframe src='evil'></iframe>"
        clean = sanitize_markdown_text(dirty)
        check("sanitize_markdown_text strips script/iframe/javascript:", "<script" not in clean.lower() and "iframe" not in clean.lower() and "javascript:" not in clean.lower(), clean)

        # Missing course + tag rejected
        r = ca.post(
            "/api/v1/questions/",
            {"title": f"Missing tags question {tag}", "body_markdown": "Body with no course or tag.", "department_id": dept_is.department_id},
            format="json",
        )
        check("Reject question missing both course and tag (400)", r.status_code == 400)

        # Spam check rejection (> 6 URLs)
        spam_body = " ".join([f"https://spam{i}.example.com" for i in range(8)])
        r = ca.post(
            "/api/v1/questions/",
            {"title": f"Spammy question test {tag}", "body_markdown": spam_body, "department_id": dept_is.department_id, "tags": ["registration"]},
            format="json",
        )
        check("Spam filter rejects excessive URLs (400)", r.status_code == 400)

        # Reject bad MIME type & oversized image
        bad_file = SimpleUploadedFile("bad.txt", b"not an image", content_type="text/plain")
        r = ca.post(
            "/api/v1/questions/",
            {"title": f"Bad file upload test {tag}", "body_markdown": "Should reject text file upload.", "department_id": dept_is.department_id, "tags": "registration", "attachment": bad_file},
            format="multipart",
        )
        check("Reject non-image attachment (400)", r.status_code == 400)

        big_png = SimpleUploadedFile("big.png", b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024 + 100), content_type="image/png")
        r = ca.post(
            "/api/v1/questions/",
            {"title": f"Oversized PNG upload test {tag}", "body_markdown": "Should reject >2MB image.", "department_id": dept_is.department_id, "tags": "registration", "attachment": big_png},
            format="multipart",
        )
        check("Reject >2MB image attachment (400)", r.status_code == 400)

        # Valid small 1x1 PNG upload + anonymous question
        valid_png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00"
            b"\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        good_png = SimpleUploadedFile("diagram.png", valid_png_bytes, content_type="image/png")
        r = ca.post(
            "/api/v1/questions/",
            {
                "title": f"How to complete course registration mezgeba {tag}?",
                "body_markdown": "Original registration question body with **markdown** and diagram.",
                "department_id": dept_is.department_id,
                "course_id": course_is.course_id if course_is else "",
                "tags": "registration,portal",
                "is_anonymous": "true",
                "attachment": good_png,
            },
            format="multipart",
        )
        check("Create anonymous question with valid PNG (201)", r.status_code == 201, f"got {r.status_code}: {r.data}")
        qid = r.data["question_id"]
        created_questions.append(qid)
        if r.data.get("attachment_url"):
            rel = r.data["attachment_url"].lstrip("/").replace("media/", "", 1)
            saved_path = Path("backend/media") / rel
            saved_media_files.append(saved_path)
            check("Uploaded PNG persisted on disk", saved_path.exists() or (Path("media") / rel).exists(), str(saved_path))

        # Anonymous masking vs moderator reveal
        r_pub = cb.get(f"/api/v1/questions/{qid}/")
        check("Anonymous author masked to peers", r_pub.data["author"]["is_anonymous_masked"] is True)
        r_mod = cadm.get(f"/api/v1/questions/{qid}/")
        check("Anonymous author revealed to SYSTEM_ADMIN", r_mod.data["author"].get("revealed_to_moderator") is True)

        # Cross-department DEPT_ADMIN cannot edit question in IS
        r = cda_other.patch(
            f"/api/v1/questions/{qid}/",
            {"title": r_pub.data["title"], "body_markdown": "Cross dept edit attempt.", "edit_summary": "Sneak"},
            format="json",
        )
        check("Cross-department DEPT_ADMIN edit blocked (403)", r.status_code == 403, f"got {r.status_code}")

        # Post answer + edit + post_revision
        r = cb.post(
            f"/api/v1/questions/{qid}/answers/",
            {"body_markdown": "Visit portal.aau.edu.et and confirm your registration courses.", "academic_year": "2026/2027", "semester": "I"},
            format="json",
        )
        check("Post answer (201)", r.status_code == 201, f"got {r.status_code}")
        aid = r.data["answer_id"]

        r = cb.patch(
            f"/api/v1/answers/{aid}/",
            {"body_markdown": "Visit portal.aau.edu.et, select add/drop, and confirm courses.", "edit_summary": "Clarified steps"},
            format="json",
        )
        check("Edit answer (200)", r.status_code == 200)
        check("Answer edit recorded in post_revision", PostRevision.objects.filter(answer_id=aid).count() == 1)

        # Follow toggle off & back on
        r = ca.post(f"/api/v1/questions/{qid}/follow/")
        check("Unfollow question works", r.status_code == 200 and r.data["is_following"] is False)
        r = ca.post(f"/api/v1/questions/{qid}/follow/")
        check("Re-follow question works", r.status_code == 200 and r.data["is_following"] is True)

        # ------------------------------------------------------------------
        # PHASE 4: Voting, Reputation (+200 cap, reversals) & Verification
        # ------------------------------------------------------------------
        phase("PHASE 4: Voting, Reputation & Verification")

        r = cb.post(f"/api/v1/answers/{aid}/vote/", {"vote_type": "UP"}, format="json")
        check("Self-vote rejected (400)", r.status_code == 400)

        r = cnew.post(f"/api/v1/answers/{aid}/vote/", {"vote_type": "UP"}, format="json")
        check("Under-48h vote recorded as is_counted=False", r.status_code == 200 and Vote.objects.get(user=new_student, answer_id=aid).is_counted is False)

        # Aged UP (+10), switch to DOWN (-12 net -> -2 total), toggle off (+2 -> 0 total)
        r = ca.post(f"/api/v1/answers/{aid}/vote/", {"vote_type": "UP"}, format="json")
        student_b.refresh_from_db()
        check("Aged UP vote adds +10 rep", r.status_code == 200 and student_b.reputation_points == 10, str(student_b.reputation_points))

        r = ca.post(f"/api/v1/answers/{aid}/vote/", {"vote_type": "DOWN"}, format="json")
        student_b.refresh_from_db()
        check("Switch UP->DOWN reverses +10 and applies -2 (total -2)", r.status_code == 200 and student_b.reputation_points == -2, str(student_b.reputation_points))

        r = ca.post(f"/api/v1/answers/{aid}/vote/", {"vote_type": "DOWN"}, format="json")
        student_b.refresh_from_db()
        check("Toggle off DOWN restores rep to 0", r.status_code == 200 and student_b.reputation_points == 0, str(student_b.reputation_points))

        # Re-cast UP for ranking/profile tests
        ca.post(f"/api/v1/answers/{aid}/vote/", {"vote_type": "UP"}, format="json")

        # Non-owner accept rejected, owner accept awards +15
        r = cb.post(f"/api/v1/answers/{aid}/accept/")
        check("Non-owner accept rejected (403)", r.status_code == 403)
        r = ca.post(f"/api/v1/answers/{aid}/accept/")
        student_b.refresh_from_db()
        check("Owner accept awards +15 rep (total 25)", r.status_code == 200 and student_b.reputation_points == 25, str(student_b.reputation_points))

        # Second answer to test single accepted answer invariant & swap
        r2 = cadm.post(
            f"/api/v1/questions/{qid}/answers/",
            {"body_markdown": "Alternative answer from admin for swap and ranking test."},
            format="json",
        )
        aid2 = r2.data["answer_id"]
        ca.post(f"/api/v1/answers/{aid2}/accept/")
        check("Only one accepted answer exists per question", Answer.objects.filter(question_id=qid, is_accepted=True).count() == 1)
        # Swap back to aid
        ca.post(f"/api/v1/answers/{aid}/accept/")

        # Daily +200 cap check with reversals
        from apps.reputation.services import award_reputation_capped, get_daily_positive_earned
        award_reputation_capped(user=student_b, points_change=190, reason="UPVOTE", answer=Answer.objects.get(pk=aid))
        earned_now = get_daily_positive_earned(student_b.user_id)
        check("Daily positive cap clamps at 200", earned_now == 200, f"earned_now={earned_now}")
        award_reputation_capped(user=student_b, points_change=-10, reason="VOTE_REVERSAL", answer=Answer.objects.get(pk=aid))
        check("Reversal restores net headroom below 200 (190)", get_daily_positive_earned(student_b.user_id) == 190, str(get_daily_positive_earned(student_b.user_id)))
        extra = award_reputation_capped(user=student_b, points_change=25, reason="UPVOTE", answer=Answer.objects.get(pk=aid))
        check("Subsequent +25 award clamped to remaining 10 headroom", extra == 10, f"extra={extra}")

        # Verification rules
        r = ca.post(f"/api/v1/answers/{aid}/verify/", {"status": "VERIFIED"}, format="json")
        check("Student verify blocked (403)", r.status_code == 403)

        r = cins.post(
            f"/api/v1/answers/{aid}/verify/",
            {"status": "VERIFIED", "review_due_date": (timezone.localdate() - timedelta(days=1)).isoformat()},
            format="json",
        )
        check("Past review_due_date rejected (400)", r.status_code == 400)

        r = cda_other.post(f"/api/v1/answers/{aid}/verify/", {"status": "VERIFIED"}, format="json")
        check("Cross-department verify blocked (403)", r.status_code == 403)

        r = cins.post(
            f"/api/v1/answers/{aid}/verify/",
            {"status": "VERIFIED", "review_due_date": (timezone.localdate() + timedelta(days=30)).isoformat(), "notes": "Checked OK"},
            format="json",
        )
        check("Instructor verifies answer (201)", r.status_code == 201)

        # Edit verified answer -> auto NEEDS_REVIEW
        cb.patch(
            f"/api/v1/answers/{aid}/",
            {"body_markdown": "Updated verified steps on portal.aau.edu.et.", "edit_summary": "Updated URL"},
            format="json",
        )
        latest_v = Verification.objects.filter(answer_id=aid).order_by("-verification_date").first()
        check("Editing verified answer auto-flags NEEDS_REVIEW", latest_v is not None and latest_v.status == "NEEDS_REVIEW")

        # Profile summary RPT-03
        r = cb.get("/api/v1/profile/summary/")
        check("GET /api/v1/profile/summary/ returns expected fields", r.status_code == 200 and r.data["daily_cap"] == 200 and r.data["earned_today"] == 200, str(r.data))

        # ------------------------------------------------------------------
        # PHASE 5: Bilingual Search & Semantic Duplicate Detection
        # ------------------------------------------------------------------
        phase("PHASE 5: Bilingual Search & Similar Questions")

        # Amharic homophone normalization
        check("Homophone normalization ሐ == ሀ", normalize_text("ሐሳብ") == normalize_text("ሀሳብ"))
        check("Homophone normalization ሠ == ሰ", normalize_text("ሠላም") == normalize_text("ሰላም"))
        check("Homophone normalization ዐ == አ", normalize_text("ዐዲስ") == normalize_text("አዲስ"))
        check("Homophone normalization ፀ == ጸ", normalize_text("ፀሐይ") == normalize_text("ጸሀይ"))
        norm_mez = normalize_text("mezgeba", expand_aliases=True)
        check("Latin-Amharic alias expands 'mezgeba' -> registration/ምዝገባ", "registration" in norm_mez or "ምዝገባ" in norm_mez, norm_mez)

        # Search endpoint with English, Latin-Amharic & filters
        r = reader.get(f"/api/v1/search/?q=registration&tag=registration&status=accepted")
        check("Bilingual search finds accepted registration question", r.status_code == 200 and any(x["question_id"] == qid for x in r.data["results"]), str(r.data))
        check("Search returns latency_ms and mode", "latency_ms" in r.data and r.data["mode"] in ("keyword_trigram", "hybrid_semantic"))

        r = reader.get("/api/v1/search/?q=ምዝገባ")
        check("Amharic query 'ምዝገባ' matches English/alias question", r.status_code == 200 and any(x["question_id"] == qid for x in r.data["results"]), f"norm={r.data.get('normalized_query')}, count={r.data.get('count')}")

        # Similar questions endpoint (top <= 3, fast)
        r = reader.get(f"/api/v1/search/similar/?title=course+registration+mezgeba+{tag}")
        check("Similar questions returns <=3 items", r.status_code == 200 and 1 <= len(r.data["results"]) <= 3, str(r.data))
        check("Similar questions latency < 250ms", r.data.get("latency_ms", 9999) < 250, f"latency={r.data.get('latency_ms')}ms")

        # Short query returns empty gracefully
        r = reader.get("/api/v1/search/similar/?title=hi")
        check("Short similar query returns empty list (mode=none)", r.status_code == 200 and r.data["results"] == [] and r.data["mode"] == "none")

        # Management command graceful execution (NFR-20)
        buf = io.StringIO()
        call_command("reindex_questions", stdout=buf)
        check("reindex_questions exits cleanly (NFR-20)", True)

        # ------------------------------------------------------------------
        # PHASE 6: Notices, Moderation, Rollback, Anti-Abuse & Notifications
        # ------------------------------------------------------------------
        phase("PHASE 6: Notices, Moderation & Notifications")

        future = (timezone.localdate() + timedelta(days=7)).isoformat()
        past = (timezone.localdate() - timedelta(days=2)).isoformat()

        r = cadm.post(
            "/api/v1/notices/",
            {"notice_type": "NOTICE", "title": f"Expired {tag}", "content": "Expired content test.", "scope_type": "DEPARTMENT", "department_id": dept_is.department_id, "expires_at": past},
            format="json",
        )
        check("Reject past expiry notice (400)", r.status_code == 400)

        r = cda_other.post(
            "/api/v1/notices/",
            {"notice_type": "NOTICE", "title": f"Cross dept {tag}", "content": "Should fail scoping.", "scope_type": "DEPARTMENT", "department_id": dept_is.department_id, "expires_at": future},
            format="json",
        )
        check("Cross-dept notice publish blocked (403)", r.status_code == 403)

        r = cins.post(
            "/api/v1/notices/",
            {
                "notice_type": "PROCEDURE_GUIDE",
                "title": f"Official Guide {tag}",
                "content": "Step by step official procedure.",
                "scope_type": "DEPARTMENT",
                "department_id": dept_is.department_id,
                "is_pinned": True,
                "send_telegram": True,
                "broadcast_notifications": True,
                "expires_at": future,
            },
            format="json",
        )
        check("Instructor publishes notice (201)", r.status_code == 201, str(r.data))
        nid = r.data["notice_id"]
        created_notices.append(nid)

        tg_d = TelegramDelivery.objects.filter(notification__user=student_a).order_by("-delivery_id").first()
        check("Telegram graceful fallback recorded (FAILED, attempts=1)", tg_d is not None and tg_d.status == "FAILED" and tg_d.attempts == 1)

        # Verify retry cap = 5
        if tg_d:
            tg_d.attempts = 5
            tg_d.save(update_fields=["attempts"])
            check("Telegram retry cap stops at 5 attempts", attempt_telegram_delivery(tg_d, "11223344", tg_d.notification) is False)

        # Expired notice hidden from public, visible to staff with include_expired=1
        exp_n = OfficialNotice.objects.create(
            notice_type="NOTICE", title=f"Old notice {tag}", content="Already expired.",
            scope_type="DEPARTMENT", department=dept_is, is_pinned=False, expires_at=timezone.localdate() - timedelta(days=5), created_by=sys_admin,
        )
        created_notices.append(exp_n.notice_id)
        check("Expired notice hidden from public", not any(x["notice_id"] == exp_n.notice_id for x in reader.get("/api/v1/notices/").data))
        check("Expired notice visible to staff with include_expired=1", any(x["notice_id"] == exp_n.notice_id for x in cadm.get("/api/v1/notices/?include_expired=1").data))

        # Notifications cross-user read isolation
        b_notif = Notification.objects.filter(user=student_b).first()
        check("Student B received Q&A notifications", b_notif is not None)
        if b_notif:
            r = ca.post(f"/api/v1/notifications/{b_notif.notification_id}/read/")
            check("User A cannot mark User B notification read (404)", r.status_code == 404)

        # Invalid flag payloads
        check("Flag with neither q nor a rejected (400)", cb.post("/api/v1/flags/", {"reason": "SPAM"}, format="json").status_code == 400)
        check("Flag with both q and a rejected (400)", cb.post("/api/v1/flags/", {"question_id": qid, "answer_id": aid, "reason": "SPAM"}, format="json").status_code == 400)
        check("Self-flag rejected (400)", ca.post("/api/v1/flags/", {"question_id": qid, "reason": "SPAM"}, format="json").status_code == 400)

        # Edit question so there is a revision, then flag & roll back
        ca.patch(
            f"/api/v1/questions/{qid}/",
            {"title": r_pub.data["title"], "body_markdown": "Corrupted text needing rollback.", "edit_summary": "Bad edit"},
            format="json",
        )
        r = cb.post("/api/v1/flags/", {"question_id": qid, "reason": "INACCURATE_PROCEDURE", "notes": "Roll back please"}, format="json")
        check("Create flag (201)", r.status_code == 201)
        fid = r.data["flag_id"]
        check("Duplicate pending flag rejected (409)", cb.post("/api/v1/flags/", {"question_id": qid, "reason": "SPAM"}, format="json").status_code == 409)
        check("Cross-dept DEPT_ADMIN review blocked (403)", cda_other.post(f"/api/v1/moderation/flags/{fid}/review/", {"status": "DISMISSED"}, format="json").status_code == 403)

        revs = list(PostRevision.objects.filter(question_id=qid).order_by("-created_at"))
        r = cadm.post(
            f"/api/v1/moderation/flags/{fid}/review/",
            {"status": "ROLLED_BACK", "revision_id": revs[0].revision_id, "resolution": "Rolled back"},
            format="json",
        )
        check("Rollback succeeds (200)", r.status_code == 200 and r.data["status"] == "ROLLED_BACK")
        check("Original question body restored", "Original registration question body" in Question.objects.get(pk=qid).body_markdown)

        # Re-flagging after resolution cleanly returns 409 (not 500 IntegrityError)
        check("Re-flagging same question after rollback returns 409 (no 500)", cb.post("/api/v1/flags/", {"question_id": qid, "reason": "SPAM"}, format="json").status_code == 409)

        # Resolve & hide removes question from public list/detail/search
        r_hide_flag = cins.post("/api/v1/flags/", {"question_id": qid, "reason": "SPAM"}, format="json")
        cadm.post(
            f"/api/v1/moderation/flags/{r_hide_flag.data['flag_id']}/review/",
            {"status": "RESOLVED", "hide_question": True},
            format="json",
        )
        check("Hidden question excluded from detail (404)", reader.get(f"/api/v1/questions/{qid}/").status_code == 404)
        check("Hidden question excluded from search", not any(x["question_id"] == qid for x in reader.get(f"/api/v1/search/?q={tag}").data["results"]))

        # CSV export
        r_csv = cadm.get("/api/v1/moderation/flags/export/")
        check("CSV export has UTF-8 BOM & attachment header", r_csv.status_code == 200 and "attachment" in r_csv.get("Content-Disposition", "") and r_csv.content.startswith(b"\xef\xbb\xbf"))

        # Anti-abuse summary
        r_aa = cadm.get("/api/v1/moderation/anti-abuse/")
        check("Anti-abuse lists uncounted 48h vote from new_student", r_aa.status_code == 200 and any(v["voter_id"] == new_student.user_id for v in r_aa.data["uncounted_48h_votes"]))

        # Reputation recalculation matches log sum
        student_b.reputation_points = -777
        student_b.save(update_fields=["reputation_points"])
        expected_sum = int(ReputationLog.objects.filter(user=student_b).aggregate(s=Sum("points_change"))["s"] or 0)
        r_rec = cadm.post(f"/api/v1/moderation/users/{student_b.user_id}/recalculate-reputation/")
        check("Reputation recalculation matches exact log sum", r_rec.status_code == 200 and r_rec.data["recalculated_reputation"] == expected_sum, f"got {r_rec.data}, expected {expected_sum}")

    finally:
        # Thorough cleanup of all test data
        if created_notices:
            OfficialNotice.objects.filter(notice_id__in=created_notices).delete()
        if created_questions:
            ContentFlag.objects.filter(question_id__in=created_questions).delete()
            ContentFlag.objects.filter(answer__question_id__in=created_questions).delete()
            Verification.objects.filter(answer__question_id__in=created_questions).delete()
            ReputationLog.objects.filter(answer__question_id__in=created_questions).delete()
            Vote.objects.filter(answer__question_id__in=created_questions).delete()
            PostRevision.objects.filter(question_id__in=created_questions).delete()
            PostRevision.objects.filter(answer__question_id__in=created_questions).delete()
            QuestionFollow.objects.filter(question_id__in=created_questions).delete()
            QuestionTag.objects.filter(question_id__in=created_questions).delete()
            Question.objects.filter(question_id__in=created_questions).delete()
        if created_users:
            uids = [u.user_id for u in created_users]
            ReputationLog.objects.filter(user_id__in=uids).delete()
            Notification.objects.filter(user_id__in=uids).delete()
            AuditLog.objects.filter(actor_id__in=uids).delete()
            EmailOtp.objects.filter(user_id__in=uids).delete()
            UserPreference.objects.filter(user_id__in=uids).delete()
            AppUser.objects.filter(user_id__in=uids).delete()
        if created_depts:
            Department.objects.filter(department_id__in=created_depts).delete()
        for p in saved_media_files:
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        cache.clear()

    # Post-cleanup DB integrity audit
    phase("POST-TEST DB INTEGRITY AUDIT")
    check("Zero leftover test users", AppUser.objects.filter(email__startswith="at-").count() == 0)
    mismatches = 0
    for u in AppUser.objects.all():
        log_sum = int(ReputationLog.objects.filter(user=u).aggregate(s=Sum("points_change"))["s"] or 0)
        if u.reputation_points != log_sum:
            mismatches += 1
    check("All user reputation_points match reputation_log sum", mismatches == 0, f"{mismatches} mismatches")

    total_pass = sum(v[0] for v in PHASE_STATS.values())
    total_fail = sum(v[1] for v in PHASE_STATS.values())
    print("\n================ SUMMARY BY PHASE ================")
    for k, (p, f) in PHASE_STATS.items():
        print(f"  {k}: {p} passed, {f} failed")
    print(f"==================================================")
    print(f"  TOTAL: {total_pass} passed, {total_fail} failed")
    if FAILURES:
        print("\nFailures:")
        for msg in FAILURES:
            print(f"  - {msg}")
    sys.exit(0 if total_fail == 0 else 1)


if __name__ == "__main__":
    main()
