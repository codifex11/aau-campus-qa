"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { FileInput } from "@/components/FileInput";
import { SiteHeader } from "@/components/SiteHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface Course {
  course_id: number;
  course_code: string;
  course_name: string;
}

interface ResourceItem {
  resource_id: number;
  resource_type: "PAST_EXAM" | "LAB_MANUAL" | "SYLLABUS" | "NOTE";
  title: string;
  file_url: string;
  download_url: string;
  academic_year: string | null;
  semester: string | null;
  version_no: number;
  verification_status: "PENDING" | "VERIFIED" | "REJECTED" | "WITHDRAWN";
  course_code: string;
  course_name: string;
  uploaded_by_name: string;
  verified_by_name: string | null;
  is_owner: boolean;
  created_at: string;
}

export default function ResourcesPage() {
  const { user, locale } = useAuth();
  const isAm = locale === "am";
  const isStaff = Boolean(
    user && (user.role === "INSTRUCTOR" || user.role === "DEPT_ADMIN" || user.role === "SYSTEM_ADMIN")
  );

  const [courses, setCourses] = useState<Course[]>([]);
  const [items, setItems] = useState<ResourceItem[]>([]);
  const [filterCourse, setFilterCourse] = useState("");
  const [filterType, setFilterType] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [showForm, setShowForm] = useState(false);
  const [courseId, setCourseId] = useState("");
  const [resourceType, setResourceType] = useState("PAST_EXAM");
  const [title, setTitle] = useState("");
  const [academicYear, setAcademicYear] = useState("2025/2026");
  const [semester, setSemester] = useState("I");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  const loadResources = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (filterCourse) qs.set("course", filterCourse);
      if (filterType) qs.set("resource_type", filterType);
      const q = qs.toString() ? `?${qs.toString()}` : "";
      const data = await apiRequest<ResourceItem[]>(`/resources/${q}`);
      setItems(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load resources.");
    } finally {
      setLoading(false);
    }
  }, [filterCourse, filterType]);

  useEffect(() => {
    void loadResources();
  }, [loadResources]);

  useEffect(() => {
    apiRequest<Course[]>("/courses/")
      .then((c) => {
        setCourses(c);
        if (c.length > 0 && !courseId) setCourseId(String(c[0].course_id));
      })
      .catch(() => {});
  }, [courseId]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setError("Please attach a PDF, DOCX, PPTX, PNG, JPEG, WebP, or TXT file (≤5 MB).");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const fd = new FormData();
      fd.append("course_id", courseId);
      fd.append("resource_type", resourceType);
      fd.append("title", title);
      fd.append("academic_year", academicYear);
      fd.append("semester", semester);
      fd.append("file", file);
      const created = await apiRequest<ResourceItem>("/resources/", { method: "POST", body: fd });
      setTitle("");
      setFile(null);
      setShowForm(false);
      setNotice(
        created.verification_status === "VERIFIED"
          ? `Uploaded & auto-verified (v${created.version_no}).`
          : `Uploaded (v${created.version_no}) — pending staff verification.`
      );
      await loadResources();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleReview = async (id: number, status: "VERIFIED" | "REJECTED") => {
    setError(null);
    try {
      await apiRequest(`/resources/${id}/review/`, {
        method: "POST",
        body: JSON.stringify({ status }),
      });
      await loadResources();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Review failed.");
    }
  };

  const handleWithdraw = async (id: number) => {
    setError(null);
    try {
      await apiRequest(`/resources/${id}/withdraw/`, { method: "POST" });
      await loadResources();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not withdraw resource.");
    }
  };

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        <div className="container" style={{ maxInlineSize: 960 }}>
          <div className="meta-row" style={{ justifyContent: "space-between", marginBlockEnd: "1rem" }}>
            <div>
              <Link href="/hub" className="text-link-coral" style={{ fontSize: "0.875rem" }}>
                ← {isAm ? "ወደ ማዕከል" : "Back to Academic Hub"}
              </Link>
              <h1 className="page-title" style={{ marginBlockStart: 8 }}>
                {isAm ? "የኮርስ መርጃዎች እና ፈተናዎች" : "Course Resource & Past-Exam Repository"}
              </h1>
              <p className="field-hint">
                PDF, DOCX, PPTX, PNG, JPEG, WebP, or TXT (≤5 MB) with version history &amp; staff verification.
              </p>
            </div>
            {user && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => setShowForm((v) => !v)}
              >
                {showForm ? "Close" : isAm ? "መርጃ ስቀል" : "Upload resource"}
              </button>
            )}
          </div>

          <div className="inline-grid-2" style={{ marginBlockEnd: "1rem" }}>
            <select
              className="select-input"
              aria-label="Filter by course"
              value={filterCourse}
              onChange={(e) => setFilterCourse(e.target.value)}
            >
              <option value="">All courses</option>
              {courses.map((c) => (
                <option key={c.course_id} value={c.course_code}>
                  {c.course_code} — {c.course_name}
                </option>
              ))}
            </select>
            <select
              className="select-input"
              aria-label="Filter by resource type"
              value={filterType}
              onChange={(e) => setFilterType(e.target.value)}
            >
              <option value="">All resource types</option>
              <option value="PAST_EXAM">Past Exam</option>
              <option value="LAB_MANUAL">Lab Manual</option>
              <option value="SYLLABUS">Syllabus</option>
              <option value="NOTE">Note</option>
            </select>
          </div>

          {error && <div className="alert alert-error" role="alert">{error}</div>}
          {notice && <div className="alert alert-success" role="status">{notice}</div>}

          {user && showForm && (
            <form className="thread-section" onSubmit={handleUpload}>
              <h2 className="feature-card-title" style={{ marginBlockStart: 0 }}>Upload Course Resource</h2>
              <div className="inline-grid-2">
                <div className="field-group">
                  <label className="field-label" htmlFor="res-course">Course *</label>
                  <select
                    id="res-course"
                    className="select-input"
                    required
                    value={courseId}
                    onChange={(e) => setCourseId(e.target.value)}
                  >
                    {courses.map((c) => (
                      <option key={c.course_id} value={c.course_id}>
                        {c.course_code} — {c.course_name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="res-type">Resource Type *</label>
                  <select
                    id="res-type"
                    className="select-input"
                    value={resourceType}
                    onChange={(e) => setResourceType(e.target.value)}
                  >
                    <option value="PAST_EXAM">Past Exam</option>
                    <option value="LAB_MANUAL">Lab Manual</option>
                    <option value="SYLLABUS">Syllabus</option>
                    <option value="NOTE">Note</option>
                  </select>
                </div>
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="res-title">Title *</label>
                <input
                  id="res-title"
                  type="text"
                  className="text-input"
                  required
                  minLength={4}
                  maxLength={150}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </div>
              <div className="inline-grid-2">
                <div className="field-group">
                  <label className="field-label" htmlFor="res-ay">Academic Year</label>
                  <input
                    id="res-ay"
                    type="text"
                    className="text-input"
                    pattern="\d{4}/\d{4}"
                    value={academicYear}
                    onChange={(e) => setAcademicYear(e.target.value)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="res-sem">Semester</label>
                  <select
                    id="res-sem"
                    className="select-input"
                    value={semester}
                    onChange={(e) => setSemester(e.target.value)}
                  >
                    <option value="I">Semester I</option>
                    <option value="II">Semester II</option>
                    <option value="SUMMER">Summer</option>
                  </select>
                </div>
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="res-file">File (PDF/DOCX/PPTX/Image/TXT ≤5 MB) *</label>
                <FileInput
                  id="res-file"
                  file={file}
                  onPick={setFile}
                  className="text-input"
                  required
                  accept=".pdf,.docx,.pptx,.png,.jpg,.jpeg,.webp,.txt"
                />
              </div>
              <button type="submit" className="btn btn-primary" disabled={busy}>
                {busy ? "Uploading…" : "Submit resource"}
              </button>
            </form>
          )}

          {loading ? (
            <div className="alert alert-info">Loading resources…</div>
          ) : items.length === 0 ? (
            <div className="alert alert-info">
              No resources published yet. Upload a syllabus, lab manual, or past exam above.
            </div>
          ) : (
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Title</th>
                    <th>Course</th>
                    <th>Type / Ver</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((r) => (
                    <tr key={r.resource_id}>
                      <td>
                        <strong>{r.title}</strong>
                        <div className="field-hint">
                          By {r.uploaded_by_name}
                          {r.academic_year ? ` · ${r.academic_year}` : ""}
                          {r.semester ? ` Sem ${r.semester}` : ""}
                        </div>
                      </td>
                      <td>{r.course_code}</td>
                      <td>
                        {r.resource_type.replace("_", " ")} · v{r.version_no}
                      </td>
                      <td>
                        <span
                          className={
                            r.verification_status === "VERIFIED"
                              ? "badge-verified"
                              : r.verification_status === "PENDING"
                              ? "badge-warning"
                              : "badge-expired"
                          }
                        >
                          {r.verification_status}
                        </span>
                      </td>
                      <td>
                        <div className="table-actions">
                          <a
                            href={r.download_url}
                            target="_blank"
                            rel="noreferrer"
                            className="btn btn-secondary btn-sm"
                          >
                            Open
                          </a>
                          {isStaff && r.verification_status === "PENDING" && (
                            <>
                              <button
                                type="button"
                                className="btn btn-primary btn-sm"
                                onClick={() => handleReview(r.resource_id, "VERIFIED")}
                              >
                                Verify
                              </button>
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => handleReview(r.resource_id, "REJECTED")}
                              >
                                Reject
                              </button>
                            </>
                          )}
                          {r.is_owner && r.verification_status !== "WITHDRAWN" && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => handleWithdraw(r.resource_id)}
                            >
                              Withdraw
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </main>
    </>
  );
}
