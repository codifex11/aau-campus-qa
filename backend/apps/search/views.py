from django.db.models import Count, Exists, OuterRef
from apps.accounts.permissions import IsActiveAppUser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.auth import SignedTokenAuthentication
from apps.qa.models import Answer, Question
from apps.qa.serializers import QuestionListSerializer
from apps.reputation.models import Verification, VerificationStatus

from .service import find_similar_questions, is_semantic_available, search_questions_ranked


class BilingualSearchView(APIView):
    """GET /api/v1/search/?q=...&department=...&course=...&tag=...&status=... (FR-15, FR-16, FRM-05)."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request):
        q = (request.query_params.get("q") or "").strip()
        dept = (request.query_params.get("department") or "").strip()
        course = (request.query_params.get("course") or "").strip()
        tag = (request.query_params.get("tag") or "").strip()
        status_filter = (request.query_params.get("status") or "all").strip()

        raw_limit = request.query_params.get("limit") or ""
        limit = min(max(int(raw_limit), 1), 100) if raw_limit.isdecimal() else 25

        search_res = search_questions_ranked(
            query=q,
            department_code=dept,
            course_code=course,
            tag_name=tag,
            status_filter=status_filter,
            limit=limit + 1,
        )
        has_more = len(search_res["ids"]) > limit
        ids = search_res["ids"][:limit]
        if not ids:
            return Response(
                {
                    "count": 0,
                    "mode": search_res["mode"],
                    "semantic_enabled": is_semantic_available(),
                    "normalized_query": search_res["normalized_query"],
                    "latency_ms": search_res["latency_ms"],
                    "results": [],
                }
            )

        accepted_sub = Answer.objects.filter(question_id=OuterRef("pk"), is_accepted=True)
        objs = (
            Question.objects.filter(question_id__in=ids)
            .select_related("user", "department", "course")
            .prefetch_related("tags")
            .annotate(
                answer_count=Count("answers"),
                has_accepted=Exists(accepted_sub),
                has_verified=Exists(Verification.objects.filter(answer__question_id=OuterRef("pk"), status=VerificationStatus.VERIFIED)),
            )
        )
        obj_map = {obj.question_id: obj for obj in objs}
        ordered = [obj_map[qid] for qid in ids if qid in obj_map]

        serialized = QuestionListSerializer(ordered, many=True, context={"request": request}).data
        for item in serialized:
            item["search_score"] = search_res["scores"].get(item["question_id"], 0.0)

        return Response(
            {
                "count": len(serialized),
                "has_more": has_more and limit < 100,
                "mode": search_res["mode"],
                "semantic_enabled": is_semantic_available(),
                "normalized_query": search_res["normalized_query"],
                "latency_ms": search_res["latency_ms"],
                "results": serialized,
            }
        )


class SimilarQuestionsView(APIView):
    """GET /api/v1/search/similar/?title=... (FR-17, FRM-03 real-time top 3 suggestions)."""

    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]

    def get(self, request):
        title = (request.query_params.get("title") or "").strip()
        exclude_raw = request.query_params.get("exclude_id")
        exclude_id = int(exclude_raw) if exclude_raw and exclude_raw.isdigit() else None
        payload = find_similar_questions(title=title, limit=3, exclude_id=exclude_id)
        return Response(payload)
