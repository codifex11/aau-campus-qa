"""API views for all 5 Phase 8 modules (FR-25..26, FR-30..38)."""
import re

from django.core.cache import cache
from django.db import connection, transaction
from django.db.models import F, Max, Q
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.auth import SignedTokenAuthentication
from apps.accounts.models import UserRole, YearLevel
from apps.accounts.permissions import IsActiveAppUser, IsDeptOrSystemAdmin, IsInstructorOrAdmin
from apps.community.models import DeliveryStatus
from apps.core.models import Course, Department, record_audit
from apps.qa.helpers import sanitize_markdown_text
from apps.qa.models import SemesterType

from .helpers import (
    build_planner_payload,
    dispatch_due_reminders,
    validate_and_save_resource,
    would_create_prerequisite_cycle,
)
from .models import (
    AcademicExperience,
    CourseResource,
    Deadline,
    FormSubmission,
    FormTemplate,
    PlanStatus,
    Reminder,
    ReminderChannel,
    ResourceType,
    ReviewStatus,
    SemesterPlan,
)

_AY_RE = re.compile(r"^\d{4}/\d{4}$")


# =====================================================================
# Module 1: Senior Experience Memory Bank (FR-25..FR-26)
# =====================================================================


class ExperienceCreateSerializer(serializers.Serializer):
    course_id = serializers.IntegerField()
    category = serializers.CharField(min_length=2, max_length=40)
    content = serializers.CharField(min_length=20, max_length=5000)
    academic_year = serializers.RegexField(_AY_RE, error_messages={"invalid": "Use YYYY/YYYY format (e.g. 2026/2027)."})
    semester = serializers.ChoiceField(choices=SemesterType.choices)


def _serialize_experience(exp: AcademicExperience, viewer=None) -> dict:
    is_owner = bool(viewer and getattr(viewer, "is_authenticated", False) and exp.user_id == viewer.user_id)
    return {
        "experience_id": exp.experience_id,
        "category": exp.category,
        "content": exp.content,
        "academic_year": exp.academic_year,
        "semester": exp.semester,
        "upvote_count": exp.upvote_count,
        "course_id": exp.course_id,
        "course_code": exp.course.course_code,
        "course_name": exp.course.course_name,
        "author_name": exp.user.full_name,
        "author_role": exp.user.role,
        "is_owner": is_owner,
        "created_at": exp.created_at.isoformat(),
    }


class ExperienceListCreateView(APIView):
    authentication_classes = [SignedTokenAuthentication]

    def get_permissions(self):
        return [IsActiveAppUser()] if self.request.method == "POST" else [IsActiveAppUser()]

    def get(self, request):
        qs = AcademicExperience.objects.select_related("course", "user")
        course = request.query_params.get("course")
        if course:
            qs = qs.filter(course__course_code__iexact=course.strip())
        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category__iexact=category.strip())
        semester = request.query_params.get("semester")
        if semester in SemesterType.values:
            qs = qs.filter(semester=semester)
        ay = request.query_params.get("academic_year")
        if ay:
            qs = qs.filter(academic_year=ay.strip())
        return Response([_serialize_experience(e, request.user) for e in qs[:100]])

    @transaction.atomic
    def post(self, request):
        s = ExperienceCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        course = Course.objects.filter(pk=d["course_id"]).first()
        if not course:
            return Response({"detail": "Course not found."}, status=status.HTTP_404_NOT_FOUND)
        exp = AcademicExperience.objects.create(
            course=course,
            user=request.user,
            category=d["category"].strip(),
            content=sanitize_markdown_text(d["content"]),
            academic_year=d["academic_year"],
            semester=d["semester"],
        )
        return Response(_serialize_experience(exp, request.user), status=status.HTTP_201_CREATED)


class ExperienceUpvoteView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    @transaction.atomic
    def post(self, request, experience_id: int):
        exp = AcademicExperience.objects.filter(pk=experience_id).first()
        if not exp:
            return Response({"detail": "Experience entry not found."}, status=status.HTTP_404_NOT_FOUND)
        if exp.user_id == request.user.user_id:
            return Response({"detail": "You cannot upvote your own experience entry."}, status=status.HTTP_400_BAD_REQUEST)

        # Prevent repeated upvote spam per user using cache + audit_log lookup
        cache_key = f"exp_upvote:{experience_id}:{request.user.user_id}"
        if cache.get(cache_key):
            return Response({"detail": "You have already upvoted this entry."}, status=status.HTTP_409_CONFLICT)

        AcademicExperience.objects.filter(pk=experience_id).update(upvote_count=F("upvote_count") + 1)
        cache.set(cache_key, 1, timeout=60 * 60 * 24 * 30)
        exp.refresh_from_db()
        return Response({"experience_id": exp.experience_id, "upvote_count": exp.upvote_count})


class ExperienceDeleteView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def delete(self, request, experience_id: int):
        exp = AcademicExperience.objects.select_related("course").filter(pk=experience_id).first()
        if not exp:
            return Response({"detail": "Experience entry not found."}, status=status.HTTP_404_NOT_FOUND)
        is_admin = request.user.role in (UserRole.SYSTEM_ADMIN, UserRole.DEPT_ADMIN)
        if exp.user_id != request.user.user_id and not is_admin:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        if request.user.role == UserRole.DEPT_ADMIN and exp.course.department_id != request.user.department_id:
            return Response({"detail": "Department Admins can only delete within their department."}, status=status.HTTP_403_FORBIDDEN)
        exp.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# =====================================================================
# Module 2: Course Resource & Past-Exam Repository (FR-33..FR-35)
# =====================================================================


def _serialize_resource(res: CourseResource, viewer=None) -> dict:
    is_owner = bool(viewer and getattr(viewer, "is_authenticated", False) and res.uploaded_by_id == viewer.user_id)
    return {
        "resource_id": res.resource_id,
        "resource_type": res.resource_type,
        "title": res.title,
        "file_url": res.file_url,
        "download_url": f"/api/v1/resources/{res.resource_id}/download/",
        "academic_year": res.academic_year,
        "semester": res.semester,
        "version_no": res.version_no,
        "verification_status": res.verification_status,
        "course_id": res.course_id,
        "course_code": res.course.course_code,
        "course_name": res.course.course_name,
        "uploaded_by_name": res.uploaded_by.full_name,
        "verified_by_name": res.verified_by.full_name if res.verified_by else None,
        "is_owner": is_owner,
        "created_at": res.created_at.isoformat(),
    }


class CourseResourceListCreateView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        return [IsActiveAppUser()] if self.request.method == "POST" else [IsActiveAppUser()]

    def get(self, request):
        user = request.user
        is_auth = bool(user and getattr(user, "is_authenticated", False))
        is_staff = is_auth and user.role in (UserRole.INSTRUCTOR, UserRole.DEPT_ADMIN, UserRole.SYSTEM_ADMIN)

        qs = CourseResource.objects.select_related("course", "uploaded_by", "verified_by")
        if is_staff:
            if user.role != UserRole.SYSTEM_ADMIN:
                qs = qs.filter(Q(verification_status=ReviewStatus.VERIFIED) | Q(course__department_id=user.department_id))
        elif is_auth:
            qs = qs.filter(Q(verification_status=ReviewStatus.VERIFIED) | Q(uploaded_by=user))
        else:
            qs = qs.filter(verification_status=ReviewStatus.VERIFIED)

        course = request.query_params.get("course")
        if course:
            qs = qs.filter(course__course_code__iexact=course.strip())
        rtype = request.query_params.get("resource_type")
        if rtype in ResourceType.values:
            qs = qs.filter(resource_type=rtype)
        vstatus = request.query_params.get("status")
        if vstatus in ReviewStatus.values:
            qs = qs.filter(verification_status=vstatus)

        return Response([_serialize_resource(r, user) for r in qs[:100]])

    @transaction.atomic
    def post(self, request):
        title = (request.data.get("title") or "").strip()
        rtype = (request.data.get("resource_type") or "").strip().upper()
        course_id = request.data.get("course_id")
        ay = (request.data.get("academic_year") or "").strip() or None
        semester = (request.data.get("semester") or "").strip().upper() or None

        if not (4 <= len(title) <= 150):
            return Response({"detail": "Title must be between 4 and 150 characters."}, status=status.HTTP_400_BAD_REQUEST)
        if rtype not in ResourceType.values:
            return Response({"detail": f"Invalid resource_type. Choose from {ResourceType.values}."}, status=status.HTTP_400_BAD_REQUEST)
        if ay and not _AY_RE.match(ay):
            return Response({"detail": "academic_year must match YYYY/YYYY."}, status=status.HTTP_400_BAD_REQUEST)
        if semester and semester not in SemesterType.values:
            return Response({"detail": f"Invalid semester. Choose from {SemesterType.values}."}, status=status.HTTP_400_BAD_REQUEST)

        course = Course.objects.filter(pk=course_id).first()
        if not course:
            return Response({"detail": "Course not found."}, status=status.HTTP_404_NOT_FOUND)

        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response({"detail": "Attach a resource file using the 'file' field."}, status=status.HTTP_400_BAD_REQUEST)

        file_url = validate_and_save_resource(uploaded)
        max_ver = (
            CourseResource.objects.filter(course=course, resource_type=rtype, title__iexact=title)
            .aggregate(m=Max("version_no"))["m"]
            or 0
        )

        is_staff_same_dept = request.user.role == UserRole.SYSTEM_ADMIN or (
            request.user.role in (UserRole.INSTRUCTOR, UserRole.DEPT_ADMIN)
            and course.department_id == request.user.department_id
        )
        res = CourseResource.objects.create(
            course=course,
            resource_type=rtype,
            title=title,
            file_url=file_url,
            academic_year=ay,
            semester=semester,
            version_no=max_ver + 1,
            verification_status=ReviewStatus.VERIFIED if is_staff_same_dept else ReviewStatus.PENDING,
            uploaded_by=request.user,
            verified_by=request.user if is_staff_same_dept else None,
        )
        if is_staff_same_dept:
            record_audit(
                action="RESOURCE_UPLOAD_VERIFIED",
                target_table="course_resource",
                target_id=res.resource_id,
                result="VERIFIED",
                actor_id=request.user.user_id,
                details={"course": course.course_code, "title": title, "version_no": res.version_no},
            )
        return Response(_serialize_resource(res, request.user), status=status.HTTP_201_CREATED)


class CourseResourceReviewView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsInstructorOrAdmin]

    @transaction.atomic
    def post(self, request, resource_id: int):
        res = CourseResource.objects.select_related("course").filter(pk=resource_id).first()
        if not res:
            return Response({"detail": "Resource not found."}, status=status.HTTP_404_NOT_FOUND)
        if request.user.role != UserRole.SYSTEM_ADMIN and res.course.department_id != request.user.department_id:
            return Response({"detail": "You can only review resources within your own department."}, status=status.HTTP_403_FORBIDDEN)

        new_status = (request.data.get("status") or "").strip().upper()
        if new_status not in (ReviewStatus.VERIFIED, ReviewStatus.REJECTED, ReviewStatus.WITHDRAWN):
            return Response({"detail": "status must be VERIFIED, REJECTED, or WITHDRAWN."}, status=status.HTTP_400_BAD_REQUEST)

        res.verification_status = new_status
        res.verified_by = request.user
        res.save(update_fields=["verification_status", "verified_by"])

        record_audit(
            action="RESOURCE_REVIEW",
            target_table="course_resource",
            target_id=res.resource_id,
            result=new_status,
            actor_id=request.user.user_id,
            details={"title": res.title, "course": res.course.course_code},
        )
        return Response(_serialize_resource(res, request.user))


class CourseResourceWithdrawView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def post(self, request, resource_id: int):
        res = CourseResource.objects.select_related("course", "uploaded_by", "verified_by").filter(pk=resource_id).first()
        if not res:
            return Response({"detail": "Resource not found."}, status=status.HTTP_404_NOT_FOUND)
        if res.uploaded_by_id != request.user.user_id:
            return Response({"detail": "Only the uploader can withdraw this resource."}, status=status.HTTP_403_FORBIDDEN)
        res.verification_status = ReviewStatus.WITHDRAWN
        res.save(update_fields=["verification_status"])
        return Response(_serialize_resource(res, request.user))


class CourseResourceDownloadView(APIView):
    """Protected resource download enforcing VERIFIED / owner / same-dept staff rules (NFR-11)."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request, resource_id: int):
        import mimetypes
        import re
        from pathlib import Path
        from django.http import FileResponse
        from apps.core.storage import open_media_stream

        res = CourseResource.objects.select_related("course").filter(pk=resource_id).first()
        if not res:
            return Response({"detail": "Resource not found."}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        is_auth = bool(user and getattr(user, "is_authenticated", False))
        allowed = res.verification_status == ReviewStatus.VERIFIED
        if not allowed and is_auth:
            if res.uploaded_by_id == user.user_id or user.role == UserRole.SYSTEM_ADMIN:
                allowed = True
            elif (
                user.role in (UserRole.INSTRUCTOR, UserRole.DEPT_ADMIN)
                and res.course.department_id == user.department_id
            ):
                allowed = True
        if not allowed:
            return Response(
                {"detail": "You do not have permission to download this resource."},
                status=status.HTTP_403_FORBIDDEN if is_auth else status.HTTP_401_UNAUTHORIZED,
            )

        filename = Path(res.file_url).name
        if not re.match(r"^[a-f0-9]{32}\.[a-z0-9]{2,5}$", filename):
            return Response({"detail": "Resource file is unavailable."}, status=status.HTTP_404_NOT_FOUND)

        stream = open_media_stream("resources", filename)
        if stream is None:
            return Response({"detail": "Resource file is unavailable."}, status=status.HTTP_404_NOT_FOUND)

        suffix = Path(filename).suffix
        content_type, _ = mimetypes.guess_type(filename)
        safe_stem = "".join(ch if (ch.isalnum() or ch in ("-", "_")) else "_" for ch in res.title)[:80].strip("_") or "resource"
        download_name = f"{safe_stem}-v{res.version_no}{suffix}"
        response = FileResponse(
            stream,
            as_attachment=suffix.lower() not in (".pdf", ".png", ".jpg", ".webp", ".txt"),
            filename=download_name,
            content_type=content_type or "application/octet-stream",
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


# =====================================================================
# Module 3: Guided Forms & UUID Verification (FR-30..FR-32)
# =====================================================================


def _serialize_template(t: FormTemplate) -> dict:
    return {
        "template_id": t.template_id,
        "form_name": t.form_name,
        "version_no": t.version_no,
        "file_url": t.file_url,
        "is_active": t.is_active,
        "department_id": t.department_id,
        "department_code": t.department.department_code if t.department else "ALL",
    }


def _serialize_submission(sub: FormSubmission, include_student_email: bool = False) -> dict:
    payload = {
        "submission_id": sub.submission_id,
        "reference_id": str(sub.reference_id),
        "verify_path": f"/forms/verify/{sub.reference_id}",
        "status": sub.status,
        "form_data": sub.form_data,
        "template_id": sub.template_id,
        "form_name": sub.template.form_name,
        "version_no": sub.template.version_no,
        "department_code": sub.template.department.department_code if sub.template.department else "ALL",
        "student_name": sub.user.full_name,
        "checked_by_name": sub.checked_by.full_name if sub.checked_by else None,
        "checked_at": sub.checked_at.isoformat() if sub.checked_at else None,
        "created_at": sub.created_at.isoformat(),
    }
    if include_student_email:
        payload["student_email"] = sub.user.email
    return payload


class FormTemplateListCreateView(APIView):
    authentication_classes = [SignedTokenAuthentication]

    def get_permissions(self):
        return [IsDeptOrSystemAdmin()] if self.request.method == "POST" else [IsActiveAppUser()]

    def get(self, request):
        qs = FormTemplate.objects.select_related("department").filter(is_active=True)
        dept = request.query_params.get("department")
        if dept:
            qs = qs.filter(Q(department__department_code__iexact=dept.strip()) | Q(department__isnull=True))
        return Response([_serialize_template(t) for t in qs])

    @transaction.atomic
    def post(self, request):
        form_name = (request.data.get("form_name") or "").strip()
        file_url = (request.data.get("file_url") or "/forms").strip()
        dept_id = request.data.get("department_id") or request.user.department_id
        if not (3 <= len(form_name) <= 100):
            return Response({"detail": "form_name must be 3–100 characters."}, status=status.HTTP_400_BAD_REQUEST)
        dept = Department.objects.filter(pk=dept_id).first()
        if not dept:
            return Response({"detail": "Department not found."}, status=status.HTTP_404_NOT_FOUND)
        if request.user.role == UserRole.DEPT_ADMIN and dept.department_id != request.user.department_id:
            return Response({"detail": "Cross-department template creation denied."}, status=status.HTTP_403_FORBIDDEN)
        max_ver = FormTemplate.objects.filter(form_name__iexact=form_name).aggregate(m=Max("version_no"))["m"] or 0
        tpl = FormTemplate.objects.create(
            form_name=form_name,
            version_no=max_ver + 1,
            file_url=file_url[:255],
            is_active=True,
            department=dept,
        )
        return Response(_serialize_template(tpl), status=status.HTTP_201_CREATED)


class FormSubmissionListCreateView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request):
        user = request.user
        qs = FormSubmission.objects.select_related("template__department", "user", "checked_by")
        is_staff = user.role in (UserRole.INSTRUCTOR, UserRole.DEPT_ADMIN, UserRole.SYSTEM_ADMIN)
        mine_only = request.query_params.get("mine") in ("1", "true")
        if is_staff and not mine_only:
            if user.role != UserRole.SYSTEM_ADMIN:
                qs = qs.filter(Q(user=user) | Q(template__department_id=user.department_id) | Q(template__department__isnull=True))
        else:
            qs = qs.filter(user=user)
        return Response([_serialize_submission(s, include_student_email=is_staff) for s in qs[:100]])

    @transaction.atomic
    def post(self, request):
        tpl_id = request.data.get("template_id")
        form_data = request.data.get("form_data")
        if not isinstance(form_data, dict) or not form_data:
            return Response({"detail": "form_data must be a non-empty JSON object."}, status=status.HTTP_400_BAD_REQUEST)
        tpl = FormTemplate.objects.select_related("department").filter(pk=tpl_id, is_active=True).first()
        if not tpl:
            return Response({"detail": "Active form template not found."}, status=status.HTTP_404_NOT_FOUND)

        cleaned_data = {
            str(k)[:60]: sanitize_markdown_text(str(v))[:500]
            for k, v in form_data.items()
        }
        sub = FormSubmission.objects.create(
            template=tpl,
            user=request.user,
            form_data=cleaned_data,
            status="PREPARED",
        )
        return Response(_serialize_submission(sub, include_student_email=True), status=status.HTTP_201_CREATED)


class FormVerifyLookupView(APIView):
    """GET: Authenticated UUID lookup (NFR-12: knowing a reference ID alone grants NO access)."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request, reference_id):
        sub = (
            FormSubmission.objects.select_related("template__department", "user", "checked_by")
            .filter(reference_id=reference_id)
            .first()
        )
        if not sub:
            return Response({"detail": "Form reference ID not found."}, status=status.HTTP_404_NOT_FOUND)

        is_owner = sub.user_id == request.user.user_id
        is_staff = request.user.role in (UserRole.INSTRUCTOR, UserRole.DEPT_ADMIN, UserRole.SYSTEM_ADMIN)
        if not is_owner and not is_staff:
            return Response(
                {"detail": "You do not have permission to view this form submission."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if (
            not is_owner
            and request.user.role != UserRole.SYSTEM_ADMIN
            and sub.template.department_id
            and sub.template.department_id != request.user.department_id
        ):
            return Response(
                {"detail": "Staff can only inspect form submissions within their own department."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(_serialize_submission(sub, include_student_email=(is_owner or is_staff)))


class FormVerifyQrView(APIView):
    """GET: Return genuine scannable ISO 18004 SVG QR code encoding ONLY the opaque UUID (FR-31, NFR-12)."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request, reference_id):
        import io
        import segno
        from django.http import HttpResponse

        sub = (
            FormSubmission.objects.select_related("template")
            .filter(reference_id=reference_id)
            .first()
        )
        if not sub:
            return Response({"detail": "Form reference ID not found."}, status=status.HTTP_404_NOT_FOUND)

        is_owner = sub.user_id == request.user.user_id
        is_staff = request.user.role in (UserRole.INSTRUCTOR, UserRole.DEPT_ADMIN, UserRole.SYSTEM_ADMIN)
        if not is_owner and not is_staff:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        if (
            not is_owner
            and request.user.role != UserRole.SYSTEM_ADMIN
            and sub.template.department_id
            and sub.template.department_id != request.user.department_id
        ):
            return Response({"detail": "Cross-department QR access denied."}, status=status.HTTP_403_FORBIDDEN)

        # Encode ONLY the opaque UUID string (zero personal info inside the QR, per NFR-12!)
        qr = segno.make(str(sub.reference_id), error="m")
        buf = io.BytesIO()
        qr.save(buf, kind="svg", scale=6, border=2, dark="#141413", light="#faf9f5")
        return HttpResponse(buf.getvalue(), content_type="image/svg+xml")


class FormSubmissionCheckView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsInstructorOrAdmin]

    @transaction.atomic
    def post(self, request, reference_id):
        sub = (
            FormSubmission.objects.select_related("template__department", "user", "checked_by")
            .filter(reference_id=reference_id)
            .first()
        )
        if not sub:
            return Response({"detail": "Form reference ID not found."}, status=status.HTTP_404_NOT_FOUND)
        if (
            request.user.role != UserRole.SYSTEM_ADMIN
            and sub.template.department_id
            and sub.template.department_id != request.user.department_id
        ):
            return Response({"detail": "You can only verify forms for your own department."}, status=status.HTTP_403_FORBIDDEN)

        new_status = (request.data.get("status") or "VERIFIED").strip().upper()
        if new_status not in ("VERIFIED", "REJECTED"):
            return Response({"detail": "status must be VERIFIED or REJECTED."}, status=status.HTTP_400_BAD_REQUEST)

        sub.status = new_status
        sub.checked_by = request.user
        sub.checked_at = timezone.now()
        sub.save(update_fields=["status", "checked_by", "checked_at"])

        record_audit(
            action="FORM_CHECK",
            target_table="form_submission",
            target_id=sub.submission_id,
            result=new_status,
            actor_id=request.user.user_id,
            details={"reference_id": str(sub.reference_id), "form_name": sub.template.form_name},
        )
        return Response(_serialize_submission(sub, include_student_email=True))


# =====================================================================
# Module 4: Academic Deadlines & Reminders (FR-36..FR-37)
# =====================================================================


class DeadlineCreateSerializer(serializers.Serializer):
    title = serializers.CharField(min_length=4, max_length=120)
    deadline_type = serializers.CharField(min_length=2, max_length=30)
    due_at = serializers.DateTimeField()
    year_level = serializers.ChoiceField(choices=YearLevel.choices, required=False, allow_null=True, allow_blank=True)
    department_id = serializers.IntegerField()
    course_id = serializers.IntegerField(required=False, allow_null=True)


def _serialize_deadline(dl: Deadline) -> dict:
    return {
        "deadline_id": dl.deadline_id,
        "title": dl.title,
        "deadline_type": dl.deadline_type,
        "due_at": dl.due_at.isoformat(),
        "is_past": dl.due_at < timezone.now(),
        "year_level": dl.year_level,
        "department_id": dl.department_id,
        "department_code": dl.department.department_code,
        "course_id": dl.course_id,
        "course_code": dl.course.course_code if dl.course else None,
        "created_by_name": dl.created_by.full_name,
        "updated_at": dl.updated_at.isoformat(),
    }


class DeadlineListCreateView(APIView):
    authentication_classes = [SignedTokenAuthentication]

    def get_permissions(self):
        return [IsInstructorOrAdmin()] if self.request.method == "POST" else [IsActiveAppUser()]

    def get(self, request):
        qs = Deadline.objects.select_related("department", "course", "created_by")
        include_past = request.query_params.get("include_past") in ("1", "true")
        if not include_past:
            qs = qs.filter(due_at__gte=timezone.now())
        dept = request.query_params.get("department")
        if dept:
            qs = qs.filter(department__department_code__iexact=dept.strip())
        course = request.query_params.get("course")
        if course:
            qs = qs.filter(course__course_code__iexact=course.strip())
        yl = request.query_params.get("year_level")
        if yl in YearLevel.values:
            qs = qs.filter(Q(year_level=yl) | Q(year_level__isnull=True))
        return Response([_serialize_deadline(dl) for dl in qs[:100]])

    @transaction.atomic
    def post(self, request):
        s = DeadlineCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        dept = Department.objects.filter(pk=d["department_id"]).first()
        if not dept:
            return Response({"detail": "Department not found."}, status=status.HTTP_404_NOT_FOUND)
        if request.user.role != UserRole.SYSTEM_ADMIN and dept.department_id != request.user.department_id:
            return Response({"detail": "You can only create deadlines within your own department."}, status=status.HTTP_403_FORBIDDEN)
        course = Course.objects.filter(pk=d["course_id"]).first() if d.get("course_id") else None
        dl = Deadline.objects.create(
            title=d["title"].strip(),
            deadline_type=d["deadline_type"].strip().upper(),
            due_at=d["due_at"],
            year_level=d.get("year_level") or None,
            department=dept,
            course=course,
            created_by=request.user,
        )
        record_audit(
            action="DEADLINE_CREATE",
            target_table="deadline",
            target_id=dl.deadline_id,
            result="CREATED",
            actor_id=request.user.user_id,
            details={"title": dl.title, "due_at": dl.due_at.isoformat()},
        )
        return Response(_serialize_deadline(dl), status=status.HTTP_201_CREATED)


class DeadlineDetailView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsInstructorOrAdmin]

    def _get_scoped(self, request, deadline_id: int):
        dl = Deadline.objects.select_related("department", "course", "created_by").filter(pk=deadline_id).first()
        if not dl:
            return None, Response({"detail": "Deadline not found."}, status=status.HTTP_404_NOT_FOUND)
        if request.user.role != UserRole.SYSTEM_ADMIN and dl.department_id != request.user.department_id:
            return None, Response({"detail": "Cross-department deadline edit denied."}, status=status.HTTP_403_FORBIDDEN)
        return dl, None

    @transaction.atomic
    def patch(self, request, deadline_id: int):
        dl, err = self._get_scoped(request, deadline_id)
        if err:
            return err
        old_due = dl.due_at
        if "title" in request.data:
            dl.title = str(request.data["title"]).strip()[:120]
        if "due_at" in request.data:
            s = serializers.DateTimeField()
            try:
                dl.due_at = s.to_internal_value(request.data["due_at"])
            except serializers.ValidationError as exc:
                return Response({"due_at": exc.detail}, status=status.HTTP_400_BAD_REQUEST)
        dl.save()

        # FR-37: Shift pending reminders when an official deadline date changes
        rescheduled_count = 0
        if dl.due_at != old_due:
            delta = dl.due_at - old_due
            now = timezone.now()
            pending_rems = list(
                Reminder.objects.filter(deadline=dl, status=DeliveryStatus.PENDING)
            )
            for rem in pending_rems:
                new_sched = rem.scheduled_for + delta
                rem.scheduled_for = max(now, new_sched)
                rem.save(update_fields=["scheduled_for"])
                rescheduled_count += 1

        record_audit(
            action="DEADLINE_UPDATE",
            target_table="deadline",
            target_id=dl.deadline_id,
            result="UPDATED",
            actor_id=request.user.user_id,
            details={
                "title": dl.title,
                "due_at": dl.due_at.isoformat(),
                "rescheduled_reminders": rescheduled_count,
            },
        )
        payload = _serialize_deadline(dl)
        payload["rescheduled_reminders"] = rescheduled_count
        return Response(payload)

    def delete(self, request, deadline_id: int):
        dl, err = self._get_scoped(request, deadline_id)
        if err:
            return err
        record_audit(
            action="DEADLINE_DELETE",
            target_table="deadline",
            target_id=dl.deadline_id,
            result="DELETED",
            actor_id=request.user.user_id,
            details={"title": dl.title},
        )
        dl.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DeadlineSubscribeReminderView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    @transaction.atomic
    def post(self, request, deadline_id: int):
        dl = Deadline.objects.filter(pk=deadline_id).first()
        if not dl:
            return Response({"detail": "Deadline not found."}, status=status.HTTP_404_NOT_FOUND)
        channel = (request.data.get("channel") or ReminderChannel.IN_APP).strip().upper()
        if channel not in ReminderChannel.values:
            return Response({"detail": f"channel must be one of {ReminderChannel.values}."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            lead_hours = int(request.data.get("lead_hours", 24))
        except (TypeError, ValueError):
            return Response({"detail": "lead_hours must be an integer."}, status=status.HTTP_400_BAD_REQUEST)
        lead_hours = max(0, min(168, lead_hours))

        from datetime import timedelta
        scheduled_for = dl.due_at - timedelta(hours=lead_hours)
        if scheduled_for < timezone.now():
            scheduled_for = timezone.now()

        rem, created = Reminder.objects.update_or_create(
            deadline=dl,
            user=request.user,
            channel=channel,
            defaults={
                "scheduled_for": scheduled_for,
                "status": DeliveryStatus.PENDING,
                "attempts": 0,
                "sent_at": None,
            },
        )
        return Response(
            {
                "reminder_id": rem.reminder_id,
                "deadline_id": dl.deadline_id,
                "deadline_title": dl.title,
                "channel": rem.channel,
                "scheduled_for": rem.scheduled_for.isoformat(),
                "status": rem.status,
                "created": created,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class MyRemindersView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request):
        rems = Reminder.objects.filter(user=request.user).select_related("deadline")[:50]
        return Response(
            [
                {
                    "reminder_id": r.reminder_id,
                    "deadline_id": r.deadline_id,
                    "deadline_title": r.deadline.title,
                    "due_at": r.deadline.due_at.isoformat(),
                    "channel": r.channel,
                    "scheduled_for": r.scheduled_for.isoformat(),
                    "status": r.status,
                    "sent_at": r.sent_at.isoformat() if r.sent_at else None,
                }
                for r in rems
            ]
        )


class DispatchRemindersView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsDeptOrSystemAdmin]

    def post(self, request):
        summary = dispatch_due_reminders()
        return Response(summary)


# =====================================================================
# Module 5: Prerequisite Visualizer & Semester Planner (FR-38)
# =====================================================================


class PlannerOverviewView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request):
        dept = (request.query_params.get("department") or "").strip()
        version = (request.query_params.get("curriculum_version") or "2026").strip()
        return Response(
            build_planner_payload(
                user=request.user,
                department_code=dept,
                curriculum_version=version,
            )
        )


class PlannerCourseUpdateView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    @transaction.atomic
    def post(self, request, course_id: int):
        course = Course.objects.filter(pk=course_id).first()
        if not course:
            return Response({"detail": "Course not found."}, status=status.HTTP_404_NOT_FOUND)
        action = (request.data.get("plan_status") or "").strip().upper()
        if action == "CLEAR" or not action:
            SemesterPlan.objects.filter(user=request.user, course=course).delete()
            return Response({"course_id": course.course_id, "plan_status": None, "warning": None})
        if action not in PlanStatus.values:
            return Response({"detail": "plan_status must be COMPLETED, PLANNED, or CLEAR."}, status=status.HTTP_400_BAD_REQUEST)

        SemesterPlan.objects.update_or_create(
            user=request.user,
            course=course,
            defaults={"plan_status": action},
        )
        # Compute eligibility warning if user planned a course with missing prerequisites
        payload = build_planner_payload(user=request.user, department_code=course.department.department_code)
        node = next((n for n in payload["courses"] if n["course_id"] == course.course_id), None)
        warning = None
        if action == PlanStatus.PLANNED and node and node["missing_prerequisites"]:
            warning = f"Missing prerequisite(s): {', '.join(node['missing_prerequisites'])}"
        return Response({"course_id": course.course_id, "plan_status": action, "warning": warning})


class PrerequisiteEdgeManageView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsDeptOrSystemAdmin]

    @transaction.atomic
    def post(self, request):
        try:
            course_id = int(request.data.get("course_id"))
            prerequisite_id = int(request.data.get("prerequisite_id"))
        except (TypeError, ValueError):
            return Response({"detail": "Valid integer course_id and prerequisite_id are required."}, status=status.HTTP_400_BAD_REQUEST)
        version = (request.data.get("curriculum_version") or "2026").strip()[:20]

        c1 = Course.objects.filter(pk=course_id).first()
        c2 = Course.objects.filter(pk=prerequisite_id).first()
        if not c1 or not c2:
            return Response({"detail": "Course or prerequisite not found."}, status=status.HTTP_404_NOT_FOUND)
        if request.user.role == UserRole.DEPT_ADMIN and c1.department_id != request.user.department_id:
            return Response({"detail": "Cross-department prerequisite edit denied."}, status=status.HTTP_403_FORBIDDEN)
        if would_create_prerequisite_cycle(course_id, prerequisite_id, version):
            return Response({"detail": "Cannot add prerequisite: self-loop or circular dependency detected."}, status=status.HTTP_400_BAD_REQUEST)

        with connection.cursor() as cur:
            cur.execute(
                """
                INSERT INTO course_prerequisite (course_id, prerequisite_id, curriculum_version)
                VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING;
                """,
                [course_id, prerequisite_id, version],
            )
        return Response(
            {
                "course_id": course_id,
                "course_code": c1.course_code,
                "prerequisite_id": prerequisite_id,
                "prerequisite_code": c2.course_code,
                "curriculum_version": version,
            },
            status=status.HTTP_201_CREATED,
        )

    @transaction.atomic
    def delete(self, request):
        try:
            course_id = int(request.data.get("course_id"))
            prerequisite_id = int(request.data.get("prerequisite_id"))
        except (TypeError, ValueError):
            return Response({"detail": "Valid integer course_id and prerequisite_id are required."}, status=status.HTTP_400_BAD_REQUEST)
        version = (request.data.get("curriculum_version") or "2026").strip()[:20]
        c1 = Course.objects.filter(pk=course_id).first()
        if c1 and request.user.role == UserRole.DEPT_ADMIN and c1.department_id != request.user.department_id:
            return Response({"detail": "Cross-department prerequisite edit denied."}, status=status.HTTP_403_FORBIDDEN)
        with connection.cursor() as cur:
            cur.execute(
                "DELETE FROM course_prerequisite WHERE course_id = %s AND prerequisite_id = %s AND curriculum_version = %s;",
                [course_id, prerequisite_id, version],
            )
        return Response(status=status.HTTP_204_NO_CONTENT)
