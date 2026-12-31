"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { MarkdownBlock } from "@/components/MarkdownBlock";
import { SiteHeader } from "@/components/SiteHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface Course {
  course_id: number;
  course_code: string;
  course_name: string;
}

interface ExperienceItem {
  experience_id: number;
  category: string;
  content: string;
  academic_year: string;
  semester: string;
  upvote_count: number;
  course_code: string;
  course_name: string;
  author_name: string;
  author_role: string;
  is_owner: boolean;
  created_at: string;
}

export default function ExperiencesPage() {
  const { user, locale } = useAuth();
  const isAm = locale === "am";

  const [courses, setCourses] = useState<Course[]>([]);
  const [items, setItems] = useState<ExperienceItem[]>([]);
  const [filterCourse, setFilterCourse] = useState("");
  const [filterCat, setFilterCat] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [showForm, setShowForm] = useState(false);
  const [courseId, setCourseId] = useState("");
  const [category, setCategory] = useState("STUDY_TIP");
  const [academicYear, setAcademicYear] = useState("2026/2027");
  const [semester, setSemester] = useState("I");
  const [content, setContent] = useState("");
  const [busy, setBusy] = useState(false);

  const loadExperiences = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (filterCourse) qs.set("course", filterCourse);
      if (filterCat) qs.set("category", filterCat);
      const q = qs.toString() ? `?${qs.toString()}` : "";
      const data = await apiRequest<ExperienceItem[]>(`/experiences/${q}`);
      setItems(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load experiences.");
    } finally {
      setLoading(false);
    }
  }, [filterCourse, filterCat]);

  useEffect(() => {
    void loadExperiences();
  }, [loadExperiences]);

  useEffect(() => {
    apiRequest<Course[]>("/courses/")
      .then((c) => {
        setCourses(c);
        if (c.length > 0 && !courseId) setCourseId(String(c[0].course_id));
      })
      .catch(() => {});
  }, [courseId]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiRequest("/experiences/", {
        method: "POST",
        body: JSON.stringify({
          course_id: Number(courseId),
          category,
          academic_year: academicYear,
          semester,
          content,
        }),
      });
      setContent("");
      setShowForm(false);
      setNotice(isAm ? "ልምድዎ ተጋርቷል።" : "Experience shared with the IS community.");
      await loadExperiences();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not share experience.");
    } finally {
      setBusy(false);
    }
  };

  const handleUpvote = async (id: number) => {
    setError(null);
    try {
      await apiRequest(`/experiences/${id}/upvote/`, { method: "POST" });
      await loadExperiences();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not upvote.");
    }
  };

  const handleDelete = async (id: number) => {
    setError(null);
    try {
      await apiRequest(`/experiences/${id}/`, { method: "DELETE" });
      setNotice("Entry deleted.");
      await loadExperiences();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete entry.");
    }
  };

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        <div className="container" style={{ maxInlineSize: 920 }}>
          <div className="meta-row" style={{ justifyContent: "space-between", marginBlockEnd: "1rem" }}>
            <div>
              <Link href="/hub" className="text-link-coral" style={{ fontSize: "0.875rem" }}>
                ← {isAm ? "ወደ ማዕከል" : "Back to Academic Hub"}
              </Link>
              <h1 className="page-title" style={{ marginBlockStart: 8 }}>
                {isAm ? "የተማሪዎች ልምድ ማከማቻ" : "Senior Experience Memory Bank"}
              </h1>
              <p className="field-hint">
                {isAm ? "የኮርስ ጥናት፣ የላብ እና የፈተና ልምዶች።" : "Real tips from students who already completed each course."}
              </p>
            </div>
            {user && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => setShowForm((v) => !v)}
              >
                {showForm ? (isAm ? "ዝጋ" : "Close") : isAm ? "ልምድ አጋራ" : "Share experience"}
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
                  {c.course_code} - {c.course_name}
                </option>
              ))}
            </select>
            <select
              className="select-input"
              aria-label="Filter by category"
              value={filterCat}
              onChange={(e) => setFilterCat(e.target.value)}
            >
              <option value="">All categories</option>
              <option value="STUDY_TIP">Study Tip</option>
              <option value="EXAM_PREP">Exam Prep</option>
              <option value="LAB_ADVICE">Lab Advice</option>
              <option value="PROJECT_TIP">Project Tip</option>
            </select>
          </div>

          {error && <div className="alert alert-error" role="alert">{error}</div>}
          {notice && <div className="alert alert-success" role="status">{notice}</div>}

          {user && showForm && (
            <form className="thread-section" onSubmit={handleCreate}>
              <h2 className="feature-card-title" style={{ marginBlockStart: 0 }}>
                {isAm ? "አዲስ ልምድ አጋራ" : "Share Course Experience"}
              </h2>
              <div className="inline-grid-2">
                <div className="field-group">
                  <label className="field-label" htmlFor="exp-course">Course *</label>
                  <select
                    id="exp-course"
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
                <div className="field-group">
                  <label className="field-label" htmlFor="exp-cat">Category *</label>
                  <select
                    id="exp-cat"
                    className="select-input"
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                  >
                    <option value="STUDY_TIP">Study Tip</option>
                    <option value="EXAM_PREP">Exam Prep</option>
                    <option value="LAB_ADVICE">Lab Advice</option>
                    <option value="PROJECT_TIP">Project Tip</option>
                  </select>
                </div>
              </div>
              <div className="inline-grid-2">
                <div className="field-group">
                  <label className="field-label" htmlFor="exp-ay">Academic Year *</label>
                  <input
                    id="exp-ay"
                    type="text"
                    className="text-input"
                    required
                    pattern="\d{4}/\d{4}"
                    value={academicYear}
                    onChange={(e) => setAcademicYear(e.target.value)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="exp-sem">Semester *</label>
                  <select
                    id="exp-sem"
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
                <label className="field-label" htmlFor="exp-content">Advice / Experience (min 20 chars) *</label>
                <textarea
                  id="exp-content"
                  className="textarea-input"
                  required
                  minLength={20}
                  maxLength={5000}
                  value={content}
                  onChange={(e) => setContent(e.target.value)}
                />
              </div>
              <button type="submit" className="btn btn-primary" disabled={busy}>
                {busy ? "Posting…" : "Post experience"}
              </button>
            </form>
          )}

          {loading ? (
            <div className="alert alert-info">Loading experiences…</div>
          ) : items.length === 0 ? (
            <div className="alert alert-info">No experience entries match this filter yet.</div>
          ) : (
            items.map((item) => (
              <article key={item.experience_id} className="thread-section" style={{ marginBlockEnd: "1rem" }}>
                <div className="meta-row" style={{ justifyContent: "space-between", marginBlockEnd: 10 }}>
                  <div className="meta-row">
                    <span className="badge-coral">{item.course_code}</span>
                    <span className="badge-pill">{item.category.replace("_", " ")}</span>
                    <span className="badge-pill">
                      {item.academic_year} · Sem {item.semester}
                    </span>
                  </div>
                  <div className="table-actions">
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={!user || item.is_owner}
                      onClick={() => handleUpvote(item.experience_id)}
                    >
                      ▲ Helpful ({item.upvote_count})
                    </button>
                    {(item.is_owner || user?.role === "DEPT_ADMIN" || user?.role === "SYSTEM_ADMIN") && (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => handleDelete(item.experience_id)}
                      >
                        Delete
                      </button>
                    )}
                  </div>
                </div>
                <MarkdownBlock content={item.content} />
                <p className="field-hint" style={{ marginBlockStart: 10 }}>
                  Shared by <strong>{item.author_name}</strong> ({item.author_role.replace("_", " ")}) ·{" "}
                  {new Date(item.created_at).toLocaleDateString()}
                </p>
              </article>
            ))
          )}
        </div>
      </main>
    </>
  );
}
