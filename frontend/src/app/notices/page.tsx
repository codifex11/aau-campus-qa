"use client";

import { useCallback, useEffect, useState } from "react";

import { MarkdownBlock } from "@/components/MarkdownBlock";
import { SiteHeader } from "@/components/SiteHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface Department {
  department_id: number;
  department_code: string;
  department_name: string;
}

interface Course {
  course_id: number;
  course_code: string;
  course_name: string;
  department_code: string;
}

interface NoticeItem {
  notice_id: number;
  notice_type: "NOTICE" | "PROCEDURE_GUIDE";
  title: string;
  content: string;
  scope_type: "DEPARTMENT" | "COURSE";
  department_code: string | null;
  department_name: string | null;
  course_code: string | null;
  course_name: string | null;
  is_pinned: boolean;
  send_telegram: boolean;
  expires_at: string;
  review_due_date: string | null;
  created_by_name: string;
  created_by_role: string;
  created_at: string;
  is_expired: boolean;
}

export default function NoticesPage() {
  const { user, locale } = useAuth();
  const isAm = locale === "am";
  const canPublish = Boolean(
    user && (user.role === "INSTRUCTOR" || user.role === "DEPT_ADMIN" || user.role === "SYSTEM_ADMIN")
  );

  const [notices, setNotices] = useState<NoticeItem[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [courses, setCourses] = useState<Course[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [includeExpired, setIncludeExpired] = useState(false);
  const [busy, setBusy] = useState(false);

  // FRM-06 state
  const [noticeType, setNoticeType] = useState<"NOTICE" | "PROCEDURE_GUIDE">("NOTICE");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [scopeType, setScopeType] = useState<"DEPARTMENT" | "COURSE">("DEPARTMENT");
  const [departmentId, setDepartmentId] = useState("");
  const [courseId, setCourseId] = useState("");
  const [isPinned, setIsPinned] = useState(true);
  const [sendTelegram, setSendTelegram] = useState(false);
  const [expiresAt, setExpiresAt] = useState("");
  const [reviewDueDate, setReviewDueDate] = useState("");

  const loadNotices = useCallback(async () => {
    setLoading(true);
    try {
      const qs = includeExpired && canPublish ? "?include_expired=1" : "";
      const data = await apiRequest<NoticeItem[]>(`/notices/${qs}`);
      setNotices(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load notices.");
    } finally {
      setLoading(false);
    }
  }, [includeExpired, canPublish]);

  useEffect(() => {
    void loadNotices();
  }, [loadNotices]);

  useEffect(() => {
    if (!canPublish) return;
    apiRequest<Department[]>("/departments/")
      .then((d) => {
        setDepartments(d);
        if (d.length > 0 && !departmentId) setDepartmentId(String(d[0].department_id));
      })
      .catch(() => {});
    apiRequest<Course[]>("/courses/")
      .then((c) => {
        setCourses(c);
        if (c.length > 0 && !courseId) setCourseId(String(c[0].course_id));
      })
      .catch(() => {});
  }, [canPublish, departmentId, courseId]);

  const handlePublish = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setBusy(true);
    try {
      const payload = {
        notice_type: noticeType,
        title,
        content,
        scope_type: scopeType,
        department_id: scopeType === "DEPARTMENT" ? Number(departmentId) : null,
        course_id: scopeType === "COURSE" ? Number(courseId) : null,
        is_pinned: isPinned,
        send_telegram: sendTelegram,
        broadcast_notifications: true,
        expires_at: expiresAt,
        review_due_date: reviewDueDate || null,
      };
      const created = await apiRequest<NoticeItem & { notified_count?: number }>("/notices/", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setTitle("");
      setContent("");
      setExpiresAt("");
      setReviewDueDate("");
      setShowForm(false);
      setSuccess(
        isAm
          ? `ማስታወቂያው ታትሟል (${created.notified_count ?? 0} ተጠቃሚዎች ተነግሯቸዋል)።`
          : `Notice published (${created.notified_count ?? 0} users notified).`
      );
      await loadNotices();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not publish notice.");
    } finally {
      setBusy(false);
    }
  };

  const togglePin = async (item: NoticeItem) => {
    setError(null);
    try {
      await apiRequest(`/notices/${item.notice_id}/`, {
        method: "PATCH",
        body: JSON.stringify({ is_pinned: !item.is_pinned }),
      });
      await loadNotices();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update notice.");
    }
  };

  const handleDelete = async (noticeId: number) => {
    setError(null);
    try {
      await apiRequest(`/notices/${noticeId}/`, { method: "DELETE" });
      setSuccess(isAm ? "ማስታወቂያው ተሰርዟል።" : "Notice deleted.");
      await loadNotices();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete notice.");
    }
  };

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        <div className="container" style={{ maxInlineSize: 920 }}>
          <div className="meta-row" style={{ justifyContent: "space-between", marginBlockEnd: "1rem" }}>
            <div>
              <h1 className="page-title" style={{ marginBlockEnd: 6 }}>
                {isAm ? "ይፋዊ ማስታወቂያዎች እና መመሪያዎች" : "Official Notices & Procedure Guides"}
              </h1>
              <p className="field-hint">
                {isAm
                  ? "በትምህርት ክፍሉ እና በመምህራን የታተሙ የተረጋገጡ ማስታወቂያዎች።"
                  : "Pinned announcements and up-to-date procedural guides from AAU staff."}
              </p>
            </div>
            {canPublish && (
              <div className="table-actions">
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setIncludeExpired((v) => !v)}
                >
                  {includeExpired ? "Hide expired" : "Show expired"}
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => setShowForm((v) => !v)}
                >
                  {showForm ? (isAm ? "ዝጋ" : "Close form") : isAm ? "አዲስ ማስታወቂያ" : "Publish notice"}
                </button>
              </div>
            )}
          </div>

          {error && (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          )}
          {success && (
            <div className="alert alert-success" role="status">
              {success}
            </div>
          )}

          {canPublish && showForm && (
            <form className="thread-section" onSubmit={handlePublish} style={{ marginBlockEnd: "1.5rem" }}>
              <h2 className="feature-card-title" style={{ marginBlockStart: 0 }}>
                {isAm ? "አዲስ ይፋዊ ማስታወቂያ አትም" : "Publish Official Notice"}
              </h2>
              <div className="inline-grid-2">
                <div className="field-group">
                  <label className="field-label" htmlFor="notice-type">
                    {isAm ? "ዓይነት" : "Type"}
                  </label>
                  <select
                    id="notice-type"
                    className="select-input"
                    value={noticeType}
                    onChange={(e) => setNoticeType(e.target.value as "NOTICE" | "PROCEDURE_GUIDE")}
                  >
                    <option value="NOTICE">Official Notice</option>
                    <option value="PROCEDURE_GUIDE">Procedure Guide</option>
                  </select>
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="notice-scope">
                    {isAm ? "ወሰን" : "Scope"}
                  </label>
                  <select
                    id="notice-scope"
                    className="select-input"
                    value={scopeType}
                    onChange={(e) => setScopeType(e.target.value as "DEPARTMENT" | "COURSE")}
                  >
                    <option value="DEPARTMENT">Department</option>
                    <option value="COURSE">Course</option>
                  </select>
                </div>
              </div>

              {scopeType === "DEPARTMENT" ? (
                <div className="field-group">
                  <label className="field-label" htmlFor="notice-dept">
                    {isAm ? "ትምህርት ክፍል" : "Department *"}
                  </label>
                  <select
                    id="notice-dept"
                    className="select-input"
                    required
                    value={departmentId}
                    onChange={(e) => setDepartmentId(e.target.value)}
                  >
                    {departments.map((d) => (
                      <option key={d.department_id} value={d.department_id}>
                        {d.department_code} - {d.department_name}
                      </option>
                    ))}
                  </select>
                </div>
              ) : (
                <div className="field-group">
                  <label className="field-label" htmlFor="notice-course">
                    {isAm ? "ኮርስ" : "Course *"}
                  </label>
                  <select
                    id="notice-course"
                    className="select-input"
                    required
                    value={courseId}
                    onChange={(e) => setCourseId(e.target.value)}
                  >
                    {courses.map((c) => (
                      <option key={c.course_id} value={c.course_id}>
                        {c.course_code} - {c.course_name}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div className="field-group">
                <label className="field-label" htmlFor="notice-title">
                  {isAm ? "ርዕስ *" : "Title *"}
                </label>
                <input
                  id="notice-title"
                  type="text"
                  className="text-input"
                  required
                  minLength={5}
                  maxLength={120}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="notice-content">
                  {isAm ? "ይዘት (Markdown ይደገፋል) *" : "Content (Markdown supported) *"}
                </label>
                <textarea
                  id="notice-content"
                  className="textarea-input"
                  required
                  minLength={10}
                  maxLength={3000}
                  value={content}
                  onChange={(e) => setContent(e.target.value)}
                />
              </div>

              <div className="inline-grid-2">
                <div className="field-group">
                  <label className="field-label" htmlFor="notice-expires">
                    {isAm ? "የማብቂያ ቀን *" : "Expires at (future date) *"}
                  </label>
                  <input
                    id="notice-expires"
                    type="date"
                    className="text-input"
                    required
                    value={expiresAt}
                    onChange={(e) => setExpiresAt(e.target.value)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="notice-review">
                    {isAm ? "የግምገማ ቀን (አማራጭ)" : "Review due date (optional)"}
                  </label>
                  <input
                    id="notice-review"
                    type="date"
                    className="text-input"
                    value={reviewDueDate}
                    onChange={(e) => setReviewDueDate(e.target.value)}
                  />
                </div>
              </div>

              <div className="meta-row" style={{ marginBlockEnd: "1rem", gap: "1.25rem" }}>
                <label style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <input type="checkbox" checked={isPinned} onChange={(e) => setIsPinned(e.target.checked)} />
                  <span>{isAm ? "በላይኛው ላይ ስካ" : "Pin to top"}</span>
                </label>
                <label style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={sendTelegram}
                    onChange={(e) => setSendTelegram(e.target.checked)}
                  />
                  <span>{isAm ? "በቴሌግራምም ላክ (ከተዋቀረ)" : "Also send via Telegram (if configured)"}</span>
                </label>
              </div>

              <button type="submit" className="btn btn-primary" disabled={busy}>
                {busy ? (isAm ? "በመላክ ላይ…" : "Publishing…") : isAm ? "አትም" : "Publish notice"}
              </button>
            </form>
          )}

          {loading ? (
            <div className="alert alert-info">{isAm ? "በመጫን ላይ…" : "Loading notices…"}</div>
          ) : notices.length === 0 ? (
            <div className="alert alert-info">
              {isAm ? "በአሁኑ ጊዜ ምንም ንቁ ማስታወቂያ የለም።" : "No active official notices at the moment."}
            </div>
          ) : (
            notices.map((n) => (
              <article key={n.notice_id} className="thread-section" style={{ marginBlockEnd: "1rem" }}>
                <div className="meta-row" style={{ marginBlockEnd: 8 }}>
                  {n.is_pinned && <span className="badge-coral">{isAm ? "የተሰካ" : "Pinned"}</span>}
                  <span className="badge-pill">
                    {n.notice_type === "PROCEDURE_GUIDE" ? "Procedure Guide" : "Official Notice"}
                  </span>
                  {n.department_code && <span className="badge-pill">{n.department_code}</span>}
                  {n.course_code && <span className="badge-pill">{n.course_code}</span>}
                  {n.is_expired && <span className="badge-expired">Expired</span>}
                </div>
                <h2 className="feature-card-title" style={{ marginBlockStart: 0, marginBlockEnd: 10 }}>
                  {n.title}
                </h2>
                <MarkdownBlock content={n.content} />
                <div className="meta-row" style={{ justifyContent: "space-between", marginBlockStart: 12 }}>
                  <span className="field-hint">
                    {n.created_by_name} ({n.created_by_role.replace("_", " ")}) · Expires {n.expires_at}
                    {n.review_due_date ? ` · Review due ${n.review_due_date}` : ""}
                  </span>
                  {canPublish && (
                    <div className="table-actions">
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => togglePin(n)}
                      >
                        {n.is_pinned ? "Unpin" : "Pin"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => handleDelete(n.notice_id)}
                      >
                        Delete
                      </button>
                    </div>
                  )}
                </div>
              </article>
            ))
          )}
        </div>
      </main>
    </>
  );
}
