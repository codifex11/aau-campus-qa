"""Core Q&A API views (FR-05..FR-10, FR-19, FR-20, FRM-03, FRM-04, FRM-11, RPT-01)."""
import json

from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from rest_framework import generics, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.auth import SignedTokenAuthentication
from apps.accounts.models import UserRole
from apps.accounts.permissions import IsActiveAppUser
from apps.core.models import Course, Tag
from apps.reputation.models import Verification, VerificationStatus

from .helpers import build_search_text, check_posting_limit, is_likely_spam, validate_and_save_diagram
from .models import Answer, PostRevision, Question, QuestionFollow, QuestionStatus, QuestionTag
from .serializers import (
    AnswerCreateSerializer,
    AnswerEditSerializer,
    AnswerSerializer,
    PostRevisionSerializer,
    QuestionCreateSerializer,
    QuestionDetailSerializer,
    QuestionEditSerializer,
    QuestionListSerializer,
)


def _parse_tags_input(raw_tags):
    if isinstance(raw_tags, list):
        return raw_tags
    if isinstance(raw_tags, str):
        raw = raw_tags.strip()
        if not raw:
            return []
        if raw.startswith("["):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(x) for x in parsed]
            except json.JSONDecodeError:
                pass
        return [t.strip() for t in raw.split(",") if t.strip()]
    return []


class QuestionListCreateView(generics.ListAPIView):
    """GET: Browse & filter questions. POST: Create a new question (FRM-03)."""

    authentication_classes = [SignedTokenAuthentication]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    serializer_class = QuestionListSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsActiveAppUser()]
        return [IsActiveAppUser()]

    def get_queryset(self):
        accepted_sub = Answer.objects.filter(question_id=OuterRef("pk"), is_accepted=True)
        qs = (
            Question.objects.exclude(status=QuestionStatus.HIDDEN)
            .select_related("user", "department", "course")
            .prefetch_related("tags")
            .annotate(
                answer_count=Count("answers"),
                has_accepted=Exists(accepted_sub),
                has_verified=Exists(Verification.objects.filter(answer__question_id=OuterRef("pk"), status=VerificationStatus.VERIFIED)),
            )
        )

        params = self.request.query_params
        dept = params.get("department")
        if dept:
            qs = qs.filter(department__department_code__iexact=dept.strip())

        course = params.get("course")
        if course:
            qs = qs.filter(course__course_code__iexact=course.strip())

        tag = params.get("tag")
        if tag:
            qs = qs.filter(tags__tag_name__iexact=tag.strip().lstrip("#")).distinct()

        status_filter = (params.get("status") or "all").lower()
        if status_filter == "unanswered":
            qs = qs.filter(answer_count=0)
        elif status_filter == "answered":
            qs = qs.filter(answer_count__gt=0)
        elif status_filter == "accepted":
            qs = qs.filter(has_accepted=True)
        elif status_filter == "verified":
            verified_sub = Verification.objects.filter(
                answer__question_id=OuterRef("pk"), status=VerificationStatus.VERIFIED
            )
            qs = qs.filter(Exists(verified_sub))

        q = (params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(body_markdown__icontains=q) | Q(search_text__icontains=q))

        return qs.order_by("-date_posted", "-question_id")

    @transaction.atomic
    def post(self, request):
        from django.conf import settings as dj_settings
        if not check_posting_limit(request.user.user_id, "question", max_per_hour=dj_settings.MAX_QUESTIONS_PER_HOUR):
            return Response(
                {"detail": f"Posting limit reached (max {dj_settings.MAX_QUESTIONS_PER_HOUR} questions per hour). Please try again later."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        payload = {
            "title": request.data.get("title", ""),
            "body_markdown": request.data.get("body_markdown", ""),
            "department_id": request.data.get("department_id"),
            "course_id": request.data.get("course_id") or None,
            "tags": _parse_tags_input(request.data.get("tags", [])),
            "is_anonymous": str(request.data.get("is_anonymous", "false")).lower() in ("true", "1", "on", "yes"),
        }
        serializer = QuestionCreateSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if is_likely_spam(f"{data['title']} {data['body_markdown']}"):
            return Response(
                {"detail": "Your post was rejected by the automated spam check. Please shorten links and try again."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        attachment_url = None
        if "attachment" in request.FILES:
            attachment_url = validate_and_save_diagram(request.FILES["attachment"])

        course_obj = Course.objects.filter(pk=data["course_id"]).first() if data.get("course_id") else None
        search_text = build_search_text(
            data["title"],
            data["body_markdown"],
            course_obj.course_code if course_obj else "",
            data["tags"],
        )

        question = Question.objects.create(
            title=data["title"],
            body_markdown=data["body_markdown"],
            attachment_url=attachment_url,
            is_anonymous=data["is_anonymous"],
            status=QuestionStatus.OPEN,
            user=request.user,
            department_id=data["department_id"],
            course=course_obj,
            search_text=search_text,
        )

        for tag_name in data["tags"]:
            tag_obj, _ = Tag.objects.get_or_create(tag_name=tag_name)
            QuestionTag.objects.get_or_create(question=question, tag=tag_obj)

        # Auto-follow own question
        QuestionFollow.objects.get_or_create(user=request.user, question=question)

        # Optional semantic embedding (graceful no-op when CPU model is not installed, NFR-20)
        from apps.search.service import save_question_embedding
        save_question_embedding(question.question_id, f"{question.title}\n{question.body_markdown}")

        detail_qs = (
            Question.objects.select_related("user", "department", "course")
            .prefetch_related("tags")
            .annotate(answer_count=Count("answers"))
            .get(pk=question.question_id)
        )
        return Response(
            QuestionDetailSerializer(detail_qs, context={"request": request, "is_following": True}).data,
            status=status.HTTP_201_CREATED,
        )


class QuestionDetailView(APIView):
    """GET: Thread view (RPT-01). PATCH: Edit question and record PostRevision."""

    authentication_classes = [SignedTokenAuthentication]

    def get_permissions(self):
        if self.request.method == "PATCH":
            return [IsActiveAppUser()]
        return [IsActiveAppUser()]

    def get(self, request, question_id: int):
        accepted_sub = Answer.objects.filter(question_id=OuterRef("pk"), is_accepted=True)
        question = (
            Question.objects.exclude(status=QuestionStatus.HIDDEN)
            .select_related("user", "department", "course")
            .prefetch_related("tags")
            .annotate(
                answer_count=Count("answers"),
                has_accepted=Exists(accepted_sub),
                has_verified=Exists(Verification.objects.filter(answer__question_id=OuterRef("pk"), status=VerificationStatus.VERIFIED)),
            )
            .filter(pk=question_id)
            .first()
        )
        if not question:
            return Response({"detail": "Question not found."}, status=status.HTTP_404_NOT_FOUND)

        is_following = False
        if request.user and getattr(request.user, "is_authenticated", False):
            is_following = QuestionFollow.objects.filter(user=request.user, question=question).exists()

        return Response(
            QuestionDetailSerializer(
                question, context={"request": request, "is_following": is_following}
            ).data
        )

    @transaction.atomic
    def patch(self, request, question_id: int):
        question = Question.objects.select_related("course").prefetch_related("tags").filter(pk=question_id).first()
        if not question:
            return Response({"detail": "Question not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = request.user.role in (UserRole.SYSTEM_ADMIN, UserRole.DEPT_ADMIN)
        if question.user_id != request.user.user_id and not is_admin:
            return Response({"detail": "You do not have permission to edit this question."}, status=status.HTTP_403_FORBIDDEN)
        if (
            is_admin
            and request.user.role == UserRole.DEPT_ADMIN
            and question.department_id != request.user.department_id
        ):
            return Response(
                {"detail": "Department Admins can only edit questions within their own department."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = QuestionEditSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # Save previous body to post_revision before updating
        PostRevision.objects.create(
            question=question,
            body_markdown=question.body_markdown,
            edit_summary=data["edit_summary"],
            edited_by=request.user,
        )

        if data.get("title"):
            question.title = data["title"]
        question.body_markdown = data["body_markdown"]
        question.search_text = build_search_text(
            question.title,
            question.body_markdown,
            question.course.course_code if question.course else "",
            [t.tag_name for t in question.tags.all()],
        )
        question.save(update_fields=["title", "body_markdown", "search_text", "updated_at"])

        from apps.search.service import save_question_embedding
        save_question_embedding(question.question_id, f"{question.title}\n{question.body_markdown}")

        return Response(QuestionDetailSerializer(question, context={"request": request}).data)


class QuestionFollowToggleView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def post(self, request, question_id: int):
        question = Question.objects.filter(pk=question_id).first()
        if not question:
            return Response({"detail": "Question not found."}, status=status.HTTP_404_NOT_FOUND)

        existing = QuestionFollow.objects.filter(user=request.user, question=question)
        if existing.exists():
            existing.delete()
            return Response({"is_following": False})
        QuestionFollow.objects.create(user=request.user, question=question)
        return Response({"is_following": True})


class QuestionRevisionsView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request, question_id: int):
        revs = PostRevision.objects.filter(question_id=question_id).select_related("edited_by")
        return Response(PostRevisionSerializer(revs, many=True).data)


class AnswerCreateView(APIView):
    """POST: Submit an answer to an open question (FRM-04)."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    @transaction.atomic
    def post(self, request, question_id: int):
        question = Question.objects.filter(pk=question_id).first()
        if not question or question.status != QuestionStatus.OPEN:
            return Response({"detail": "Question is not open for new answers."}, status=status.HTTP_400_BAD_REQUEST)

        if question.user_id == request.user.user_id and request.user.role == UserRole.STUDENT:
            return Response(
                {"detail": "Students cannot answer their own questions."},
                status=status.HTTP_403_FORBIDDEN,
            )

        from django.conf import settings as dj_settings
        if not check_posting_limit(request.user.user_id, "answer", max_per_hour=dj_settings.MAX_ANSWERS_PER_HOUR):
            return Response(
                {"detail": f"Posting limit reached (max {dj_settings.MAX_ANSWERS_PER_HOUR} answers per hour). Please try again later."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        serializer = AnswerCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if is_likely_spam(data["body_markdown"]):
            return Response(
                {"detail": "Your answer was rejected by the automated spam check."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        attachment_url = None
        if "attachment" in request.FILES:
            attachment_url = validate_and_save_diagram(request.FILES["attachment"])

        answer = Answer.objects.create(
            question=question,
            user=request.user,
            body_markdown=data["body_markdown"],
            attachment_url=attachment_url,
            academic_year=data.get("academic_year") or None,
            semester=data.get("semester") or None,
        )

        # FR-22: Notify followers who opted into new-answer alerts
        from apps.accounts.models import AppUser, UserPreference
        from apps.community.models import NotificationType
        from apps.community.services import create_notification

        follower_ids = set(
            QuestionFollow.objects.filter(question=question).values_list("user_id", flat=True)
        )
        follower_ids.discard(request.user.user_id)
        if follower_ids:
            opted_in_ids = set(
                UserPreference.objects.filter(
                    user_id__in=follower_ids, alert_answer=True
                ).values_list("user_id", flat=True)
            )
            # Default to notify when user has no preference row yet
            users_with_prefs = set(
                UserPreference.objects.filter(user_id__in=follower_ids).values_list("user_id", flat=True)
            )
            notify_ids = opted_in_ids | (follower_ids - users_with_prefs)
            for follower in AppUser.objects.filter(user_id__in=notify_ids):
                create_notification(
                    user=follower,
                    notification_type=NotificationType.ANSWER,
                    message=f"New answer on: {question.title}",
                    link_url=f"/questions/{question.question_id}",
                )

        return Response(AnswerSerializer(answer, context={"request": request}).data, status=status.HTTP_201_CREATED)


class AnswerEditView(APIView):
    """PATCH: Edit an answer and record the previous version in post_revision (FRM-04)."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    @transaction.atomic
    def patch(self, request, answer_id: int):
        answer = Answer.objects.select_related("user", "question").filter(pk=answer_id).first()
        if not answer:
            return Response({"detail": "Answer not found."}, status=status.HTTP_404_NOT_FOUND)

        is_admin = request.user.role in (UserRole.SYSTEM_ADMIN, UserRole.DEPT_ADMIN)
        if answer.user_id != request.user.user_id and not is_admin:
            return Response({"detail": "You do not have permission to edit this answer."}, status=status.HTTP_403_FORBIDDEN)
        if (
            is_admin
            and request.user.role == UserRole.DEPT_ADMIN
            and answer.question.department_id != request.user.department_id
        ):
            return Response(
                {"detail": "Department Admins can only edit answers within their own department."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = AnswerEditSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        PostRevision.objects.create(
            answer=answer,
            body_markdown=answer.body_markdown,
            edit_summary=data["edit_summary"],
            edited_by=request.user,
        )
        answer.body_markdown = data["body_markdown"]
        answer.save(update_fields=["body_markdown", "updated_at"])

        # FR-19 / FR-28: Editing verified guidance triggers re-review
        from apps.reputation.models import Verification, VerificationStatus

        latest_v = Verification.objects.filter(answer=answer).order_by("-verification_date").first()
        if latest_v and latest_v.status == VerificationStatus.VERIFIED:
            Verification.objects.create(
                answer=answer,
                verifier=request.user,
                status=VerificationStatus.NEEDS_REVIEW,
                notes=f"Auto-flagged after edit: {data['edit_summary']}"[:300],
            )

        return Response(AnswerSerializer(answer, context={"request": request}).data)


class AnswerAcceptView(APIView):
    """POST: Question author accepts (or swaps) the single accepted answer (FR-07, FRM-11)."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    @transaction.atomic
    def post(self, request, answer_id: int):
        answer = Answer.objects.select_related("question", "user").filter(pk=answer_id).first()
        if not answer:
            return Response({"detail": "Answer not found."}, status=status.HTTP_404_NOT_FOUND)

        if answer.question.user_id != request.user.user_id:
            return Response(
                {"detail": "Only the author of the question can accept an answer."},
                status=status.HTTP_403_FORBIDDEN,
            )

        from apps.reputation.services import ACCEPTED_POINTS, award_reputation_capped, recompute_answer_rank_score

        # Toggle off if already accepted; otherwise clear any existing accepted answer first
        points_msg = ""
        if answer.is_accepted:
            answer.is_accepted = False
            answer.save(update_fields=["is_accepted", "updated_at"])
            if answer.user_id != request.user.user_id:
                award_reputation_capped(
                    user=answer.user,
                    points_change=-ACCEPTED_POINTS,
                    reason="ACCEPT_REVERSAL",
                    answer=answer,
                )
        else:
            prev_accepted = Answer.objects.select_related("user").filter(question=answer.question, is_accepted=True).first()
            if prev_accepted:
                prev_accepted.is_accepted = False
                prev_accepted.save(update_fields=["is_accepted", "updated_at"])
                if prev_accepted.user_id != request.user.user_id:
                    award_reputation_capped(
                        user=prev_accepted.user,
                        points_change=-ACCEPTED_POINTS,
                        reason="ACCEPT_REVERSAL",
                        answer=prev_accepted,
                    )
                    recompute_answer_rank_score(prev_accepted)

            answer.is_accepted = True
            answer.save(update_fields=["is_accepted", "updated_at"])
            if answer.user_id != request.user.user_id:
                awarded = award_reputation_capped(
                    user=answer.user,
                    points_change=ACCEPTED_POINTS,
                    reason="ACCEPTED",
                    answer=answer,
                )
                points_msg = f" (+{awarded} reputation)" if awarded else " (daily cap reached)"

                from apps.accounts.models import UserPreference
                from apps.community.models import NotificationType
                from apps.community.services import create_notification

                pref = UserPreference.objects.filter(user=answer.user).first()
                if pref is None or pref.alert_accepted_verified:
                    create_notification(
                        user=answer.user,
                        notification_type=NotificationType.ACCEPTED,
                        message=f"Your answer was accepted on: {answer.question.title}",
                        link_url=f"/questions/{answer.question_id}",
                    )

        recompute_answer_rank_score(answer)
        return Response(
            {
                "answer_id": answer.answer_id,
                "is_accepted": answer.is_accepted,
                "message": (
                    f"Accepted answer updated{points_msg}."
                    if answer.is_accepted
                    else "Accepted status removed."
                ),
            }
        )


class AnswerRevisionsView(APIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request, answer_id: int):
        revs = PostRevision.objects.filter(answer_id=answer_id).select_related("edited_by")
        return Response(PostRevisionSerializer(revs, many=True).data)
