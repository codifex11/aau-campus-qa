"""API views for voting, verification/expiration, suspicious-vote alerts, and RPT-03 profile summary."""
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.auth import SignedTokenAuthentication
from apps.accounts.models import UserRole
from apps.accounts.permissions import IsActiveAppUser, IsInstructorOrAdmin
from apps.core.models import record_audit
from apps.qa.models import Answer, Question

from .models import ReputationLog, Verification, VerificationStatus, Vote, VoteType
from .services import (
    DAILY_POSITIVE_REP_CAP,
    apply_answer_vote,
    get_daily_positive_earned,
    get_latest_verification_payload,
)


class VoteSerializer(serializers.Serializer):
    vote_type = serializers.ChoiceField(choices=VoteType.choices)


class VerifyAnswerSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=VerificationStatus.choices, default=VerificationStatus.VERIFIED)
    review_due_date = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class AnswerVoteView(APIView):
    """POST: Cast, toggle, or switch an UP/DOWN vote atomically (FR-11, FR-14, NFR-13)."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def post(self, request, answer_id: int):
        answer = Answer.objects.select_related("user", "question").filter(pk=answer_id).first()
        if not answer:
            return Response({"detail": "Answer not found."}, status=status.HTTP_404_NOT_FOUND)

        if answer.user_id == request.user.user_id:
            return Response(
                {"detail": "You cannot vote on your own answer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = VoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = apply_answer_vote(
            voter=request.user,
            answer=answer,
            vote_type=serializer.validated_data["vote_type"],
        )
        return Response(result, status=status.HTTP_200_OK)


class AnswerVerifyView(APIView):
    """POST: Instructor / Dept Admin / System Admin verifies an answer (FR-09, FR-27..29, FRM-11)."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsInstructorOrAdmin]

    @transaction.atomic
    def post(self, request, answer_id: int):
        answer = Answer.objects.select_related("question", "user").filter(pk=answer_id).first()
        if not answer:
            return Response({"detail": "Answer not found."}, status=status.HTTP_404_NOT_FOUND)

        # Department scoping for non-SYSTEM_ADMIN staff
        if (
            request.user.role != UserRole.SYSTEM_ADMIN
            and answer.question.department_id != request.user.department_id
        ):
            return Response(
                {"detail": "You can only verify answers within your own department."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = VerifyAnswerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if data.get("review_due_date") and data["review_due_date"] < timezone.localdate():
            return Response(
                {"review_due_date": ["Review due date cannot be in the past."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        record = Verification.objects.create(
            answer=answer,
            verifier=request.user,
            status=data["status"],
            review_due_date=data.get("review_due_date"),
            notes=data.get("notes") or None,
        )

        record_audit(
            action="VERIFY",
            target_table="answer",
            target_id=answer.answer_id,
            result=data["status"],
            actor_id=request.user.user_id,
            details={
                "verification_id": record.verification_id,
                "review_due_date": str(data["review_due_date"]) if data.get("review_due_date") else None,
                "notes": data.get("notes", ""),
            },
        )

        # FR-22: Notify answer author of verification status update
        if answer.user_id != request.user.user_id:
            from apps.accounts.models import UserPreference
            from apps.community.models import NotificationType
            from apps.community.services import create_notification

            pref = UserPreference.objects.filter(user=answer.user).first()
            if pref is None or pref.alert_accepted_verified:
                create_notification(
                    user=answer.user,
                    notification_type=NotificationType.VERIFIED,
                    message=f"Answer verification updated to {data['status']} on: {answer.question.title}",
                    link_url=f"/questions/{answer.question_id}",
                )

        return Response(
            {
                "message": f"Verification recorded: {data['status']}.",
                "verification": get_latest_verification_payload(answer.answer_id),
            },
            status=status.HTTP_201_CREATED,
        )


class AnswerVerificationHistoryView(APIView):
    """GET: Full verification check history for an answer (FR-28)."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request, answer_id: int):
        records = (
            Verification.objects.filter(answer_id=answer_id)
            .select_related("verifier")
            .order_by("-verification_date")
        )
        data = [
            {
                "verification_id": r.verification_id,
                "status": r.status,
                "verification_date": r.verification_date.isoformat(),
                "review_due_date": r.review_due_date.isoformat() if r.review_due_date else None,
                "notes": r.notes,
                "verifier_name": r.verifier.full_name,
                "verifier_role": r.verifier.role,
            }
            for r in records
        ]
        return Response(data)


class ProfileSummaryView(APIView):
    """GET: RPT-03 User Reputation & Contribution Summary dashboard."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request):
        user = request.user
        earned_today = get_daily_positive_earned(user.user_id)
        questions_count = Question.objects.filter(user=user).count()
        answers_qs = Answer.objects.filter(user=user)
        answers_count = answers_qs.count()
        accepted_count = answers_qs.filter(is_accepted=True).count()

        # Single DISTINCT ON query replaces N+1 per-answer verification lookup loop
        from django.db import connection
        verified_count = 0
        today = timezone.localdate()
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM (
                    SELECT DISTINCT ON (v.answer_id) v.status::text AS status, v.review_due_date
                    FROM verification v
                    JOIN answer a ON a.answer_id = v.answer_id
                    WHERE a.user_id = %s
                    ORDER BY v.answer_id, v.verification_date DESC
                ) latest
                WHERE status = 'VERIFIED' AND (review_due_date IS NULL OR review_due_date >= %s);
                """,
                [user.user_id, today],
            )
            verified_count = int(cur.fetchone()[0])

        recent_logs = [
            {
                "log_id": log.log_id,
                "points_change": log.points_change,
                "reason": log.reason,
                "answer_id": log.answer_id,
                "created_at": log.created_at.isoformat(),
            }
            for log in ReputationLog.objects.filter(user=user)[:25]
        ]

        uncounted_votes_cast = Vote.objects.filter(user=user, is_counted=False).count()

        return Response(
            {
                "user_id": user.user_id,
                "full_name": user.full_name,
                "email": user.email,
                "role": user.role,
                "department_name": user.department.department_name,
                "reputation_points": user.reputation_points,
                "earned_today": earned_today,
                "daily_cap": DAILY_POSITIVE_REP_CAP,
                "questions_posted": questions_count,
                "answers_submitted": answers_count,
                "accepted_answers": accepted_count,
                "verified_answers": verified_count,
                "uncounted_votes_cast": uncounted_votes_cast,
                "recent_logs": recent_logs,
            }
        )
