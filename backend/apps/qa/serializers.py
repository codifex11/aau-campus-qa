from rest_framework import serializers

from apps.accounts.models import UserRole
from apps.core.models import Course, Department, Tag

from .helpers import sanitize_markdown_text
from .models import Answer, PostRevision, Question, SemesterType


def _can_see_anonymous_author(request, question: Question) -> bool:
    user = getattr(request, "user", None)
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if user.role == UserRole.SYSTEM_ADMIN:
        return True
    if user.role == UserRole.DEPT_ADMIN and user.department_id == question.department_id:
        return True
    return False


def _author_summary(user_obj, anonymous: bool = False, reveal_to_mod: bool = False) -> dict:
    if anonymous and not reveal_to_mod:
        return {
            "user_id": None,
            "full_name": "Anonymous Student",
            "role": "STUDENT",
            "reputation_points": None,
            "is_anonymous_masked": True,
        }
    return {
        "user_id": user_obj.user_id,
        "full_name": user_obj.full_name,
        "role": user_obj.role,
        "reputation_points": user_obj.reputation_points,
        "is_anonymous_masked": False,
        "revealed_to_moderator": bool(anonymous and reveal_to_mod),
    }


class PostRevisionSerializer(serializers.ModelSerializer):
    edited_by_name = serializers.CharField(source="edited_by.full_name", read_only=True)

    class Meta:
        model = PostRevision
        fields = [
            "revision_id",
            "body_markdown",
            "edit_summary",
            "edited_by_name",
            "created_at",
        ]


class AnswerSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()
    is_owner = serializers.SerializerMethodField()
    revision_count = serializers.SerializerMethodField()
    up_count = serializers.SerializerMethodField()
    down_count = serializers.SerializerMethodField()
    vote_score = serializers.SerializerMethodField()
    my_vote = serializers.SerializerMethodField()
    verification = serializers.SerializerMethodField()

    class Meta:
        model = Answer
        fields = [
            "answer_id",
            "question_id",
            "body_markdown",
            "attachment_url",
            "academic_year",
            "semester",
            "is_accepted",
            "rank_score",
            "date_posted",
            "updated_at",
            "author",
            "is_owner",
            "revision_count",
            "up_count",
            "down_count",
            "vote_score",
            "my_vote",
            "verification",
        ]

    def _vote_stats(self, obj: Answer) -> dict:
        cache_map = self.context.setdefault("_vote_cache", {})
        if obj.answer_id not in cache_map:
            from apps.reputation.models import Vote, VoteType

            up = Vote.objects.filter(answer_id=obj.answer_id, vote_type=VoteType.UP, is_counted=True).count()
            down = Vote.objects.filter(answer_id=obj.answer_id, vote_type=VoteType.DOWN, is_counted=True).count()
            my_vote = None
            req = self.context.get("request")
            user = getattr(req, "user", None)
            if user and getattr(user, "is_authenticated", False):
                mv = Vote.objects.filter(answer_id=obj.answer_id, user_id=user.user_id).values_list("vote_type", flat=True).first()
                my_vote = mv
            cache_map[obj.answer_id] = {"up": up, "down": down, "my_vote": my_vote}
        return cache_map[obj.answer_id]

    def get_author(self, obj: Answer):
        return _author_summary(obj.user)

    def get_is_owner(self, obj: Answer) -> bool:
        req = self.context.get("request")
        user = getattr(req, "user", None)
        return bool(user and getattr(user, "is_authenticated", False) and user.user_id == obj.user_id)

    def get_revision_count(self, obj: Answer) -> int:
        return getattr(obj, "revision_count", 0)

    def get_up_count(self, obj: Answer) -> int:
        return self._vote_stats(obj)["up"]

    def get_down_count(self, obj: Answer) -> int:
        return self._vote_stats(obj)["down"]

    def get_vote_score(self, obj: Answer) -> int:
        s = self._vote_stats(obj)
        return s["up"] - s["down"]

    def get_my_vote(self, obj: Answer):
        return self._vote_stats(obj)["my_vote"]

    def get_verification(self, obj: Answer):
        ver_cache = self.context.get("_verification_cache")
        if ver_cache is not None:
            return ver_cache.get(obj.answer_id)
        from apps.reputation.services import get_latest_verification_payload

        return get_latest_verification_payload(obj.answer_id)


class QuestionListSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()
    department_code = serializers.CharField(source="department.department_code", read_only=True)
    department_name = serializers.CharField(source="department.department_name", read_only=True)
    course_code = serializers.CharField(source="course.course_code", read_only=True, default=None)
    course_name = serializers.CharField(source="course.course_name", read_only=True, default=None)
    tags = serializers.SerializerMethodField()
    answer_count = serializers.IntegerField(read_only=True, default=0)
    has_accepted = serializers.BooleanField(read_only=True, default=False)
    has_verified = serializers.BooleanField(read_only=True, default=False)

    class Meta:
        model = Question
        fields = [
            "question_id",
            "title",
            "body_markdown",
            "attachment_url",
            "is_anonymous",
            "status",
            "date_posted",
            "updated_at",
            "department_id",
            "department_code",
            "department_name",
            "course_id",
            "course_code",
            "course_name",
            "tags",
            "author",
            "answer_count",
            "has_accepted",
            "has_verified",
        ]

    def get_author(self, obj: Question):
        req = self.context.get("request")
        reveal = _can_see_anonymous_author(req, obj)
        return _author_summary(obj.user, anonymous=obj.is_anonymous, reveal_to_mod=reveal)

    def get_tags(self, obj: Question):
        return [t.tag_name for t in obj.tags.all()]


class QuestionDetailSerializer(QuestionListSerializer):
    is_owner = serializers.SerializerMethodField()
    is_following = serializers.SerializerMethodField()
    answers = serializers.SerializerMethodField()

    class Meta(QuestionListSerializer.Meta):
        fields = QuestionListSerializer.Meta.fields + ["is_owner", "is_following", "answers"]

    def get_is_owner(self, obj: Question) -> bool:
        req = self.context.get("request")
        user = getattr(req, "user", None)
        return bool(user and getattr(user, "is_authenticated", False) and user.user_id == obj.user_id)

    def get_is_following(self, obj: Question) -> bool:
        return bool(self.context.get("is_following", False))

    def get_answers(self, obj: Question):
        from django.db import connection
        from django.db.models import Count
        from django.utils import timezone
        from apps.reputation.models import VerificationStatus, Vote, VoteType

        qs = list(obj.answers.select_related("user").annotate(revision_count=Count("revisions")).all())
        answer_ids = [a.answer_id for a in qs]

        vote_cache: dict[int, dict] = {aid: {"up": 0, "down": 0, "my_vote": None} for aid in answer_ids}
        ver_cache: dict[int, dict | None] = {aid: None for aid in answer_ids}

        if answer_ids:
            # Batch-load vote counts in a single aggregation query (eliminates N+1)
            for row in (
                Vote.objects.filter(answer_id__in=answer_ids, is_counted=True)
                .values("answer_id", "vote_type")
                .annotate(cnt=Count("vote_id"))
            ):
                bucket = vote_cache[row["answer_id"]]
                if row["vote_type"] == VoteType.UP:
                    bucket["up"] = row["cnt"]
                elif row["vote_type"] == VoteType.DOWN:
                    bucket["down"] = row["cnt"]

            req = self.context.get("request")
            user = getattr(req, "user", None)
            if user and getattr(user, "is_authenticated", False):
                for aid, vtype in Vote.objects.filter(
                    answer_id__in=answer_ids, user_id=user.user_id
                ).values_list("answer_id", "vote_type"):
                    vote_cache[aid]["my_vote"] = vtype

            # Batch-load latest verification per answer via DISTINCT ON (eliminates N+1)
            today = timezone.localdate()
            with connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT DISTINCT ON (v.answer_id)
                        v.answer_id, v.verification_id, v.status::text, v.verification_date,
                        v.review_due_date, v.notes, u.full_name, u.role::text
                    FROM verification v
                    JOIN app_user u ON u.user_id = v.verifier_id
                    WHERE v.answer_id = ANY(%s)
                    ORDER BY v.answer_id, v.verification_date DESC;
                    """,
                    [answer_ids],
                )
                for aid, vid, vstatus, vdate, rdue, vnotes, vname, vrole in cur.fetchall():
                    effective_status = vstatus
                    is_overdue = False
                    if vstatus == VerificationStatus.VERIFIED and rdue and today > rdue:
                        effective_status = VerificationStatus.EXPIRED
                        is_overdue = True
                    ver_cache[aid] = {
                        "verification_id": vid,
                        "status": effective_status,
                        "recorded_status": vstatus,
                        "is_overdue": is_overdue,
                        "verification_date": vdate.isoformat(),
                        "review_due_date": rdue.isoformat() if rdue else None,
                        "notes": vnotes,
                        "verifier_name": vname,
                        "verifier_role": vrole,
                    }

        ctx = {**self.context, "_vote_cache": vote_cache, "_verification_cache": ver_cache}
        serialized = AnswerSerializer(qs, many=True, context=ctx).data

        # FR-13 / RPT-01: Pin accepted & verified answers above ordinary ranked answers
        def sort_key(item: dict):
            v = item.get("verification")
            is_verified = bool(v and v.get("status") == "VERIFIED")
            is_pinned = bool(item.get("is_accepted") or is_verified)
            return (
                0 if is_pinned else 1,
                0 if item.get("is_accepted") else 1,
                0 if is_verified else 1,
                -float(item.get("rank_score") or 0),
                item.get("date_posted", ""),
            )

        serialized.sort(key=sort_key)
        return serialized


class QuestionCreateSerializer(serializers.Serializer):
    title = serializers.CharField(min_length=10, max_length=150)
    body_markdown = serializers.CharField(required=False, allow_blank=True, default="", max_length=5000)
    department_id = serializers.IntegerField()
    course_id = serializers.IntegerField(required=False, allow_null=True)
    tags = serializers.ListField(
        child=serializers.CharField(max_length=50),
        required=False,
        default=list,
        max_length=5,
    )
    is_anonymous = serializers.BooleanField(default=False)

    def validate_title(self, value: str) -> str:
        title = value.strip()
        if len(title) < 10:
            raise serializers.ValidationError("Question title must be at least 10 characters.")
        return title

    def validate_body_markdown(self, value: str) -> str:
        if not value or not value.strip():
            return ""
        cleaned = sanitize_markdown_text(value)
        if len(cleaned) > 5000:
            raise serializers.ValidationError("Question body cannot exceed 5,000 characters.")
        return cleaned

    def validate_department_id(self, value: int) -> int:
        if not Department.objects.filter(department_id=value, is_active=True).exists():
            raise serializers.ValidationError("Selected department is not active.")
        return value

    def validate_course_id(self, value: int | None):
        if value is not None and not Course.objects.filter(course_id=value).exists():
            raise serializers.ValidationError("Selected course does not exist.")
        return value

    def validate(self, attrs):
        tags = [t.strip().lstrip("#") for t in attrs.get("tags", []) if t.strip()]
        if len(tags) > 5:
            raise serializers.ValidationError({"tags": "You can attach at most 5 procedure tags."})
        attrs["tags"] = list(dict.fromkeys(tags))
        if not attrs.get("course_id") and not attrs["tags"]:
            raise serializers.ValidationError(
                {"tags": "Select a course code or at least 1 procedure tag (e.g., #AddDrop, #Registration)."}
            )
        return attrs


class QuestionEditSerializer(serializers.Serializer):
    title = serializers.CharField(min_length=10, max_length=150, required=False)
    body_markdown = serializers.CharField(required=False, allow_blank=True, default="", max_length=5000)
    edit_summary = serializers.CharField(min_length=3, max_length=200)

    def validate_body_markdown(self, value: str) -> str:
        if not value or not value.strip():
            return ""
        return sanitize_markdown_text(value)


class AnswerCreateSerializer(serializers.Serializer):
    body_markdown = serializers.CharField(min_length=15, max_length=8000)
    academic_year = serializers.CharField(max_length=9, required=False, allow_blank=True, default="2026/2027")
    semester = serializers.ChoiceField(
        choices=SemesterType.choices, required=False, allow_blank=True, default=SemesterType.I
    )

    def validate_body_markdown(self, value: str) -> str:
        cleaned = sanitize_markdown_text(value)
        if len(cleaned) < 15:
            raise serializers.ValidationError("Answer must be at least 15 characters long.")
        if len(cleaned) > 8000:
            raise serializers.ValidationError("Answer cannot exceed 8,000 characters.")
        return cleaned


class AnswerEditSerializer(serializers.Serializer):
    body_markdown = serializers.CharField(min_length=15, max_length=8000)
    edit_summary = serializers.CharField(min_length=3, max_length=200)

    def validate_body_markdown(self, value: str) -> str:
        cleaned = sanitize_markdown_text(value)
        if len(cleaned) < 15:
            raise serializers.ValidationError("Answer must be at least 15 characters long.")
        return cleaned
