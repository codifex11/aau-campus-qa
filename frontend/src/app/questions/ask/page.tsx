"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { FileInput } from "@/components/FileInput";
import { SiteHeader } from "@/components/SiteHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { withOther } from "@/lib/tags";

interface Department {
  department_id: number;
  department_name: string;
}

interface Course {
  course_id: number;
  course_code: string;
  course_name: string;
}

interface Tag {
  tag_id: number;
  tag_name: string;
}

export default function AskQuestionPage() {
  const { user, loading, locale } = useAuth();
  const router = useRouter();
  const isAm = locale === "am";

  const [departments, setDepartments] = useState<Department[]>([]);
  const [courses, setCourses] = useState<Course[]>([]);
  const [availableTags, setAvailableTags] = useState<Tag[]>([]);

  const [title, setTitle] = useState("");
  const [similarQuestions, setSimilarQuestions] = useState<
    { question_id: number; title: string; course_code: string | null; answer_count: number; similarity: number }[]
  >([]);
  const [similarMode, setSimilarMode] = useState<string>("");
  const [departmentId, setDepartmentId] = useState("");
  const [courseId, setCourseId] = useState("");
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [body, setBody] = useState("");
  const [isAnonymous, setIsAnonymous] = useState(false);
  const [attachment, setAttachment] = useState<File | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<Department[]>("/departments/").then((list) => {
      setDepartments(list);
      if (list.length > 0) setDepartmentId(String(list[0].department_id));
    }).catch(() => {});
    apiRequest<Course[]>("/courses/?department=IS").then(setCourses).catch(() => {});
    apiRequest<Tag[]>("/tags/").then((list) => setAvailableTags(withOther(list))).catch(() => {});
  }, []);

  // FR-17 / FRM-03: Real-time top-3 similar question check after 15 chars typed
  useEffect(() => {
    const trimmed = title.trim();
    if (trimmed.length < 15) {
      setSimilarQuestions([]);
      setSimilarMode("");
      return;
    }
    const timer = setTimeout(() => {
      apiRequest<{
        mode: string;
        results: { question_id: number; title: string; course_code: string | null; answer_count: number; similarity: number }[];
      }>(`/search/similar/?title=${encodeURIComponent(trimmed)}`)
        .then((res) => {
          setSimilarQuestions(res.results);
          setSimilarMode(res.mode);
        })
        .catch(() => setSimilarQuestions([]));
    }, 250);
    return () => clearTimeout(timer);
  }, [title]);

  const toggleTag = (name: string) => {
    setSelectedTags((prev) => {
      if (prev.includes(name)) return prev.filter((t) => t !== name);
      if (prev.length >= 5) return prev;
      return [...prev, name];
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!courseId && selectedTags.length === 0) {
      setError(
        isAm
          ? "እባክዎ ኮርስ ወይም ቢያንስ 1 መለያ ይምረጡ።"
          : "Select a course code or at least 1 procedure tag (e.g. #AddDrop, #Registration)."
      );
      return;
    }

    setBusy(true);
    try {
      const formData = new FormData();
      formData.append("title", title);
      formData.append("body_markdown", body);
      formData.append("department_id", departmentId);
      if (courseId) formData.append("course_id", courseId);
      formData.append("tags", JSON.stringify(selectedTags));
      formData.append("is_anonymous", String(isAnonymous));
      if (attachment) formData.append("attachment", attachment);

      const created = await apiRequest<{ question_id: number }>("/questions/", {
        method: "POST",
        body: formData,
      });
      router.push(`/questions/${created.question_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not post question.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        <div className="container">
          <div className="wide-card" style={{ maxInlineSize: 760 }}>
            <h1 className="page-title">
              {isAm ? "ጥያቄ ይጠይቁ" : "Ask a question"}
            </h1>
            <p className="page-subtitle">
              {isAm
                ? "ስለ ኮርሶች፣ ምዝገባ፣ አድ/ድሮፕ ወይም የካምፓስ አሰራሮች በግልጽ ይጠይቁ።"
                : "Ask about courses, registration, add/drop, or campus procedures in English or Amharic."}
            </p>

            {loading ? (
              <p>{isAm ? "በመጫን ላይ…" : "Loading…"}</p>
            ) : !user ? (
              <div>
                <div className="alert alert-info">
                  {isAm
                    ? "ጥያቄ ለመጠየቅ እባክዎ መጀመሪያ ይግቡ።"
                    : "Please sign in with your @aau.edu.et account to ask a question."}
                </div>
                <Link href="/login" className="btn btn-primary">
                  {isAm ? "ግባ" : "Sign in"}
                </Link>
              </div>
            ) : (
              <form onSubmit={handleSubmit}>
                {error && (
                  <div className="alert alert-error" role="alert">
                    {error}
                  </div>
                )}

                <div className="field-group">
                  <label className="field-label" htmlFor="q-title">
                    {isAm ? "የጥያቄው ርዕስ *" : "Question title *"}
                  </label>
                  <input
                    id="q-title"
                    type="text"
                    required
                    minLength={10}
                    maxLength={150}
                    className="text-input"
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder={
                      isAm
                        ? "ምሳሌ: የINFS2021 ቅድመ-ሁኔታ ኮርስ ምንድነው?"
                        : "e.g., How do I drop a course after the online portal deadline?"
                    }
                  />
                  <span className="field-hint">{title.length} / 150</span>
                </div>

                {similarQuestions.length > 0 && (
                  <div className="alert alert-info" role="status" aria-live="polite">
                    <strong style={{ display: "block", marginBlockEnd: 6 }}>
                      {isAm
                        ? "ተመሳሳይ ጥያቄዎች ተገኝተዋል (መጠየቅዎን መቀጠል ይችላሉ):"
                        : "Similar existing questions (you can still post a new question):"}
                    </strong>
                    <ul style={{ margin: 0, paddingInlineStart: "1.2rem", display: "grid", gap: 4 }}>
                      {similarQuestions.map((sq) => (
                        <li key={sq.question_id}>
                          <Link
                            href={`/questions/${sq.question_id}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-link-coral"
                          >
                            {sq.title}
                          </Link>{" "}
                          <span className="field-hint">
                            ({sq.similarity}% match · {sq.answer_count} answers
                            {sq.course_code ? ` · ${sq.course_code}` : ""})
                          </span>
                        </li>
                      ))}
                    </ul>
                    {similarMode && (
                      <div className="field-hint" style={{ marginBlockStart: 6 }}>
                        {similarMode === "hybrid_semantic" ? "Smart match" : "Matched by keywords"}
                      </div>
                    )}
                  </div>
                )}

                <div className="inline-grid-2">
                  <div className="field-group">
                    <label className="field-label" htmlFor="q-dept">
                      {isAm ? "ክፍል *" : "Department *"}
                    </label>
                    <select
                      id="q-dept"
                      className="select-input"
                      value={departmentId}
                      onChange={(e) => setDepartmentId(e.target.value)}
                      required
                    >
                      {departments.map((d) => (
                        <option key={d.department_id} value={d.department_id}>
                          {d.department_name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="field-group">
                    <label className="field-label" htmlFor="q-course">
                      {isAm ? "ኮርስ (አማራጭ)" : "Course code (optional)"}
                    </label>
                    <select
                      id="q-course"
                      className="select-input"
                      value={courseId}
                      onChange={(e) => setCourseId(e.target.value)}
                    >
                      <option value="">{isAm ? "አጠቃላይ የካምፓስ አሰራር" : "General campus procedure"}</option>
                      {courses.map((c) => (
                        <option key={c.course_id} value={c.course_id}>
                          {c.course_code} — {c.course_name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <fieldset className="fieldset-clean">
                  <legend>
                    {isAm ? "መለያዎች (እስከ 5)" : "Procedure tags (up to 5)"}
                  </legend>
                  <div className="tag-chip-row">
                    {availableTags.map((t) => {
                      const active = selectedTags.includes(t.tag_name);
                      return (
                        <button
                          key={t.tag_id}
                          type="button"
                          className={`tag-chip ${active ? "is-selected" : ""}`}
                          aria-pressed={active}
                          onClick={() => toggleTag(t.tag_name)}
                        >
                          #{t.tag_name}
                        </button>
                      );
                    })}
                  </div>
                </fieldset>

                <div className="field-group">
                  <label className="field-label" htmlFor="q-body">
                    {isAm ? "ዝርዝር ጥያቄ (አማራጭ)" : "Question details (optional)"}
                  </label>
                  <textarea
                    id="q-body"
                    maxLength={5000}
                    className="textarea-input"
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                    placeholder={
                      isAm
                        ? "ተጨማሪ ማብራሪያ ወይም ኮድ ያክሉ (አማራጭ)።"
                        : "Add extra context or code (optional). Wrap code in ``` fences."
                    }
                  />
                  <span className="field-hint">{body.length} / 5,000</span>
                </div>

                <div className="field-group">
                  <label className="field-label" htmlFor="q-attachment">
                    {isAm ? "ምስል / ዲያግራም (PNG, JPG, WebP · ≤2 MB)" : "Diagram image (optional · PNG, JPEG, WebP · max 2 MB)"}
                  </label>
                  <FileInput
                    id="q-attachment"
                    file={attachment}
                    onPick={setAttachment}
                    accept="image/png,image/jpeg,image/webp"
                  />
                </div>

                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={isAnonymous}
                    onChange={(e) => setIsAnonymous(e.target.checked)}
                  />
                  <span>
                    {isAm
                      ? "በስውር ይጠይቁ (ለአስተዳዳሪዎች ብቻ ይታያል)"
                      : "Post anonymously (your identity stays visible only to authorized moderators)"}
                  </span>
                </label>

                <div className="form-actions">
                  <button type="submit" className="btn btn-primary" disabled={busy}>
                    {busy ? (isAm ? "በመላክ ላይ…" : "Posting…") : isAm ? "ጥያቄውን አትም" : "Post question"}
                  </button>
                  <Link href="/questions" className="btn btn-secondary">
                    {isAm ? "ሰርዝ" : "Cancel"}
                  </Link>
                </div>
              </form>
            )}
          </div>
        </div>
      </main>
    </>
  );
}
