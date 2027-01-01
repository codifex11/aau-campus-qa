"""Comprehensive E2E verification for Phase 8 (all 5 additional campus modules)."""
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
from django.db import connection
from django.test.utils import setup_test_environment
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.auth import issue_auth_token
from apps.accounts.models import AccountStatus, AppUser, UserPreference, UserRole
from apps.campus_extras.models import (
    AcademicExperience,
    CourseResource,
    Deadline,
    FormSubmission,
    FormTemplate,
    Reminder,
    SemesterPlan,
)
from apps.community.models import Notification
from apps.core.models import AuditLog, Course, Department

setup_test_environment()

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


def client_for(user: AppUser) -> APIClient:
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_auth_token(user)}")
    return c


def main():
    tag = uuid.uuid4().hex[:8]
    dept_is = Department.objects.get(department_code="IS")
    c_1011 = Course.objects.get(course_code="INFS1011")
    c_2011 = Course.objects.get(course_code="INFS2011")
    c_2012 = Course.objects.get(course_code="INFS2012")
    c_4011 = Course.objects.get(course_code="INFS4011")
    c_3021 = Course.objects.get(course_code="INFS3021")

    created_users = []
    created_depts = []
    saved_files = []
    created_exp_ids = []
    created_res_ids = []
    created_sub_ids = []
    created_dl_ids = []
    anon = APIClient()

    try:
        dept_other = Department.objects.create(
            department_code=f"P8{tag[:4].upper()}",
            department_name=f"P8 Other Dept {tag}",
        )
        created_depts.append(dept_other.department_id)

        sa = AppUser.objects.create(
            email=f"p8a-{tag}@aau.edu.et", full_name=f"P8 Student A {tag}", password_hash="x",
            role=UserRole.STUDENT, account_status=AccountStatus.ACTIVE, year_level="3RD",
            is_email_verified=True, department=dept_is,
        )
        sb = AppUser.objects.create(
            email=f"p8b-{tag}@aau.edu.et", full_name=f"P8 Student B {tag}", password_hash="x",
            role=UserRole.STUDENT, account_status=AccountStatus.ACTIVE, year_level="3RD",
            is_email_verified=True, department=dept_is,
        )
        ins = AppUser.objects.create(
            email=f"p8i-{tag}@aau.edu.et", full_name=f"P8 Instructor {tag}", password_hash="x",
            role=UserRole.INSTRUCTOR, account_status=AccountStatus.ACTIVE,
            is_email_verified=True, department=dept_is,
        )
        da_other = AppUser.objects.create(
            email=f"p8d-{tag}@aau.edu.et", full_name=f"P8 DeptAdmin {tag}", password_hash="x",
            role=UserRole.DEPT_ADMIN, account_status=AccountStatus.ACTIVE,
            is_email_verified=True, department=dept_other,
        )
        adm = AppUser.objects.create(
            email=f"p8adm-{tag}@aau.edu.et", full_name=f"P8 SysAdmin {tag}", password_hash="x",
            role=UserRole.SYSTEM_ADMIN, account_status=AccountStatus.ACTIVE,
            is_email_verified=True, department=dept_is,
        )
        created_users = [sa, sb, ins, da_other, adm]
        UserPreference.objects.create(user=sa, telegram_chat_id="55443322")

        ca, cb, cins, cda, cadm = map(client_for, (sa, sb, ins, da_other, adm))

        print("\n=== 1. Experience Memory Bank (FR-25..26) ===")
        r = ca.post(
            "/api/v1/experiences/",
            {
                "course_id": c_2011.course_id,
                "category": "STUDY_TIP",
                "academic_year": "2026/2027",
                "semester": "I",
                "content": f"Practice pointers and recursion <script>bad()</script> carefully for test {tag}.",
            },
            format="json",
        )
        check("Create experience (201)", r.status_code == 201, str(r.data))
        exp_id = r.data["experience_id"]
        created_exp_ids.append(exp_id)
        check("Experience markdown sanitized", "<script" not in r.data["content"].lower())
        check("Self-upvote rejected (400)", ca.post(f"/api/v1/experiences/{exp_id}/upvote/").status_code == 400)
        r_up = cb.post(f"/api/v1/experiences/{exp_id}/upvote/")
        check("Peer upvote increments count (1)", r_up.status_code == 200 and r_up.data["upvote_count"] == 1)
        check("Duplicate upvote rejected (409)", cb.post(f"/api/v1/experiences/{exp_id}/upvote/").status_code == 409)
        check("Non-owner delete blocked (403)", cb.delete(f"/api/v1/experiences/{exp_id}/").status_code == 403)
        check("Filter by course returns entry", any(x["experience_id"] == exp_id for x in cb.get("/api/v1/experiences/?course=INFS2011").data))
        check("Owner delete succeeds (204)", ca.delete(f"/api/v1/experiences/{exp_id}/").status_code == 204)
        created_exp_ids.clear()

        print("\n=== 2. Course Resource Repository (FR-33..35) ===")
        bad_exe = SimpleUploadedFile("virus.exe", b"MZ", content_type="application/x-msdownload")
        check("Reject .exe upload (400)", ca.post("/api/v1/resources/", {"course_id": c_2011.course_id, "resource_type": "NOTE", "title": "Bad file", "file": bad_exe}, format="multipart").status_code == 400)

        pdf1 = SimpleUploadedFile("exam.pdf", b"%PDF-1.4\n%test exam\n", content_type="application/pdf")
        r1 = ca.post(
            "/api/v1/resources/",
            {"course_id": c_2011.course_id, "resource_type": "PAST_EXAM", "title": f"Midterm {tag}", "academic_year": "2025/2026", "semester": "I", "file": pdf1},
            format="multipart",
        )
        check("Student PDF upload starts PENDING v1 (201)", r1.status_code == 201 and r1.data["verification_status"] == "PENDING" and r1.data["version_no"] == 1, str(r1.data))
        rid1 = r1.data["resource_id"]
        created_res_ids.append(rid1)
        saved_files.append(Path("backend/media") / r1.data["file_url"].lstrip("/").replace("media/", "", 1))

        check("PENDING resource hidden from another student", not any(x["resource_id"] == rid1 for x in cb.get("/api/v1/resources/").data))
        check("PENDING resource visible to uploader", any(x["resource_id"] == rid1 for x in ca.get("/api/v1/resources/").data))

        pdf2 = SimpleUploadedFile("exam_v2.pdf", b"%PDF-1.4\n%test exam v2\n", content_type="application/pdf")
        r2 = ca.post(
            "/api/v1/resources/",
            {"course_id": c_2011.course_id, "resource_type": "PAST_EXAM", "title": f"Midterm {tag}", "file": pdf2},
            format="multipart",
        )
        check("Same title upload auto-increments to v2", r2.status_code == 201 and r2.data["version_no"] == 2)
        rid2 = r2.data["resource_id"]
        created_res_ids.append(rid2)
        saved_files.append(Path("backend/media") / r2.data["file_url"].lstrip("/").replace("media/", "", 1))

        check("Student cannot verify resource (403)", ca.post(f"/api/v1/resources/{rid1}/review/", {"status": "VERIFIED"}, format="json").status_code == 403)
        check("Cross-dept DEPT_ADMIN cannot verify resource (403)", cda.post(f"/api/v1/resources/{rid1}/review/", {"status": "VERIFIED"}, format="json").status_code == 403)
        r_ver = cins.post(f"/api/v1/resources/{rid1}/review/", {"status": "VERIFIED"}, format="json")
        check("Instructor verifies resource (200)", r_ver.status_code == 200 and r_ver.data["verification_status"] == "VERIFIED")
        check("VERIFIED resource now visible to other students", any(x["resource_id"] == rid1 for x in cb.get("/api/v1/resources/").data))
        r_wd = ca.post(f"/api/v1/resources/{rid2}/withdraw/")
        check("Uploader withdraws own resource", r_wd.status_code == 200 and r_wd.data["verification_status"] == "WITHDRAWN")

        print("\n=== 3. Guided Forms & UUID Verification (FR-30..32) ===")
        tpls = cb.get("/api/v1/forms/templates/").data
        check("Seeded form templates returned publicly (>=4)", len(tpls) >= 4, str(len(tpls)))
        tpl_id = tpls[0]["template_id"]
        r_sub = ca.post(
            "/api/v1/forms/submissions/",
            {"template_id": tpl_id, "form_data": {"student_id_number": "UGR/9999/16", "reason": "Add missing lab course"}},
            format="json",
        )
        check("Form submission issues reference UUID (201)", r_sub.status_code == 201 and len(r_sub.data["reference_id"]) == 36, str(r_sub.data))
        ref_uuid = r_sub.data["reference_id"]
        created_sub_ids.append(r_sub.data["submission_id"])

        # NFR-12: Knowing a reference UUID alone must NOT grant access!
        check("Anonymous UUID verify denied (401/403, NFR-12)", anon.get(f"/api/v1/forms/verify/{ref_uuid}/").status_code in (401, 403))
        check("Unrelated student UUID verify denied (403, NFR-12)", cb.get(f"/api/v1/forms/verify/{ref_uuid}/").status_code == 403)
        check("Owner can view own form verification", ca.get(f"/api/v1/forms/verify/{ref_uuid}/").status_code == 200)
        r_qr = ca.get(f"/api/v1/forms/verify/{ref_uuid}/qr/")
        check("QR endpoint returns valid SVG with zero PII", r_qr.status_code == 200 and "image/svg+xml" in r_qr["Content-Type"] and sa.email.encode() not in r_qr.content and sa.full_name.encode() not in r_qr.content)
        check("Anonymous QR denied (401/403, NFR-12)", anon.get(f"/api/v1/forms/verify/{ref_uuid}/qr/").status_code in (401, 403))
        check("Student cannot check/verify form (403)", ca.post(f"/api/v1/forms/submissions/{ref_uuid}/check/", {"status": "VERIFIED"}, format="json").status_code == 403)
        r_chk = cins.post(f"/api/v1/forms/submissions/{ref_uuid}/check/", {"status": "VERIFIED"}, format="json")
        check("Instructor verifies form submission", r_chk.status_code == 200 and r_chk.data["status"] == "VERIFIED")
        check("Audit log records FORM_CHECK", AuditLog.objects.filter(action="FORM_CHECK", actor_id=ins.user_id).exists())

        print("\n=== 4. Academic Deadlines & Reminders (FR-36..37) ===")
        due_soon = (timezone.now() + timedelta(hours=2)).isoformat()
        check("Student cannot create deadline (403)", ca.post("/api/v1/deadlines/", {"title": "Nope", "deadline_type": "EXAM", "due_at": due_soon, "department_id": dept_is.department_id}, format="json").status_code == 403)
        check("Cross-dept create deadline blocked (403)", cda.post("/api/v1/deadlines/", {"title": f"Cross {tag}", "deadline_type": "EXAM", "due_at": due_soon, "department_id": dept_is.department_id}, format="json").status_code == 403)
        r_dl = cins.post(
            "/api/v1/deadlines/",
            {"title": f"Quiz Deadline {tag}", "deadline_type": "EXAM", "due_at": due_soon, "department_id": dept_is.department_id, "course_id": c_2011.course_id},
            format="json",
        )
        check("Instructor creates deadline (201)", r_dl.status_code == 201, str(r_dl.data))
        dl_id = r_dl.data["deadline_id"]
        created_dl_ids.append(dl_id)

        r_rem1 = ca.post(f"/api/v1/deadlines/{dl_id}/remind/", {"channel": "IN_APP", "lead_hours": 24}, format="json")
        check("Subscribe IN_APP reminder (201)", r_rem1.status_code == 201 and r_rem1.data["status"] == "PENDING")
        r_rem2 = ca.post(f"/api/v1/deadlines/{dl_id}/remind/", {"channel": "IN_APP", "lead_hours": 12}, format="json")
        check("Re-subscribing updates idempotently (200)", r_rem2.status_code == 200)

        # FR-37: Changing deadline due_at must reschedule PENDING reminders automatically
        shifted_due = (timezone.now() + timedelta(hours=72)).isoformat()
        r_shift = cins.patch(f"/api/v1/deadlines/{dl_id}/", {"due_at": shifted_due}, format="json")
        check("Deadline shift reschedules pending reminders (FR-37)", r_shift.status_code == 200 and r_shift.data.get("rescheduled_reminders", 0) >= 1, str(r_shift.data))
        # Shift back to due soon so dispatch test runs
        cins.patch(f"/api/v1/deadlines/{dl_id}/", {"due_at": due_soon}, format="json")
        ca.post(f"/api/v1/deadlines/{dl_id}/remind/", {"channel": "TELEGRAM", "lead_hours": 24}, format="json")

        r_disp = cadm.post("/api/v1/admin/reminders/dispatch/")
        check("Dispatch due reminders processes >= 2", r_disp.status_code == 200 and r_disp.data["processed"] >= 2, str(r_disp.data))
        check("IN_APP reminder created Notification(REMINDER)", Notification.objects.filter(user=sa, notification_type="REMINDER").exists())
        tg_rem = Reminder.objects.filter(user=sa, deadline_id=dl_id, channel="TELEGRAM").first()
        check("Telegram reminder gracefully marked FAILED when token unset", tg_rem is not None and tg_rem.status == "FAILED")

        print("\n=== 5. Prerequisite Visualizer & Semester Planner (FR-38) ===")
        r_pl = ca.get("/api/v1/planner/?curriculum_version=2026")
        check("Planner returns courses & seeded edges", r_pl.status_code == 200 and len(r_pl.data["edges"]) >= 6, str(r_pl.data.get("summary")))

        # Self loop & transitive cycle checks
        check("Self-prerequisite rejected (400)", cadm.post("/api/v1/planner/prerequisites/", {"course_id": c_1011.course_id, "prerequisite_id": c_1011.course_id, "curriculum_version": "2026"}, format="json").status_code == 400)
        check("Circular cycle INFS1011 -> INFS4011 rejected (400)", cadm.post("/api/v1/planner/prerequisites/", {"course_id": c_1011.course_id, "prerequisite_id": c_4011.course_id, "curriculum_version": "2026"}, format="json").status_code == 400)

        # Valid edge add + delete
        r_edge = cadm.post("/api/v1/planner/prerequisites/", {"course_id": c_3021.course_id, "prerequisite_id": c_1011.course_id, "curriculum_version": "2026"}, format="json")
        check("Add valid non-cyclic prerequisite edge (201)", r_edge.status_code == 201)
        r_del_edge = cadm.delete("/api/v1/planner/prerequisites/", {"course_id": c_3021.course_id, "prerequisite_id": c_1011.course_id, "curriculum_version": "2026"}, format="json")
        check("Delete prerequisite edge (204)", r_del_edge.status_code == 204)

        # Student planning eligibility transitions
        r_warn = ca.post(f"/api/v1/planner/courses/{c_2012.course_id}/", {"plan_status": "PLANNED"}, format="json")
        check("Planning INFS2012 without INFS2011 warns missing prereq", r_warn.status_code == 200 and r_warn.data["warning"] and "INFS2011" in r_warn.data["warning"], str(r_warn.data))
        ca.post(f"/api/v1/planner/courses/{c_1011.course_id}/", {"plan_status": "COMPLETED"}, format="json")
        ca.post(f"/api/v1/planner/courses/{c_2011.course_id}/", {"plan_status": "COMPLETED"}, format="json")
        nodes = {n["course_code"]: n for n in ca.get("/api/v1/planner/?curriculum_version=2026").data["courses"]}
        check("Completing INFS2011 makes INFS2012 ELIGIBLE", nodes["INFS2012"]["eligibility"] == "ELIGIBLE", str(nodes["INFS2012"]))
        check("Dropping INFS2011 flags affected_if_dropped INFS2012 (FR-38)", "INFS2012" in nodes["INFS2011"].get("affected_if_dropped", []), str(nodes["INFS2011"]))

    finally:
        if created_exp_ids:
            AcademicExperience.objects.filter(experience_id__in=created_exp_ids).delete()
        if created_res_ids:
            CourseResource.objects.filter(resource_id__in=created_res_ids).delete()
        if created_sub_ids:
            FormSubmission.objects.filter(submission_id__in=created_sub_ids).delete()
        if created_dl_ids:
            Deadline.objects.filter(deadline_id__in=created_dl_ids).delete()
        if created_users:
            uids = [u.user_id for u in created_users]
            SemesterPlan.objects.filter(user_id__in=uids).delete()
            Reminder.objects.filter(user_id__in=uids).delete()
            Notification.objects.filter(user_id__in=uids).delete()
            AuditLog.objects.filter(actor_id__in=uids).delete()
            UserPreference.objects.filter(user_id__in=uids).delete()
            AppUser.objects.filter(user_id__in=uids).delete()
        if created_depts:
            Department.objects.filter(department_id__in=created_depts).delete()
        for p in saved_files:
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        cache.clear()

    print(f"\nPhase 8 verification: {PASSED} passed, {FAILED} failed.")
    sys.exit(0 if FAILED == 0 else 1)


if __name__ == "__main__":
    main()
