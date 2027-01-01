"""API views for official notices, moderation/rollback, anti-abuse, and notifications (FR-18..FR-22)."""
import csv

from django.db import transaction
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.auth import SignedTokenAuthentication
from apps.accounts.models import AppUser, UserPreference, UserRole
from apps.accounts.permissions import IsActiveAppUser, IsDeptOrSystemAdmin, IsInstructorOrAdmin
from apps.core.models import Course, Department, record_audit
from apps.qa.helpers import build_search_text
from apps.qa.models import Answer, PostRevision, Question
from apps.reputation.models import ReputationLog

from .models import (
    ContentFlag,
    FlagReason,
    FlagStatus,
    NoticeType,
    Notification,
    NotificationType,
    OfficialNotice,
    ScopeType,
)
from .services import create_notification, get_anti_abuse_summary


# ---------- Serializers ----------


class OfficialNoticeCreateSerializer(serializers.Serializer):
    notice_type = serializers.ChoiceField(choices=NoticeType.choices, default=NoticeType.NOTICE)
    title = serializers.CharField(min_length=5, max_length=120)
    content = serializers.CharField(min_length=10, max_length=3000)
    scope_type = serializers.ChoiceField(choices=ScopeType.choices, default=ScopeType.DEPARTMENT)
    department_id = serializers.IntegerField(required=False, allow_null=True)
    course_id = serializers.IntegerField(required=False, allow_null=True)
    is_pinned = serializers.BooleanField(default=True)
    send_telegram = serializers.BooleanField(default=False)
    broadcast_notifications = serializers.BooleanField(default=True)
    expires_at = serializers.DateField()
    review_due_date = serializers.DateField(required=False, allow_null=True)

    def validate(self, attrs):
        today = timezone.localdate()
        if attrs["expires_at"] <= today:
            raise serializers.ValidationError({"expires_at": ["Expiration date must be in the future."]})
        scope = attrs["scope_type"]
        if scope == ScopeType.DEPARTMENT and not attrs.get("department_id"):
            raise serializers.ValidationError({"department_id": ["Department is required for department notices."]})
        if scope == ScopeType.COURSE and not attrs.get("course_id"):
            raise serializers.ValidationError({"course_id": ["Course is required for course notices."]})
        return attrs


class OfficialNoticeUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(min_length=5, max_length=120, required=False)
    content = serializers.CharField(min_length=10, max_length=3000, required=False)
    is_pinned = serializers.BooleanField(required=False)
    expires_at = serializers.DateField(required=False)
    review_due_date = serializers.DateField(required=False, allow_null=True)


class ContentFlagCreateSerializer(serializers.Serializer):
    question_id = serializers.IntegerField(required=False, allow_null=True)
    answer_id = serializers.IntegerField(required=False, allow_null=True)
    reason = serializers.ChoiceField(choices=FlagReason.choices)
    notes = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        has_q = bool(attrs.get("question_id"))
        has_a = bool(attrs.get("answer_id"))
        if has_q == has_a:
            raise serializers.ValidationError("Provide exactly one of question_id or answer_id.")
        return attrs


class ModerationReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[FlagStatus.RESOLVED, FlagStatus.DISMISSED, FlagStatus.ROLLED_BACK]
    )
    resolution = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    revision_id = serializers.IntegerField(required=False, allow_null=True)
    hide_question = serializers.BooleanField(required=False, default=False)


def _serialize_notice(n: OfficialNotice) -> dict:
    return {
        "notice_id": n.notice_id,
        "notice_type": n.notice_type,
        "title": n.title,
        "content": n.content,
        "scope_type": n.scope_type,
        "department_id": n.department_id,
        "department_code": n.department.department_code if n.department else None,
        "department_name": n.department.department_name if n.department else None,
        "course_id": n.course_id,
        "course_code": n.course.course_code if n.course else None,
        "course_name": n.course.course_name if n.course else None,
        "is_pinned": n.is_pinned,
        "send_telegram": n.send_telegram,
        "expires_at": n.expires_at.isoformat(),
        "review_due_date": n.review_due_date.isoformat() if n.review_due_date else None,
        "created_by_id": n.created_by_id,
        "created_by_name": n.created_by.full_name,
        "created_by_role": n.created_by.role,
        "created_at": n.created_at.isoformat(),
        "updated_at": n.updated_at.isoformat(),
        "is_expired": n.expires_at < timezone.localdate(),
    }


def _serialize_flag(f: ContentFlag) -> dict:
    target_type = "question" if f.question_id else "answer"
    question_id = f.question_id if f.question_id else (f.answer.question_id if f.answer else None)
    dept_id = (
        f.question.department_id
        if f.question
        else (f.answer.question.department_id if f.answer else None)
    )
    excerpt = ""
    if f.question:
        excerpt = f.question.title
    elif f.answer:
        excerpt = f.answer.body_markdown[:180]

    revs_qs = (
        PostRevision.objects.filter(question_id=f.question_id)
        if f.question_id
        else PostRevision.objects.filter(answer_id=f.answer_id)
    ).select_related("edited_by").order_by("-created_at")[:10]

    return {
        "flag_id": f.flag_id,
        "target_type": target_type,
        "question_id": question_id,
        "answer_id": f.answer_id,
        "department_id": dept_id,
        "excerpt": excerpt,
        "reason": f.reason,
        "notes": f.notes,
        "status": f.status,
        "resolution": f.resolution,
        "flagged_by_name": f.flagged_by.full_name,
        "flagged_by_email": f.flagged_by.email,
        "reviewed_by_name": f.reviewed_by.full_name if f.reviewed_by else None,
        "created_at": f.created_at.isoformat(),
        "resolved_at": f.resolved_at.isoformat() if f.resolved_at else None,
        "revisions": [
            {
                "revision_id": r.revision_id,
                "edit_summary": r.edit_summary,
                "edited_by_name": r.edited_by.full_name,
                "created_at": r.created_at.isoformat(),
                "preview": r.body_markdown[:160],
            }
            for r in revs_qs
        ],
    }


# ---------- Official Notices (RPT-02, FRM-06) ----------


class OfficialNoticeListCreateView(APIView):
    authentication_classes = [SignedTokenAuthentication]

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsInstructorOrAdmin()]
        return [IsActiveAppUser()]

    def get(self, request):
        today = timezone.localdate()
        qs = OfficialNotice.objects.select_related("department", "course", "created_by")

        include_expired = request.query_params.get("include_expired") in ("1", "true")
        is_staff = bool(
            request.user
            and getattr(request.user, "is_authenticated", False)
            and request.user.role in (UserRole.INSTRUCTOR, UserRole.DEPT_ADMIN, UserRole.SYSTEM_ADMIN)
        )
        if not (include_expired and is_staff):
            qs = qs.filter(expires_at__gte=today)

        dept = request.query_params.get("department")
        if dept:
            qs = qs.filter(
                Q(department__department_code__iexact=dept.strip())
                | Q(course__department__department_code__iexact=dept.strip())
            )

        course = request.query_params.get("course")
        if course:
            qs = qs.filter(course__course_code__iexact=course.strip())

        notice_type = request.query_params.get("notice_type")
        if notice_type in NoticeType.values:
            qs = qs.filter(notice_type=notice_type)

        return Response([_serialize_notice(n) for n in qs[:100]])

    @transaction.atomic
    def post(self, request):
        serializer = OfficialNoticeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        dept_obj = None
        course_obj = None
        if data["scope_type"] == ScopeType.DEPARTMENT:
            dept_obj = Department.objects.filter(pk=data["department_id"]).first()
            if not dept_obj:
                return Response({"detail": "Department not found."}, status=status.HTTP_404_NOT_FOUND)
        else:
            course_obj = Course.objects.select_related("department").filter(pk=data["course_id"]).first()
            if not course_obj:
                return Response({"detail": "Course not found."}, status=status.HTTP_404_NOT_FOUND)
            dept_obj = course_obj.department

        if (
            request.user.role != UserRole.SYSTEM_ADMIN
            and dept_obj
            and dept_obj.department_id != request.user.department_id
        ):
            return Response(
                {"detail": "You can only publish notices within your own department."},
                status=status.HTTP_403_FORBIDDEN,
            )

        notice = OfficialNotice.objects.create(
            notice_type=data["notice_type"],
            title=data["title"],
            content=data["content"],
            scope_type=data["scope_type"],
            department=dept_obj if data["scope_type"] == ScopeType.DEPARTMENT else None,
            course=course_obj if data["scope_type"] == ScopeType.COURSE else None,
            is_pinned=data["is_pinned"],
            send_telegram=data["send_telegram"],
            expires_at=data["expires_at"],
            review_due_date=data.get("review_due_date"),
            created_by=request.user,
        )

        record_audit(
            action="NOTICE_PUBLISH",
            target_table="official_notice",
            target_id=notice.notice_id,
            result="CREATED",
            actor_id=request.user.user_id,
            details={"title": notice.title, "scope_type": notice.scope_type, "expires_at": str(notice.expires_at)},
        )

        notified_count = 0
        if data.get("broadcast_notifications", True) and dept_obj:
            recipient_ids = set(
                UserPreference.objects.filter(
                    user__department=dept_obj,
                    user__account_status="ACTIVE",
                    alert_official_notice=True,
                ).values_list("user_id", flat=True)
            )
            recipient_ids.discard(request.user.user_id)
            if recipient_ids:
                recipients = AppUser.objects.filter(user_id__in=recipient_ids)
                for u in recipients:
                    create_notification(
                        user=u,
                        notification_type=NotificationType.OFFICIAL_NOTICE,
                        message=f"Official Notice: {notice.title}",
                        link_url="/notices",
                        send_telegram=bool(notice.send_telegram),
                    )
                    notified_count += 1

        payload = _serialize_notice(notice)
        payload["notified_count"] = notified_count
        return Response(payload, status=status.HTTP_201_CREATED)


class OfficialNoticeDetailView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsInstructorOrAdmin]

    def _get_scoped_notice(self, request, notice_id: int):
        notice = (
            OfficialNotice.objects.select_related("department", "course__department", "created_by")
            .filter(pk=notice_id)
            .first()
        )
        if not notice:
            return None, Response({"detail": "Notice not found."}, status=status.HTTP_404_NOT_FOUND)
        target_dept_id = (
            notice.department_id if notice.department_id else (notice.course.department_id if notice.course else None)
        )
        if request.user.role != UserRole.SYSTEM_ADMIN and target_dept_id != request.user.department_id:
            return None, Response(
                {"detail": "You can only manage notices within your own department."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return notice, None

    @transaction.atomic
    def patch(self, request, notice_id: int):
        notice, err = self._get_scoped_notice(request, notice_id)
        if err:
            return err
        serializer = OfficialNoticeUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        for field in ("title", "content", "is_pinned", "expires_at", "review_due_date"):
            if field in data:
                setattr(notice, field, data[field])
        notice.save()

        record_audit(
            action="NOTICE_UPDATE",
            target_table="official_notice",
            target_id=notice.notice_id,
            result="UPDATED",
            actor_id=request.user.user_id,
            details={"is_pinned": notice.is_pinned, "expires_at": str(notice.expires_at)},
        )
        return Response(_serialize_notice(notice))

    @transaction.atomic
    def delete(self, request, notice_id: int):
        notice, err = self._get_scoped_notice(request, notice_id)
        if err:
            return err
        record_audit(
            action="NOTICE_DELETE",
            target_table="official_notice",
            target_id=notice.notice_id,
            result="DELETED",
            actor_id=request.user.user_id,
            details={"title": notice.title},
        )
        notice.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------- Content Flags & Moderation (FRM-07, RPT-04, FR-18..FR-21) ----------


class ContentFlagCreateView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    @transaction.atomic
    def post(self, request):
        serializer = ContentFlagCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        question = None
        answer = None
        if data.get("question_id"):
            question = Question.objects.filter(pk=data["question_id"]).first()
            if not question:
                return Response({"detail": "Question not found."}, status=status.HTTP_404_NOT_FOUND)
            if question.user_id == request.user.user_id:
                return Response({"detail": "You cannot flag your own question."}, status=status.HTTP_400_BAD_REQUEST)
            if ContentFlag.objects.filter(question=question, flagged_by=request.user).exists():
                return Response(
                    {"detail": "You have already flagged this question."},
                    status=status.HTTP_409_CONFLICT,
                )
        else:
            answer = Answer.objects.select_related("question").filter(pk=data["answer_id"]).first()
            if not answer:
                return Response({"detail": "Answer not found."}, status=status.HTTP_404_NOT_FOUND)
            if answer.user_id == request.user.user_id:
                return Response({"detail": "You cannot flag your own answer."}, status=status.HTTP_400_BAD_REQUEST)
            if ContentFlag.objects.filter(answer=answer, flagged_by=request.user).exists():
                return Response(
                    {"detail": "You have already flagged this answer."},
                    status=status.HTTP_409_CONFLICT,
                )

        flag = ContentFlag.objects.create(
            question=question,
            answer=answer,
            reason=data["reason"],
            notes=data.get("notes") or None,
            flagged_by=request.user,
            status=FlagStatus.PENDING,
        )
        return Response(_serialize_flag(flag), status=status.HTTP_201_CREATED)


def _get_scoped_flags_qs(user, status_filter: str | None = None):
    qs = ContentFlag.objects.select_related(
        "question", "answer", "answer__question", "flagged_by", "reviewed_by"
    )
    if user.role == UserRole.DEPT_ADMIN:
        qs = qs.filter(
            Q(question__department_id=user.department_id)
            | Q(answer__question__department_id=user.department_id)
        )
    if status_filter and status_filter in FlagStatus.values:
        qs = qs.filter(status=status_filter)
    return qs.order_by("-created_at")


class ModerationFlagListView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsDeptOrSystemAdmin]

    def get(self, request):
        status_filter = request.query_params.get("status")
        qs = _get_scoped_flags_qs(request.user, status_filter)
        return Response([_serialize_flag(f) for f in qs[:100]])


class ModerationFlagReviewView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsDeptOrSystemAdmin]

    @transaction.atomic
    def post(self, request, flag_id: int):
        flag = (
            ContentFlag.objects.select_related("question__course", "answer__question", "flagged_by", "reviewed_by")
            .prefetch_related("question__tags")
            .filter(pk=flag_id)
            .first()
        )
        if not flag:
            return Response({"detail": "Flag not found."}, status=status.HTTP_404_NOT_FOUND)

        dept_id = (
            flag.question.department_id
            if flag.question
            else (flag.answer.question.department_id if flag.answer else None)
        )
        if request.user.role == UserRole.DEPT_ADMIN and dept_id != request.user.department_id:
            return Response(
                {"detail": "Department Admins can only moderate flags within their own department."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = ModerationReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        new_status = data["status"]
        resolution = data.get("resolution") or ""

        if new_status == FlagStatus.ROLLED_BACK:
            rev_id = data.get("revision_id")
            if flag.question_id:
                rev_qs = PostRevision.objects.filter(question_id=flag.question_id)
                rev = rev_qs.filter(pk=rev_id).first() if rev_id else rev_qs.order_by("-created_at").first()
                if not rev:
                    return Response(
                        {"detail": "No revision found to roll back to."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                q = flag.question
                PostRevision.objects.create(
                    question=q,
                    body_markdown=q.body_markdown,
                    edit_summary=f"Pre-rollback snapshot (Flag #{flag.flag_id})",
                    edited_by=request.user,
                )
                q.body_markdown = rev.body_markdown
                q.search_text = build_search_text(
                    q.title,
                    q.body_markdown,
                    q.course.course_code if q.course else "",
                    [t.tag_name for t in q.tags.all()],
                )
                q.save(update_fields=["body_markdown", "search_text", "updated_at"])
                resolution = resolution or f"Rolled back to revision #{rev.revision_id}"
            elif flag.answer_id:
                rev_qs = PostRevision.objects.filter(answer_id=flag.answer_id)
                rev = rev_qs.filter(pk=rev_id).first() if rev_id else rev_qs.order_by("-created_at").first()
                if not rev:
                    return Response(
                        {"detail": "No revision found to roll back to."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                ans = flag.answer
                PostRevision.objects.create(
                    answer=ans,
                    body_markdown=ans.body_markdown,
                    edit_summary=f"Pre-rollback snapshot (Flag #{flag.flag_id})",
                    edited_by=request.user,
                )
                ans.body_markdown = rev.body_markdown
                ans.save(update_fields=["body_markdown", "updated_at"])
                resolution = resolution or f"Rolled back to revision #{rev.revision_id}"

        if data.get("hide_question") and flag.question_id:
            flag.question.status = "HIDDEN"
            flag.question.save(update_fields=["status", "updated_at"])

        flag.status = new_status
        flag.resolution = resolution[:300] or new_status
        flag.reviewed_by = request.user
        flag.resolved_at = timezone.now()
        flag.save(update_fields=["status", "resolution", "reviewed_by", "resolved_at"])

        record_audit(
            action="FLAG_REVIEW",
            target_table="content_flag",
            target_id=flag.flag_id,
            result=new_status,
            actor_id=request.user.user_id,
            details={"resolution": flag.resolution, "hide_question": bool(data.get("hide_question"))},
        )
        return Response(_serialize_flag(flag))


class ModerationFlagExportView(APIView):
    """GET: RPT-04 UTF-8 CSV export of moderation queue."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsDeptOrSystemAdmin]

    def get(self, request):
        status_filter = request.query_params.get("status")
        qs = _get_scoped_flags_qs(request.user, status_filter)

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="moderation-report.csv"'
        response.write("\ufeff")  # UTF-8 BOM for Excel Amharic support

        writer = csv.writer(response)
        writer.writerow(
            [
                "flag_id",
                "target_type",
                "question_id",
                "answer_id",
                "reason",
                "status",
                "notes",
                "resolution",
                "flagged_by",
                "reviewed_by",
                "created_at",
                "resolved_at",
            ]
        )
        for f in qs:
            writer.writerow(
                [
                    f.flag_id,
                    "question" if f.question_id else "answer",
                    f.question_id or (f.answer.question_id if f.answer else ""),
                    f.answer_id or "",
                    f.reason,
                    f.status,
                    f.notes or "",
                    f.resolution or "",
                    f.flagged_by.email,
                    f.reviewed_by.email if f.reviewed_by else "",
                    f.created_at.isoformat(),
                    f.resolved_at.isoformat() if f.resolved_at else "",
                ]
            )
        return response


class AntiAbuseSummaryView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsDeptOrSystemAdmin]

    def get(self, request):
        return Response(get_anti_abuse_summary())


class RecalculateReputationView(APIView):
    """POST: Recompute a user's reputation_points strictly from reputation_log."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsDeptOrSystemAdmin]

    @transaction.atomic
    def post(self, request, user_id: int):
        target = AppUser.objects.select_for_update().filter(pk=user_id).first()
        if not target:
            return Response({"detail": "User not found."}, status=status.HTTP_404_NOT_FOUND)
        if request.user.role == UserRole.DEPT_ADMIN and target.department_id != request.user.department_id:
            return Response(
                {"detail": "Department Admins can only recalculate reputation within their department."},
                status=status.HTTP_403_FORBIDDEN,
            )

        previous = target.reputation_points
        total = ReputationLog.objects.filter(user=target).aggregate(s=Sum("points_change"))["s"] or 0
        target.reputation_points = int(total)
        target.save(update_fields=["reputation_points"])

        record_audit(
            action="REPUTATION_RECALCULATE",
            target_table="app_user",
            target_id=target.user_id,
            result="UPDATED",
            actor_id=request.user.user_id,
            details={"previous": previous, "recalculated": int(total)},
        )
        return Response(
            {
                "user_id": target.user_id,
                "previous_reputation": previous,
                "recalculated_reputation": int(total),
            }
        )


# ---------- In-App Notifications (RPT-07, FR-22) ----------


class NotificationListView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request):
        qs = Notification.objects.filter(user=request.user).select_related("telegram_delivery")
        unread_count = qs.filter(is_read=False).count()
        items = []
        for n in qs[:60]:
            tg_status = None
            try:
                tg_status = n.telegram_delivery.status
            except Exception:
                tg_status = None
            items.append(
                {
                    "notification_id": n.notification_id,
                    "notification_type": n.notification_type,
                    "message": n.message,
                    "link_url": n.link_url,
                    "is_read": n.is_read,
                    "created_at": n.created_at.isoformat(),
                    "telegram_status": tg_status,
                }
            )
        return Response({"unread_count": unread_count, "results": items})


class NotificationMarkReadView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def post(self, request, notification_id: int):
        updated = Notification.objects.filter(pk=notification_id, user=request.user).update(is_read=True)
        if not updated:
            return Response({"detail": "Notification not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response({"notification_id": notification_id, "is_read": True})


class NotificationMarkAllReadView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def post(self, request):
        count = Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response({"marked_read": count})
