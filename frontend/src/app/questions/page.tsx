"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { SiteHeader } from "@/components/SiteHeader";
import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface Course {
  course_id: number;
  course_code: string;
  course_name: string;
}

interface Tag {
  tag_id: number;
  tag_name: string;
}

interface QuestionSummary {
  question_id: number;
  title: string;
  body_markdown: string;
  is_anonymous: boolean;
  date_posted: string;
  department_code: string;
  course_code: string | null;
  tags: string[];
  answer_count: number;
  has_accepted: boolean;
  author: {
    full_name: string;
    role: string;
    is_anonymous_masked: boolean;
  };
}

interface SearchResponse {
  count: number;
  mode?: string;
  latency_ms?: number;
  results: QuestionSummary[];
}

export default function QuestionsPage() {
  const { locale, user } = useAuth();
  const isAm = locale === "am";

  const [questions, setQuestions] = useState<QuestionSummary[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [courses, setCourses] = useState<Course[]>([]);
  const [tags, setTags] = useState<Tag[]>([]);

  const [query, setQuery] = useState("");
  const [courseFilter, setCourseFilter] = useState("");
  const [tagFilter, setTagFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [searchMeta, setSearchMeta] = useState<{ mode: string; latencyMs: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const [pinnedNotices, setPinnedNotices] = useState<
    { notice_id: number; title: string; notice_type: string; expires_at: string; department_code: string | null }[]
  >([]);

  useEffect(() => {
    apiRequest<Course[]>("/courses/?department=IS").then(setCourses).catch(() => {});
    apiRequest<Tag[]>("/tags/").then(setTags).catch(() => {});
    apiRequest<
      { notice_id: number; title: string; notice_type: string; is_pinned: boolean; expires_at: string; department_code: string | null }[]
    >("/notices/")
      .then((list) => setPinnedNotices(list.filter((n) => n.is_pinned).slice(0, 2)))
      .catch(() => {});
  }, []);

  const fetchQuestions = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (courseFilter) params.set("course", courseFilter);
      if (tagFilter) params.set("tag", tagFilter);
      if (statusFilter !== "all") params.set("status", statusFilter);

      if (query.trim()) {
        params.set("q", query.trim());
        const data = await apiRequest<SearchResponse>(`/search/?${params.toString()}`, { signal });
        setQuestions(data.results);
        setTotalCount(data.count);
        setSearchMeta(
          data.mode && typeof data.latency_ms === "number"
            ? { mode: data.mode, latencyMs: data.latency_ms }
            : null
        );
      } else {
        const data = await apiRequest<SearchResponse>(`/questions/?${params.toString()}`, { signal });
        setQuestions(data.results);
        setTotalCount(data.count);
        setSearchMeta(null);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setQuestions([]);
      setTotalCount(0);
      setSearchMeta(null);
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [query, courseFilter, tagFilter, statusFilter]);

  useEffect(() => {
    const controller = new AbortController();
    const delay = query.trim() ? 250 : 0;
    const timer = setTimeout(() => {
      void fetchQuestions(controller.signal);
    }, delay);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [fetchQuestions, query]);

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        <div className="container">
          <div className="qa-toolbar">
            <div>
              <span className="badge-pill badge-pill-accent">{totalCount} {isAm ? "ጥያቄዎች" : "questions"}</span>
              <h1 className="page-title" style={{ marginBlockStart: 10 }}>
                {isAm ? "የካምፓስ ጥያቄዎች" : "Campus Questions"}
              </h1>
              <p className="page-subtitle" style={{ marginBlockEnd: 0 }}>
                {isAm
                  ? "በኮርስ፣ በመለያ ወይም በሁኔታ ያጣሩ።"
                  : "Browse and filter by course, procedure tag, or answer status."}
              </p>
            </div>
            <Link href={user ? "/questions/ask" : "/login"} className="btn btn-primary">
              {isAm ? "ጥያቄ ጠይቅ" : "Ask a question"}
            </Link>
          </div>

          {pinnedNotices.length > 0 && (
            <section
              aria-label="Pinned official notices"
              className="verify-box accent-bar-blue"
              style={{ marginBlockStart: 0, marginBlockEnd: "1rem" }}
            >
              <div className="meta-row" style={{ justifyContent: "space-between", marginBlockEnd: 6 }}>
                <span className="badge-coral">{isAm ? "ይፋዊ ማስታወቂያ" : "Pinned Official Notice"}</span>
                <Link href="/notices" className="text-link-coral" style={{ fontSize: "0.8125rem" }}>
                  {isAm ? "ሁሉንም ማስታወቂያዎች ይመልከቱ →" : "All notices →"}
                </Link>
              </div>
              {pinnedNotices.map((n) => (
                <div key={n.notice_id} className="meta-row" style={{ justifyContent: "space-between", paddingBlock: 3 }}>
                  <strong>{n.title}</strong>
                  <span className="field-hint">
                    {n.department_code || "IS"} · Expires {n.expires_at}
                  </span>
                </div>
              ))}
            </section>
          )}

          <search>
            <div className="filter-bar">
              <input
                type="search"
                className="text-input"
                aria-label={isAm ? "ጥያቄ ፈልግ" : "Search questions"}
                placeholder={isAm ? "ጥያቄዎችን ይፈልጉ…" : "Search questions…"}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <select
                className="select-input"
                aria-label={isAm ? "ኮርስ" : "Course"}
                value={courseFilter}
                onChange={(e) => setCourseFilter(e.target.value)}
              >
                <option value="">{isAm ? "ሁሉም ኮርሶች" : "All courses"}</option>
                {courses.map((c) => (
                  <option key={c.course_id} value={c.course_code}>
                    {c.course_code} - {c.course_name}
                  </option>
                ))}
              </select>
              <select
                className="select-input"
                aria-label={isAm ? "መለያ" : "Tag"}
                value={tagFilter}
                onChange={(e) => setTagFilter(e.target.value)}
              >
                <option value="">{isAm ? "ሁሉም መለያዎች" : "All tags"}</option>
                {tags.map((t) => (
                  <option key={t.tag_id} value={t.tag_name}>
                    #{t.tag_name}
                  </option>
                ))}
              </select>
              <select
                className="select-input"
                aria-label={isAm ? "ሁኔታ" : "Status"}
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="all">{isAm ? "ሁሉም ሁኔታዎች" : "All statuses"}</option>
                <option value="verified">{isAm ? "የተረጋገጠ መልስ" : "Verified answer"}</option>
                <option value="accepted">{isAm ? "ተቀባይነት ያለው" : "Accepted answer"}</option>
                <option value="answered">{isAm ? "የተመለሱ" : "Answered"}</option>
                <option value="unanswered">{isAm ? "ያልተመለሱ" : "Unanswered"}</option>
              </select>
            </div>
          </search>

          {searchMeta && (
            <div className="meta-row" style={{ marginBlockEnd: "1rem" }}>
              <span className="badge-pill">
                {searchMeta.mode === "hybrid_semantic"
                  ? "Semantic + Keyword"
                  : "Bilingual Keyword + Fuzzy"}
              </span>
              <span>
                {totalCount} result(s) in <strong>{searchMeta.latencyMs} ms</strong>
              </span>
            </div>
          )}

          {loading ? (
            <div className="alert alert-info">{isAm ? "ጥያቄዎች በመጫን ላይ…" : "Loading questions…"}</div>
          ) : questions.length === 0 ? (
            <div className="form-card" style={{ textAlign: "center" }}>
              <h2 className="feature-card-title" style={{ marginBlockStart: 0 }}>
                {isAm ? "እስካሁን ምንም ጥያቄ የለም" : "No questions yet"}
              </h2>
              <p className="page-subtitle">
                {isAm
                  ? "የመጀመሪያውን ጥያቄ በመጠየቅ ውይይቱን ይጀምሩ።"
                  : "Be the first to start a helpful thread for the School of Information Science."}
              </p>
              <Link href={user ? "/questions/ask" : "/register"} className="btn btn-primary">
                {isAm ? "ጥያቄ ጠይቅ" : "Ask the first question"}
              </Link>
            </div>
          ) : (
            <div className="question-list">
              {questions.map((q) => (
                <Link key={q.question_id} href={`/questions/${q.question_id}`} className="question-card">
                  <div className="meta-row">
                    <span className="badge-pill">{q.department_code}</span>
                    {q.course_code && <span className="badge-pill">{q.course_code}</span>}
                    {q.has_accepted && (
                      <span className="badge-accepted">
                        {isAm ? "ተቀባይነት ያለው መልስ" : "Accepted"}
                      </span>
                    )}
                    <span>
                      {q.answer_count} {isAm ? "መልሶች" : q.answer_count === 1 ? "answer" : "answers"}
                    </span>
                  </div>

                  <h2 className="question-card-title">{q.title}</h2>
                  <p className="question-card-excerpt">{q.body_markdown}</p>

                  <div className="meta-row" style={{ justifyContent: "space-between" }}>
                    <div className="tag-chip-row">
                      {q.tags.map((tagName) => (
                        <span key={tagName} className="tag-chip">
                          #{tagName}
                        </span>
                      ))}
                    </div>
                    <span>
                      {q.author.full_name} · {new Date(q.date_posted).toLocaleDateString()}
                    </span>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>
      </main>
    </>
  );
}
