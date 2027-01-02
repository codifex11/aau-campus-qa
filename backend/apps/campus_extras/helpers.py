"""Helpers for Phase 8 modules: uploads, reminder dispatch, cycle guard, and planner computation."""
import uuid
from collections import defaultdict, deque
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.utils import timezone
from rest_framework import serializers

from apps.community.models import DeliveryStatus, NotificationType
from apps.community.services import create_notification
from apps.core.models import Course

from .models import PlanStatus, Reminder, ReminderChannel, SemesterPlan

ALLOWED_RESOURCE_TYPES = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "text/plain": ".txt",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
}
ALLOWED_RESOURCE_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".txt", ".docx", ".pptx"}
MAX_RESOURCE_BYTES = 5 * 1024 * 1024  # 5 MB


def validate_and_save_resource(uploaded_file) -> str:
    """Validate uploaded course resource (<=5 MB, safe academic formats) and save under MEDIA_ROOT/resources/."""
    content_type = (getattr(uploaded_file, "content_type", "") or "").lower()
    orig_name = (getattr(uploaded_file, "name", "") or "").lower()
    ext = Path(orig_name).suffix

    if content_type in ALLOWED_RESOURCE_TYPES:
        save_ext = ALLOWED_RESOURCE_TYPES[content_type]
    elif ext in ALLOWED_RESOURCE_EXTS and content_type in ("application/octet-stream", ""):
        save_ext = ".jpg" if ext == ".jpeg" else ext
    else:
        raise serializers.ValidationError(
            "Allowed formats: PDF, PNG, JPEG, WebP, DOCX, PPTX, or TXT."
        )

    if uploaded_file.size > MAX_RESOURCE_BYTES:
        raise serializers.ValidationError("Resource file must be 5 MB or smaller.")
    if uploaded_file.size == 0:
        raise serializers.ValidationError("Uploaded file is empty.")

    filename = f"{uuid.uuid4().hex}{save_ext}"
    from apps.core.storage import save_media_file

    save_media_file("resources", filename, uploaded_file, content_type or "application/octet-stream")
    return f"{settings.MEDIA_URL.rstrip('/')}/resources/{filename}"


def get_prerequisite_edges(curriculum_version: str = "", department_code: str = "") -> list[dict]:
    """Query composite-PK course_prerequisite rows safely with parameterized SQL."""
    clauses = []
    params: list = []
    if curriculum_version:
        clauses.append("cp.curriculum_version = %s")
        params.append(curriculum_version.strip())
    if department_code:
        clauses.append("UPPER(d.department_code) = UPPER(%s)")
        params.append(department_code.strip())
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with connection.cursor() as cur:
        cur.execute(
            f"""
            SELECT cp.course_id, c1.course_code, cp.prerequisite_id, c2.course_code, cp.curriculum_version
            FROM course_prerequisite cp
            JOIN course c1 ON c1.course_id = cp.course_id
            JOIN course c2 ON c2.course_id = cp.prerequisite_id
            JOIN department d ON d.department_id = c1.department_id
            {where_sql}
            ORDER BY cp.curriculum_version DESC, c1.course_code, c2.course_code;
            """,
            params,
        )
        return [
            {
                "course_id": r[0],
                "course_code": r[1],
                "prerequisite_id": r[2],
                "prerequisite_code": r[3],
                "curriculum_version": r[4],
            }
            for r in cur.fetchall()
        ]


def would_create_prerequisite_cycle(course_id: int, prerequisite_id: int, curriculum_version: str) -> bool:
    """Return True if adding course_id -> depends on prerequisite_id forms a cycle."""
    if course_id == prerequisite_id:
        return True
    edges = get_prerequisite_edges(curriculum_version=curriculum_version)
    adj: dict[int, list[int]] = defaultdict(list)
    for e in edges:
        adj[e["course_id"]].append(e["prerequisite_id"])

    # If prerequisite_id already depends (directly or transitively) on course_id, adding course_id -> prerequisite_id loops
    visited: set[int] = set()
    queue = deque([prerequisite_id])
    while queue:
        node = queue.popleft()
        if node == course_id:
            return True
        if node in visited:
            continue
        visited.add(node)
        for nxt in adj.get(node, []):
            queue.append(nxt)
    return False


def build_planner_payload(user=None, department_code: str = "", curriculum_version: str = "2026") -> dict:
    """Build prerequisite DAG tiers + user eligibility/progress status (FR-38)."""
    courses_qs = Course.objects.select_related("department").all()
    if department_code:
        courses_qs = courses_qs.filter(department__department_code__iexact=department_code.strip())
    courses = list(courses_qs.order_by("course_code"))
    course_map = {c.course_id: c for c in courses}

    edges = get_prerequisite_edges(curriculum_version=curriculum_version, department_code=department_code)
    prereqs_for: dict[int, list[int]] = defaultdict(list)
    unlocks_for: dict[int, list[int]] = defaultdict(list)
    for e in edges:
        if e["course_id"] in course_map:
            prereqs_for[e["course_id"]].append(e["prerequisite_id"])
        if e["prerequisite_id"] in course_map:
            unlocks_for[e["prerequisite_id"]].append(e["course_id"])

    def get_transitive_dependents(start_cid: int) -> list[str]:
        """FR-38: Courses affected (directly or transitively) if start_cid is dropped."""
        seen: set[int] = set()
        queue = deque(unlocks_for.get(start_cid, []))
        result: list[str] = []
        while queue:
            nxt = queue.popleft()
            if nxt in seen or nxt == start_cid:
                continue
            seen.add(nxt)
            if nxt in course_map:
                result.append(course_map[nxt].course_code)
            for dep in unlocks_for.get(nxt, []):
                queue.append(dep)
        return sorted(result)

    # Compute depth tier via memoized DFS (bounded to avoid any surprise loops)
    depth_cache: dict[int, int] = {}

    def get_depth(cid: int, seen: set[int]) -> int:
        if cid in depth_cache:
            return depth_cache[cid]
        if cid in seen:
            return 0
        ps = prereqs_for.get(cid, [])
        if not ps:
            depth_cache[cid] = 0
            return 0
        d = 1 + max(get_depth(pid, seen | {cid}) for pid in ps)
        depth_cache[cid] = d
        return d

    plan_status_map: dict[int, str] = {}
    if user and getattr(user, "is_authenticated", False):
        plan_status_map = {
            sp.course_id: sp.plan_status
            for sp in SemesterPlan.objects.filter(user=user)
        }

    completed_ids = {cid for cid, st in plan_status_map.items() if st == PlanStatus.COMPLETED}

    nodes = []
    for c in courses:
        p_ids = prereqs_for.get(c.course_id, [])
        p_codes = [course_map[pid].course_code if pid in course_map else f"#{pid}" for pid in p_ids]
        missing_codes = [
            course_map[pid].course_code if pid in course_map else f"#{pid}"
            for pid in p_ids
            if pid not in completed_ids
        ]
        user_st = plan_status_map.get(c.course_id)
        if user_st == PlanStatus.COMPLETED:
            eligibility = "COMPLETED"
        elif not missing_codes:
            eligibility = "ELIGIBLE"
        else:
            eligibility = "BLOCKED"

        affected_all = get_transitive_dependents(c.course_id)
        affected_planned = [
            code
            for code in affected_all
            if any(
                mc.course_code == code and plan_status_map.get(mc.course_id) in (PlanStatus.PLANNED, PlanStatus.COMPLETED)
                for mc in courses
            )
        ]

        nodes.append(
            {
                "course_id": c.course_id,
                "course_code": c.course_code,
                "course_name": c.course_name,
                "department_code": c.department.department_code,
                "tier": get_depth(c.course_id, set()),
                "prerequisites": p_codes,
                "prerequisite_ids": p_ids,
                "missing_prerequisites": missing_codes,
                "dependents": affected_all,
                "affected_if_dropped": affected_planned,
                "plan_status": user_st,
                "eligibility": eligibility,
            }
        )

    nodes.sort(key=lambda n: (n["tier"], n["course_code"]))

    with connection.cursor() as cur:
        cur.execute("SELECT DISTINCT curriculum_version FROM course_prerequisite ORDER BY curriculum_version DESC;")
        versions = [r[0] for r in cur.fetchall()]
    if curriculum_version and curriculum_version not in versions:
        versions.insert(0, curriculum_version)

    return {
        "curriculum_version": curriculum_version,
        "available_versions": versions or ["2026"],
        "courses": nodes,
        "edges": edges,
        "summary": {
            "total_courses": len(nodes),
            "completed_count": sum(1 for n in nodes if n["plan_status"] == PlanStatus.COMPLETED),
            "planned_count": sum(1 for n in nodes if n["plan_status"] == PlanStatus.PLANNED),
            "eligible_count": sum(1 for n in nodes if n["eligibility"] == "ELIGIBLE"),
            "blocked_count": sum(1 for n in nodes if n["eligibility"] == "BLOCKED"),
        },
    }


def dispatch_due_reminders() -> dict:
    """Dispatch all PENDING reminders whose scheduled_for <= now() (FR-37)."""
    now = timezone.now()
    due = list(
        Reminder.objects.filter(
            status=DeliveryStatus.PENDING,
            scheduled_for__lte=now,
        ).select_related("deadline", "user")[:200]
    )
    sent = 0
    failed = 0
    for rem in due:
        rem.attempts += 1
        try:
            due_local = timezone.localtime(rem.deadline.due_at).strftime("%Y-%m-%d %H:%M")
            notif = create_notification(
                user=rem.user,
                notification_type=NotificationType.REMINDER,
                message=f"Reminder: {rem.deadline.title} is due {due_local}",
                link_url="/deadlines",
                send_telegram=(rem.channel == ReminderChannel.TELEGRAM),
            )
            rem.sent_at = timezone.now()
            if rem.channel == ReminderChannel.TELEGRAM:
                # Check whether telegram delivery succeeded or fell back to in-app
                tg = getattr(notif, "telegram_delivery", None)
                if tg is not None and tg.status == DeliveryStatus.FAILED:
                    rem.status = DeliveryStatus.FAILED
                    failed += 1
                else:
                    rem.status = DeliveryStatus.SENT
                    sent += 1
            else:
                rem.status = DeliveryStatus.SENT
                sent += 1
        except Exception:
            rem.status = DeliveryStatus.FAILED
            failed += 1
        rem.save(update_fields=["status", "attempts", "sent_at"])

    return {"processed": len(due), "sent": sent, "failed": failed}
