"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { QuestionCard, type QuestionSummary } from "@/components/QuestionCard";
import { SiteHeader } from "@/components/SiteHeader";
import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { clearReturning, restoreList, saveList } from "@/lib/listMemory";

interface Course {
  course_id: number;
  course_code: string;
  course_name: string;
}

interface Tag {
  tag_id: number;
  tag_name: string;
}

interface SearchResponse {
  count: number;
  next?: string | null;
  has_more?: boolean;
  mode?: string;
  latency_ms?: number;
  results: QuestionSummary[];
}

export default function QuestionsPage() {
  const { locale } = useAuth();
  const isAm = locale === "am";

  const [questions, setQuestions] = useState<QuestionSummary[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [courses, setCourses] = useState<Course[]>([]);
  const [tags, setTags] = useState<Tag[]>([]);

  const [restored] = useState(restoreList);
  const pendingRestore = useRef(restored);
  const [query, setQuery] = useState(restored?.query ?? "");
  const [courseFilter, setCourseFilter] = useState(restored?.course ?? "");
  const [tagFilter, setTagFilter] = useState(restored?.tag ?? "");
  const [statusFilter, setStatusFilter] = useState(restored?.status ?? "all");
  const [hasMoreResults, setHasMoreResults] = useState(false);
  const searchLimit = useRef(25);
  const [searchMeta, setSearchMeta] = useState<{ mode: string; latencyMs: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const [nextPage, setNextPage] = useState<number | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const listParams = useRef("");
  const pagesLoaded = useRef(1);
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

  useEffect(() => clearReturning, []);

  // Read after mount: during a client-side navigation the address bar updates late.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("q");
    if (q && !pendingRestore.current) setQuery(q);
  }, []);

  const fetchQuestions = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setNextPage(null);
    setHasMoreResults(false);
    const restore = pendingRestore.current;
    searchLimit.current = restore?.searchLimit ?? 25;
    try {
      const params = new URLSearchParams();
      if (courseFilter) params.set("course", courseFilter);
      if (tagFilter) params.set("tag", tagFilter);
      if (statusFilter !== "all") params.set("status", statusFilter);

      if (query.trim()) {
        params.set("q", query.trim());
        listParams.current = params.toString();
        params.set("limit", String(searchLimit.current));
        const data = await apiRequest<SearchResponse>(`/search/?${params.toString()}`, { signal });
        setHasMoreResults(Boolean(data.has_more));
        setQuestions(data.results);
        setTotalCount(data.count);
        setSearchMeta(
          data.mode && typeof data.latency_ms === "number"
            ? { mode: data.mode, latencyMs: data.latency_ms }
            : null
        );
      } else {
        const data = await apiRequest<SearchResponse>(`/questions/?${params.toString()}`, { signal });
        let results = data.results;
        let next = data.next ? 2 : null;
        while (restore && next && next <= restore.pages) {
          const page = await apiRequest<SearchResponse>(
            `/questions/?${params.toString()}${params.toString() ? "&" : ""}page=${next}`,
            { signal }
          );
          results = [...results, ...page.results];
          next = page.next ? next + 1 : null;
        }
        setQuestions(results);
        setTotalCount(data.count);
        setSearchMeta(null);
        setNextPage(next);
        listParams.current = params.toString();
        pagesLoaded.current = next ? next - 1 : restore?.pages ?? 1;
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

  const loadMore = async () => {
    if (!nextPage) return;
    const requested = listParams.current;
    const params = new URLSearchParams(requested);
    params.set("page", String(nextPage));
    setLoadingMore(true);
    try {
      const data = await apiRequest<SearchResponse>(`/questions/?${params.toString()}`);
      if (requested !== listParams.current) return;
      setQuestions((current) => {
        const seen = new Set(current.map((q) => q.question_id));
        return [...current, ...data.results.filter((q) => !seen.has(q.question_id))];
      });
      setNextPage(data.next ? nextPage + 1 : null);
      pagesLoaded.current = nextPage;
    } catch {
      // keep the current list so the button can be tried again
    } finally {
      setLoadingMore(false);
    }
  };

  useEffect(() => {
    const restore = pendingRestore.current;
    if (!loading && restore) {
      pendingRestore.current = null;
      requestAnimationFrame(() => window.scrollTo(0, restore.scrollY));
    }
  }, [loading]);

  const remember = () =>
    saveList({
      query,
      course: courseFilter,
      tag: tagFilter,
      status: statusFilter,
      pages: pagesLoaded.current,
      searchLimit: searchLimit.current,
      scrollY: window.scrollY,
    });

  const showMoreResults = async () => {
    const requested = listParams.current;
    const limit = Math.min(searchLimit.current + 25, 100);
    const params = new URLSearchParams(requested);
    params.set("limit", String(limit));
    setLoadingMore(true);
    try {
      const data = await apiRequest<SearchResponse>(`/search/?${params.toString()}`);
      if (requested !== listParams.current) return;
      searchLimit.current = limit;
      setQuestions(data.results);
      setTotalCount(data.count);
      setHasMoreResults(Boolean(data.has_more));
    } catch {
      // keep the current results so the button can be tried again
    } finally {
      setLoadingMore(false);
    }
  };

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
            <Link href="/questions/ask" className="btn btn-primary">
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
                    {c.course_code} — {c.course_name}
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
              <Link href="/questions/ask" className="btn btn-primary">
                {isAm ? "ጥያቄ ጠይቅ" : "Ask the first question"}
              </Link>
            </div>
          ) : (
            <div className="question-list">
              {questions.map((q) => (
                <QuestionCard key={q.question_id} question={q} isAm={isAm} onOpen={remember} />
              ))}
            </div>
          )}

          {!loading && nextPage && (
            <div style={{ textAlign: "center", marginBlockStart: 24 }}>
              <p className="page-subtitle">
                {isAm ? `${totalCount} ውስጥ ${questions.length}` : `Showing ${questions.length} of ${totalCount}`}
              </p>
              <button type="button" className="btn btn-primary" onClick={loadMore} disabled={loadingMore}>
                {loadingMore ? (isAm ? "በመጫን ላይ…" : "Loading…") : isAm ? "ተጨማሪ ጫን" : "Load more"}
              </button>
            </div>
          )}

          {!loading && hasMoreResults && (
            <div style={{ textAlign: "center", marginBlockStart: 24 }}>
              <button type="button" className="btn btn-primary" onClick={showMoreResults} disabled={loadingMore}>
                {loadingMore ? (isAm ? "በመጫን ላይ…" : "Loading…") : isAm ? "ተጨማሪ ውጤቶች" : "Show more results"}
              </button>
            </div>
          )}
        </div>
      </main>
    </>
  );
}
