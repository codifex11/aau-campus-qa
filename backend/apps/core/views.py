import logging

from django.core.cache import caches
from django.db import connection
from django.utils import timezone
from apps.accounts.auth import SignedTokenAuthentication
from apps.accounts.permissions import IsActiveAppUser
from rest_framework import generics, status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response

from .models import Course, Department, Tag
from .serializers import CourseSerializer, DepartmentSerializer, TagSerializer

logger = logging.getLogger(__name__)
_STATIC_CACHE_TTL = 300
_CACHE_HEADER = "public, max-age=300, stale-while-revalidate=600"


def _cached_list_response(cache_key: str, loader):
    store = caches["throttle"]
    data = store.get(cache_key)
    if data is None:
        data = loader()
        store.set(cache_key, data, timeout=_STATIC_CACHE_TTL)
    resp = Response(data)
    resp["Cache-Control"] = _CACHE_HEADER
    return resp


@api_view(["GET"])
@throttle_classes([])
def health_check(request):
    """Return API status, server time (Africa/Addis_Ababa), and PostgreSQL extension readiness."""
    db_status = "unavailable"
    extensions = []
    error_detail = None

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1;")
            cursor.execute(
                """
                SELECT extname
                FROM pg_extension
                WHERE extname IN ('vector', 'pg_trgm', 'pgcrypto')
                ORDER BY extname;
                """
            )
            extensions = [row[0] for row in cursor.fetchall()]
        db_status = "connected"
    except Exception as exc:
        error_detail = str(exc)
        logger.error("Health check DB error: %s", error_detail)

    payload = {
        "status": "ok" if db_status == "connected" else "degraded",
        "service": "aau-campus-qa-api",
        "timezone": str(timezone.get_current_timezone()),
        "server_time": timezone.localtime().isoformat(),
        "database": {
            "status": db_status,
            "extensions": extensions,
        },
    }
    if error_detail:
        payload["database"]["error"] = error_detail

    http_status = status.HTTP_200_OK if db_status == "connected" else status.HTTP_503_SERVICE_UNAVAILABLE
    return Response(payload, status=http_status)


class DepartmentListView(generics.ListAPIView):
    """List active AAU departments (pilot: School of Information Science)."""

    queryset = Department.objects.filter(is_active=True)
    serializer_class = DepartmentSerializer
    pagination_class = None

    def list(self, request, *args, **kwargs):
        return _cached_list_response(
            "ref:departments",
            lambda: self.get_serializer(self.get_queryset(), many=True).data,
        )


class CourseListView(generics.ListAPIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]
    """List courses, optionally filtered by ?department=IS."""

    serializer_class = CourseSerializer
    pagination_class = None

    def get_queryset(self):
        qs = Course.objects.select_related("department").all()
        dept_code = self.request.query_params.get("department")
        if dept_code:
            qs = qs.filter(department__department_code__iexact=dept_code.strip())
        return qs

    def list(self, request, *args, **kwargs):
        dept = (request.query_params.get("department") or "all").strip().lower()
        return _cached_list_response(
            f"ref:courses:{dept}",
            lambda: self.get_serializer(self.get_queryset(), many=True).data,
        )


class TagListView(generics.ListAPIView):
    authentication_classes = [SignedTokenAuthentication]
    permission_classes = [IsActiveAppUser]
    """List procedure and academic topic tags."""

    queryset = Tag.objects.all()
    serializer_class = TagSerializer
    pagination_class = None

    def list(self, request, *args, **kwargs):
        return _cached_list_response(
            "ref:tags",
            lambda: self.get_serializer(self.get_queryset(), many=True).data,
        )
