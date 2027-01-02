"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { QuestionCard, type QuestionSummary } from "@/components/QuestionCard";
import { SiteHeader } from "@/components/SiteHeader";
import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function HomePage() {
  const { locale } = useAuth();
  const isAm = locale === "am";
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [recent, setRecent] = useState<QuestionSummary[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    apiRequest<{ results: QuestionSummary[] }>("/questions/")
      .then((data) => setRecent(data.results.slice(0, 5)))
      .catch(() => setFailed(true));
  }, []);

  const search = (e: React.FormEvent) => {
    e.preventDefault();
    const q = query.trim();
    router.push(q ? `/questions?q=${encodeURIComponent(q)}` : "/questions");
  };

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        <div className="container">
          <h1 className="page-title">{isAm ? "ምን ማወቅ ይፈልጋሉ?" : "What do you need to know?"}</h1>
          <p className="page-subtitle">
            {isAm ? "ከመጠየቅዎ በፊት ይፈልጉ።" : "Search first, then ask. English and Amharic both work."}
          </p>
          <form className="home-search" role="search" onSubmit={search}>
            <input
              type="search"
              className="text-input"
              aria-label={isAm ? "ጥያቄ ፈልግ" : "Search questions"}
              placeholder={isAm ? "ጥያቄዎችን ይፈልጉ…" : "Search questions…"}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <button type="submit" className="btn btn-primary">
              {isAm ? "ፈልግ" : "Search"}
            </button>
          </form>

          <div className="home-heading">
            <h2 className="guide-title">{isAm ? "የቅርብ ጊዜ ጥያቄዎች" : "Recent questions"}</h2>
            <Link href="/questions" className="text-link-coral">
              {isAm ? "ሁሉንም ይመልከቱ" : "See all"}
            </Link>
          </div>

          {failed ? (
            <div className="alert alert-error" role="alert">
              {isAm ? "ጥያቄዎችን መጫን አልተቻለም። ገጹን ያድሱ።" : "Couldn’t load questions. Refresh the page."}
            </div>
          ) : recent === null ? (
            <div className="alert alert-info">{isAm ? "በመጫን ላይ…" : "Loading questions…"}</div>
          ) : recent.length === 0 ? (
            <p>
              <Link href="/questions/ask" className="btn btn-primary">
                {isAm ? "የመጀመሪያውን ጥያቄ ጠይቅ" : "Ask the first question"}
              </Link>
            </p>
          ) : (
            <div className="question-list">
              {recent.map((q) => (
                <QuestionCard key={q.question_id} question={q} isAm={isAm} />
              ))}
            </div>
          )}
        </div>
      </main>
    </>
  );
}
