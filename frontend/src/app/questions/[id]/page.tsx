"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { MarkdownBlock } from "@/components/MarkdownBlock";
import { SiteHeader } from "@/components/SiteHeader";
import { API_BASE_URL, ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { markReturning } from "@/lib/listMemory";

interface AuthorInfo {
  user_id: number | null;
  full_name: string;
  role: string;
  reputation_points: number | null;
  is_anonymous_masked: boolean;
  revealed_to_moderator?: boolean;
}

interface VerificationInfo {
  verification_id: number;
  status: "VERIFIED" | "NEEDS_REVIEW" | "EXPIRED" | "REVOKED";
  is_overdue: boolean;
  verification_date: string;
  review_due_date: string | null;
  notes: string | null;
  verifier_name: string;
  verifier_role: string;
}

interface AnswerItem {
  answer_id: number;
  body_markdown: string;
  attachment_url: string | null;
  academic_year: string | null;
  semester: string | null;
  is_accepted: boolean;
  rank_score: string;
  date_posted: string;
  updated_at: string;
  author: AuthorInfo;
  is_owner: boolean;
  up_count: number;
  down_count: number;
  vote_score: number;
  my_vote: "UP" | "DOWN" | null;
  verification: VerificationInfo | null;
}

interface QuestionDetail {
  question_id: number;
  title: string;
  body_markdown: string;
  attachment_url: string | null;
  is_anonymous: boolean;
  date_posted: string;
  updated_at: string;
  department_code: string;
  department_name: string;
  course_code: string | null;
  course_name: string | null;
  tags: string[];
  author: AuthorInfo;
  is_owner: boolean;
  is_following: boolean;
  answers: AnswerItem[];
}

interface RevisionItem {
  revision_id: number;
  body_markdown: string;
  edit_summary: string | null;
  edited_by_name: string;
  created_at: string;
}

function mediaUrl(path: string | null): string | null {
  if (!path) return null;
  if (path.startsWith("http")) return path;
  const origin = API_BASE_URL.replace(/\/api\/v1\/?$/, "");
  return `${origin}${path}`;
}

export default function QuestionDetailPage() {
  const params = useParams();
  const questionId = Number(params.id);
  const { user, locale } = useAuth();
  const isAm = locale === "am";

  const [question, setQuestion] = useState<QuestionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [answerBody, setAnswerBody] = useState("");
  const [academicYear, setAcademicYear] = useState("2026/2027");
  const [semester, setSemester] = useState("I");
  const [answerFile, setAnswerFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  const [editingAnswerId, setEditingAnswerId] = useState<number | null>(null);
  const [editBody, setEditBody] = useState("");
  const [editSummary, setEditSummary] = useState("");

  const [editingQuestion, setEditingQuestion] = useState(false);
  const [qEditTitle, setQEditTitle] = useState("");
  const [qEditBody, setQEditBody] = useState("");
  const [qEditSummary, setQEditSummary] = useState("");

  const [verifyingAnswerId, setVerifyingAnswerId] = useState<number | null>(null);
  const [verifyStatus, setVerifyStatus] = useState<"VERIFIED" | "NEEDS_REVIEW" | "EXPIRED" | "REVOKED">("VERIFIED");
  const [verifyDueDate, setVerifyDueDate] = useState("");
  const [verifyNotes, setVerifyNotes] = useState("");

  const [openRevisionsFor, setOpenRevisionsFor] = useState<string | null>(null);
  const [revisions, setRevisions] = useState<RevisionItem[]>([]);

  const [flagTarget, setFlagTarget] = useState<{ type: "question" | "answer"; id: number } | null>(null);
  const [flagReason, setFlagReason] = useState<"SPAM" | "DUPLICATE" | "INACCURATE_PROCEDURE" | "HARASSMENT">("INACCURATE_PROCEDURE");
  const [flagNotes, setFlagNotes] = useState("");
  const [showTgNudge, setShowTgNudge] = useState(false);

  const canVerify = Boolean(
    user && (user.role === "INSTRUCTOR" || user.role === "DEPT_ADMIN" || user.role === "SYSTEM_ADMIN")
  );

  const loadThread = useCallback(async () => {
    setLoading(true);
    try {
      const data = await apiRequest<QuestionDetail>(`/questions/${questionId}/`);
      setQuestion(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load question.");
    } finally {
      setLoading(false);
    }
  }, [questionId]);

  useEffect(() => {
    if (Number.isFinite(questionId)) void loadThread();
  }, [questionId, loadThread]);

  useEffect(() => {
    if (!user || !question?.is_owner) {
      setShowTgNudge(false);
      return;
    }
    apiRequest<{ telegram_chat_id: string | null; telegram_bot_username: string | null }>(
      "/auth/preferences/"
    )
      .then((prefs) => {
        setShowTgNudge(Boolean(prefs.telegram_bot_username && !prefs.telegram_chat_id));
      })
      .catch(() => setShowTgNudge(false));
  }, [user, question?.is_owner]);

  const handleFollow = async () => {
    if (!question) return;
    setError(null);
    try {
      const res = await apiRequest<{ is_following: boolean }>(
        `/questions/${question.question_id}/follow/`,
        { method: "POST" }
      );
      setQuestion({ ...question, is_following: res.is_following });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update follow status.");
    }
  };

  const handleVote = async (answerId: number, voteType: "UP" | "DOWN") => {
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<{ message: string }>(`/answers/${answerId}/vote/`, {
        method: "POST",
        body: JSON.stringify({ vote_type: voteType }),
      });
      setNotice(res.message);
      await loadThread();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not cast vote.");
    }
  };

  const handleVerifySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!verifyingAnswerId) return;
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const res = await apiRequest<{ message: string }>(`/answers/${verifyingAnswerId}/verify/`, {
        method: "POST",
        body: JSON.stringify({
          status: verifyStatus,
          review_due_date: verifyDueDate || null,
          notes: verifyNotes,
        }),
      });
      setNotice(res.message);
      setVerifyingAnswerId(null);
      setVerifyDueDate("");
      setVerifyNotes("");
      await loadThread();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not verify answer.");
    } finally {
      setBusy(false);
    }
  };

  const handlePostAnswer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question) return;
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("body_markdown", answerBody);
      fd.append("academic_year", academicYear);
      fd.append("semester", semester);
      if (answerFile) fd.append("attachment", answerFile);

      await apiRequest(`/questions/${question.question_id}/answers/`, {
        method: "POST",
        body: fd,
      });
      setAnswerBody("");
      setAnswerFile(null);
      setNotice(isAm ? "መልስዎ ተለጥፏል።" : "Answer posted.");
      await loadThread();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not post answer.");
    } finally {
      setBusy(false);
    }
  };

  const handleAccept = async (answerId: number) => {
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<{ message: string }>(`/answers/${answerId}/accept/`, {
        method: "POST",
      });
      setNotice(res.message);
      await loadThread();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not accept answer.");
    }
  };

  const handleSaveAnswerEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingAnswerId) return;
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      await apiRequest(`/answers/${editingAnswerId}/`, {
        method: "PATCH",
        body: JSON.stringify({ body_markdown: editBody, edit_summary: editSummary }),
      });
      setEditingAnswerId(null);
      setEditBody("");
      setEditSummary("");
      setNotice(
        isAm
          ? "ማሻሻያው በታሪክ ተመዝግቧል።"
          : "Answer updated and previous version saved. If it was verified, it is now flagged for re-review."
      );
      await loadThread();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update answer.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveQuestionEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question) return;
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      await apiRequest(`/questions/${question.question_id}/`, {
        method: "PATCH",
        body: JSON.stringify({
          title: qEditTitle,
          body_markdown: qEditBody,
          edit_summary: qEditSummary,
        }),
      });
      setEditingQuestion(false);
      setQEditSummary("");
      setNotice(isAm ? "ጥያቄው ተሻሽሏል፤ የቀድሞው እትም ተቀምጧል።" : "Question updated and previous version saved.");
      await loadThread();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update question.");
    } finally {
      setBusy(false);
    }
  };

  const toggleRevisions = async (kind: "question" | "answer", id: number) => {
    const key = `${kind}-${id}`;
    if (openRevisionsFor === key) {
      setOpenRevisionsFor(null);
      return;
    }
    try {
      const path = kind === "question" ? `/questions/${id}/revisions/` : `/answers/${id}/revisions/`;
      const data = await apiRequest<RevisionItem[]>(path);
      setRevisions(data);
      setOpenRevisionsFor(key);
    } catch {
      setRevisions([]);
      setOpenRevisionsFor(key);
    }
  };

  const handleFlagSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!flagTarget) return;
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      await apiRequest("/flags/", {
        method: "POST",
        body: JSON.stringify({
          question_id: flagTarget.type === "question" ? flagTarget.id : null,
          answer_id: flagTarget.type === "answer" ? flagTarget.id : null,
          reason: flagReason,
          notes: flagNotes,
        }),
      });
      setFlagTarget(null);
      setFlagNotes("");
      setNotice(
        isAm ? "ጥቆማዎ ለአስተዳዳሪዎች ተልኳል።" : "Content flagged and sent to the moderation queue."
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not submit flag.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        <div className="container" style={{ maxInlineSize: 920 }}>
          <div style={{ marginBlockEnd: "1rem" }}>
            <Link href="/questions" className="text-link-coral" onClick={markReturning}>
              ← {isAm ? "ወደ ጥያቄዎች ተመለስ" : "Back to questions"}
            </Link>
          </div>

          {error && (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          )}
          {notice && (
            <div className="alert alert-success" role="status">
              {notice}
            </div>
          )}

          {loading ? (
            <div className="alert alert-info">{isAm ? "በመጫን ላይ…" : "Loading thread…"}</div>
          ) : !question ? (
            <div className="alert alert-error">{isAm ? "ጥያቄው አልተገኘም።" : "Question not found."}</div>
          ) : (
            <>
              <article className="thread-section">
                <div className="meta-row" style={{ marginBlockEnd: 10 }}>
                  <span className="badge-pill">{question.department_code}</span>
                  {question.course_code && <span className="badge-pill">{question.course_code}</span>}
                  {question.author.revealed_to_moderator && (
                    <span className="badge-coral">Anonymous · Visible to Moderator</span>
                  )}
                </div>

                <h1 className="page-title" style={{ marginBlockEnd: 16 }}>
                  {question.title}
                </h1>

                {editingQuestion ? (
                  <form onSubmit={handleSaveQuestionEdit} style={{ marginBlockEnd: "1rem" }}>
                    <div className="field-group">
                      <label className="field-label" htmlFor="edit-q-title">
                        {isAm ? "ርዕስ" : "Title"}
                      </label>
                      <input
                        id="edit-q-title"
                        type="text"
                        className="text-input"
                        required
                        minLength={10}
                        maxLength={150}
                        value={qEditTitle}
                        onChange={(e) => setQEditTitle(e.target.value)}
                      />
                    </div>
                    <div className="field-group">
                      <label className="field-label" htmlFor="edit-q-body">
                        {isAm ? "ዝርዝር ጥያቄ" : "Question body"}
                      </label>
                      <textarea
                        id="edit-q-body"
                        className="textarea-input"
                        maxLength={5000}
                        value={qEditBody}
                        onChange={(e) => setQEditBody(e.target.value)}
                      />
                    </div>
                    <div className="field-group">
                      <label className="field-label" htmlFor="edit-q-summary">
                        {isAm ? "የማሻሻያ ምክንያት *" : "Edit reason summary *"}
                      </label>
                      <input
                        id="edit-q-summary"
                        type="text"
                        className="text-input"
                        required
                        minLength={3}
                        maxLength={200}
                        value={qEditSummary}
                        onChange={(e) => setQEditSummary(e.target.value)}
                      />
                    </div>
                    <div className="table-actions">
                      <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                        {isAm ? "አስቀምጥ" : "Save changes"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => setEditingQuestion(false)}
                      >
                        {isAm ? "ሰርዝ" : "Cancel"}
                      </button>
                    </div>
                  </form>
                ) : question.body_markdown.trim() ? (
                  <MarkdownBlock content={question.body_markdown} />
                ) : null}

                {question.attachment_url && (
                  <img
                    src={mediaUrl(question.attachment_url) ?? ""}
                    alt="Question diagram attachment"
                    className="diagram-preview"
                  />
                )}

                <div className="tag-chip-row" style={{ marginBlock: "1rem" }}>
                  {question.tags.map((tagName) => (
                    <span key={tagName} className="tag-chip">
                      #{tagName}
                    </span>
                  ))}
                </div>

                <div className="meta-row" style={{ justifyContent: "space-between" }}>
                  <span>
                    {isAm ? "የጠየቀው:" : "Asked by"} <strong>{question.author.full_name}</strong> ·{" "}
                    {new Date(question.date_posted).toLocaleString()}
                  </span>
                  <div className="table-actions">
                    {user && (
                      <button
                        type="button"
                        className={`btn btn-sm ${question.is_following ? "btn-secondary" : "btn-primary"}`}
                        onClick={handleFollow}
                      >
                        {question.is_following
                          ? isAm
                            ? "እየተከተሉ ነው"
                            : "Following"
                          : isAm
                          ? "ተከተል"
                          : "Follow"}
                      </button>
                    )}
                    {(question.is_owner || user?.role === "SYSTEM_ADMIN" || user?.role === "DEPT_ADMIN") && (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => {
                          setEditingQuestion(true);
                          setQEditTitle(question.title);
                          setQEditBody(question.body_markdown);
                          setQEditSummary("");
                        }}
                      >
                        {isAm ? "አርትዕ" : "Edit"}
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => toggleRevisions("question", question.question_id)}
                    >
                      {isAm ? "ታሪክ" : "History"}
                    </button>
                    {user && !question.is_owner && (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() =>
                          setFlagTarget(
                            flagTarget?.type === "question" && flagTarget.id === question.question_id
                              ? null
                              : { type: "question", id: question.question_id }
                          )
                        }
                      >
                        {isAm ? "ጠቁም" : "Report"}
                      </button>
                    )}
                  </div>
                </div>

                {showTgNudge && (
                  <div className="field-hint" style={{ marginBlockStart: 12 }}>
                    <Link href="/settings" className="text-link-coral">
                      {isAm
                        ? "መልስ ሲመጣ በቴሌግራም ማሳወቂያ ለማግኘት ቴሌግራምን ያገናኙ →"
                        : "Get notified on Telegram when someone answers →"}
                    </Link>
                  </div>
                )}

                {flagTarget?.type === "question" && flagTarget.id === question.question_id && (
                  <form className="verify-box" onSubmit={handleFlagSubmit} style={{ marginBlockStart: 12 }}>
                    <div className="inline-grid-2">
                      <div className="field-group">
                        <label className="field-label" htmlFor="flag-q-reason">
                          Reason
                        </label>
                        <select
                          id="flag-q-reason"
                          className="select-input"
                          value={flagReason}
                          onChange={(e) =>
                            setFlagReason(
                              e.target.value as "SPAM" | "DUPLICATE" | "INACCURATE_PROCEDURE" | "HARASSMENT"
                            )
                          }
                        >
                          <option value="INACCURATE_PROCEDURE">Inaccurate Procedure</option>
                          <option value="DUPLICATE">Duplicate</option>
                          <option value="SPAM">Spam</option>
                          <option value="HARASSMENT">Harassment</option>
                        </select>
                      </div>
                      <div className="field-group">
                        <label className="field-label" htmlFor="flag-q-notes">
                          Notes (optional)
                        </label>
                        <input
                          id="flag-q-notes"
                          type="text"
                          className="text-input"
                          maxLength={300}
                          value={flagNotes}
                          onChange={(e) => setFlagNotes(e.target.value)}
                        />
                      </div>
                    </div>
                    <div className="table-actions">
                      <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                        Submit report
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => setFlagTarget(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                )}

                {openRevisionsFor === `question-${question.question_id}` && (
                  <div className="revision-list">
                    {revisions.length === 0 ? (
                      <p className="field-hint">
                        {isAm ? "እስካሁን ምንም ማሻሻያ የለም።" : "No prior edits recorded."}
                      </p>
                    ) : (
                      revisions.map((r) => (
                        <div key={r.revision_id} className="revision-item">
                          <strong>{r.edited_by_name}</strong> ·{" "}
                          {new Date(r.created_at).toLocaleString()} — {r.edit_summary}
                        </div>
                      ))
                    )}
                  </div>
                )}
              </article>

              <section aria-label="Answers" style={{ marginBlockEnd: "2rem" }}>
                <h2 className="section-heading" style={{ fontSize: "1.75rem", marginBlockEnd: "1rem" }}>
                  {question.answers.length}{" "}
                  {isAm ? "መልሶች" : question.answers.length === 1 ? "Answer" : "Answers"}
                </h2>

                {question.answers.length === 0 ? (
                  <div className="alert alert-info">
                    {isAm
                      ? "እስካሁን መልስ የለም። የመጀመሪያውን መልስ ይስጡ!"
                      : "No answers yet. Share the first helpful answer below!"}
                  </div>
                ) : (
                  question.answers.map((ans) => (
                    <article
                      key={ans.answer_id}
                      className={`answer-card ${ans.is_accepted ? "is-accepted" : ""}`}
                    >
                      <div className="answer-layout">
                        <div className="vote-rail" aria-label="Vote controls">
                          <button
                            type="button"
                            className={`vote-btn ${ans.my_vote === "UP" ? "is-active" : ""}`}
                            aria-label="Upvote answer"
                            aria-pressed={ans.my_vote === "UP"}
                            disabled={!user || ans.is_owner}
                            onClick={() => handleVote(ans.answer_id, "UP")}
                          >
                            ▲
                          </button>
                          <span className="vote-score" title={`Rank score: ${ans.rank_score}`}>
                            {ans.vote_score}
                          </span>
                          <button
                            type="button"
                            className={`vote-btn ${ans.my_vote === "DOWN" ? "is-active" : ""}`}
                            aria-label="Downvote answer"
                            aria-pressed={ans.my_vote === "DOWN"}
                            disabled={!user || ans.is_owner}
                            onClick={() => handleVote(ans.answer_id, "DOWN")}
                          >
                            ▼
                          </button>
                        </div>

                        <div>
                          <div className="meta-row" style={{ marginBlockEnd: 12 }}>
                            {ans.is_accepted && (
                              <span className="badge-accepted">
                                ✓ {isAm ? "ተቀባይነት ያለው መልስ" : "Accepted answer"}
                              </span>
                            )}
                            {ans.verification?.status === "VERIFIED" && (
                              <span className="badge-verified">
                                ✓ {isAm ? "የተረጋገጠ" : "Verified"} · {ans.verification.verifier_name}
                              </span>
                            )}
                            {ans.verification?.status === "NEEDS_REVIEW" && (
                              <span className="badge-warning">
                                ⚠ {isAm ? "ግምገማ ያስፈልገዋል" : "Needs review"}
                              </span>
                            )}
                            {(ans.verification?.status === "EXPIRED" || ans.verification?.status === "REVOKED") && (
                              <span className="badge-expired">
                                ⚠ {ans.verification.status === "EXPIRED" ? "Expired — review needed" : "Revoked"}
                              </span>
                            )}
                            {!ans.verification && (
                              <span className="badge-pill">
                                {isAm ? "ያልተረጋገጠ" : "Unverified"}
                              </span>
                            )}
                            {ans.academic_year && (
                              <span className="badge-pill">
                                {ans.academic_year} {ans.semester ? `· Sem ${ans.semester}` : ""}
                              </span>
                            )}
                          </div>

                          {ans.verification && (
                            <p className="field-hint" style={{ marginBlockEnd: 10 }}>
                              Checked by {ans.verification.verifier_name} ({ans.verification.verifier_role.replace("_", " ")}) on{" "}
                              {new Date(ans.verification.verification_date).toLocaleDateString()}
                              {ans.verification.review_due_date ? ` · Review due: ${ans.verification.review_due_date}` : ""}
                              {ans.verification.notes ? ` · ${ans.verification.notes}` : ""}
                            </p>
                          )}

                          {editingAnswerId === ans.answer_id ? (
                            <form onSubmit={handleSaveAnswerEdit}>
                              <div className="field-group">
                                <label className="field-label" htmlFor="edit-answer-body">
                                  {isAm ? "መልስ አሻሽል" : "Updated answer"}
                                </label>
                                <textarea
                                  id="edit-answer-body"
                                  className="textarea-input"
                                  required
                                  minLength={15}
                                  value={editBody}
                                  onChange={(e) => setEditBody(e.target.value)}
                                />
                              </div>
                              <div className="field-group">
                                <label className="field-label" htmlFor="edit-summary">
                                  {isAm ? "የማሻሻያ ምክንያት *" : "Edit reason summary *"}
                                </label>
                                <input
                                  id="edit-summary"
                                  type="text"
                                  className="text-input"
                                  required
                                  minLength={3}
                                  maxLength={200}
                                  value={editSummary}
                                  onChange={(e) => setEditSummary(e.target.value)}
                                />
                              </div>
                              <div className="table-actions">
                                <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                                  {isAm ? "አስቀምጥ" : "Save edit"}
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  onClick={() => setEditingAnswerId(null)}
                                >
                                  {isAm ? "ሰርዝ" : "Cancel"}
                                </button>
                              </div>
                            </form>
                          ) : (
                            <MarkdownBlock content={ans.body_markdown} />
                          )}

                          {ans.attachment_url && (
                            <img
                              src={mediaUrl(ans.attachment_url) ?? ""}
                              alt="Answer diagram attachment"
                              className="diagram-preview"
                            />
                          )}

                          <div className="meta-row" style={{ justifyContent: "space-between", marginBlockStart: 14 }}>
                            <span>
                              <strong>{ans.author.full_name}</strong> ({ans.author.role.replace("_", " ")}
                              {ans.author.reputation_points !== null ? ` · ${ans.author.reputation_points} rep` : ""}) ·{" "}
                              {new Date(ans.date_posted).toLocaleString()}
                            </span>
                            <div className="table-actions">
                              {question.is_owner && (
                                <button
                                  type="button"
                                  className={`btn btn-sm ${ans.is_accepted ? "btn-secondary" : "btn-primary"}`}
                                  onClick={() => handleAccept(ans.answer_id)}
                                >
                                  {ans.is_accepted
                                    ? isAm
                                      ? "ተቀባይነት አንሳ"
                                      : "Unaccept"
                                    : isAm
                                    ? "እንደ መልስ ተቀበል"
                                    : "Accept"}
                                </button>
                              )}
                              {canVerify && (
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  onClick={() =>
                                    setVerifyingAnswerId(
                                      verifyingAnswerId === ans.answer_id ? null : ans.answer_id
                                    )
                                  }
                                >
                                  {isAm ? "አረጋግጥ" : "Verify"}
                                </button>
                              )}
                              {(ans.is_owner || user?.role === "SYSTEM_ADMIN" || user?.role === "DEPT_ADMIN") && (
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  onClick={() => {
                                    setEditingAnswerId(ans.answer_id);
                                    setEditBody(ans.body_markdown);
                                    setEditSummary("");
                                  }}
                                >
                                  {isAm ? "አርትዕ" : "Edit"}
                                </button>
                              )}
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => toggleRevisions("answer", ans.answer_id)}
                              >
                                {isAm ? "ታሪክ" : "History"}
                              </button>
                              {user && !ans.is_owner && (
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  onClick={() =>
                                    setFlagTarget(
                                      flagTarget?.type === "answer" && flagTarget.id === ans.answer_id
                                        ? null
                                        : { type: "answer", id: ans.answer_id }
                                    )
                                  }
                                >
                                  {isAm ? "ጠቁም" : "Report"}
                                </button>
                              )}
                            </div>
                          </div>

                          {flagTarget?.type === "answer" && flagTarget.id === ans.answer_id && (
                            <form className="verify-box" onSubmit={handleFlagSubmit}>
                              <div className="inline-grid-2">
                                <div className="field-group">
                                  <label className="field-label" htmlFor={`flag-a-reason-${ans.answer_id}`}>
                                    Reason
                                  </label>
                                  <select
                                    id={`flag-a-reason-${ans.answer_id}`}
                                    className="select-input"
                                    value={flagReason}
                                    onChange={(e) =>
                                      setFlagReason(
                                        e.target.value as
                                          | "SPAM"
                                          | "DUPLICATE"
                                          | "INACCURATE_PROCEDURE"
                                          | "HARASSMENT"
                                      )
                                    }
                                  >
                                    <option value="INACCURATE_PROCEDURE">Inaccurate Procedure</option>
                                    <option value="DUPLICATE">Duplicate</option>
                                    <option value="SPAM">Spam</option>
                                    <option value="HARASSMENT">Harassment</option>
                                  </select>
                                </div>
                                <div className="field-group">
                                  <label className="field-label" htmlFor={`flag-a-notes-${ans.answer_id}`}>
                                    Notes (optional)
                                  </label>
                                  <input
                                    id={`flag-a-notes-${ans.answer_id}`}
                                    type="text"
                                    className="text-input"
                                    maxLength={300}
                                    value={flagNotes}
                                    onChange={(e) => setFlagNotes(e.target.value)}
                                  />
                                </div>
                              </div>
                              <div className="table-actions">
                                <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                                  Submit report
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  onClick={() => setFlagTarget(null)}
                                >
                                  Cancel
                                </button>
                              </div>
                            </form>
                          )}

                          {verifyingAnswerId === ans.answer_id && (
                            <form className="verify-box" onSubmit={handleVerifySubmit}>
                              <div className="inline-grid-2">
                                <div className="field-group">
                                  <label className="field-label" htmlFor={`v-status-${ans.answer_id}`}>
                                    Verification status
                                  </label>
                                  <select
                                    id={`v-status-${ans.answer_id}`}
                                    className="select-input"
                                    value={verifyStatus}
                                    onChange={(e) =>
                                      setVerifyStatus(
                                        e.target.value as "VERIFIED" | "NEEDS_REVIEW" | "EXPIRED" | "REVOKED"
                                      )
                                    }
                                  >
                                    <option value="VERIFIED">VERIFIED</option>
                                    <option value="NEEDS_REVIEW">NEEDS_REVIEW</option>
                                    <option value="EXPIRED">EXPIRED</option>
                                    <option value="REVOKED">REVOKED</option>
                                  </select>
                                </div>
                                <div className="field-group">
                                  <label className="field-label" htmlFor={`v-due-${ans.answer_id}`}>
                                    Review due date (optional)
                                  </label>
                                  <input
                                    id={`v-due-${ans.answer_id}`}
                                    type="date"
                                    className="text-input"
                                    value={verifyDueDate}
                                    onChange={(e) => setVerifyDueDate(e.target.value)}
                                  />
                                </div>
                              </div>
                              <div className="field-group">
                                <label className="field-label" htmlFor={`v-notes-${ans.answer_id}`}>
                                  Notes (optional)
                                </label>
                                <input
                                  id={`v-notes-${ans.answer_id}`}
                                  type="text"
                                  maxLength={300}
                                  className="text-input"
                                  value={verifyNotes}
                                  onChange={(e) => setVerifyNotes(e.target.value)}
                                />
                              </div>
                              <div className="table-actions">
                                <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                                  Save verification
                                </button>
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  onClick={() => setVerifyingAnswerId(null)}
                                >
                                  Cancel
                                </button>
                              </div>
                            </form>
                          )}

                          {openRevisionsFor === `answer-${ans.answer_id}` && (
                            <div className="revision-list">
                              {revisions.length === 0 ? (
                                <p className="field-hint">
                                  {isAm ? "ምንም የቆየ እትም የለም።" : "No prior revisions."}
                                </p>
                              ) : (
                                revisions.map((r) => (
                                  <div key={r.revision_id} className="revision-item">
                                    <strong>{r.edited_by_name}</strong> ·{" "}
                                    {new Date(r.created_at).toLocaleString()} — {r.edit_summary}
                                  </div>
                                ))
                              )}
                            </div>
                          )}
                        </div>
                      </div>
                    </article>
                  ))
                )}
              </section>

              <section className="thread-section" aria-label="Post an answer">
                <h2 className="feature-card-title" style={{ marginBlockStart: 0 }}>
                  {isAm ? "መልስዎን ያካፍሉ" : "Your answer"}
                </h2>
                {!user ? (
                  <p className="field-hint">
                    <Link href="/login" className="text-link-coral">
                      {isAm ? "መልስ ለመስጠት ይግቡ" : "Sign in"}
                    </Link>{" "}
                    {isAm ? "" : "with your @aau.edu.et account to submit an answer."}
                  </p>
                ) : user.role === "STUDENT" && question.is_owner ? (
                  <p className="field-hint">
                    {isAm
                      ? "የራስዎን ጥያቄ መመለስ አይችሉም። ሌላ ተጠቃሚ ሲመልስ ማሳወቂያ ይደርስዎታል።"
                      : "You can't answer your own question. You'll be notified when someone replies."}
                  </p>
                ) : (
                  <form onSubmit={handlePostAnswer}>
                    <div className="field-group">
                      <label className="field-label" htmlFor="answer-body">
                        {isAm ? "መልስ (ቢያንስ 15 ፊደላት) *" : "Answer body (min 15 chars · Markdown supported) *"}
                      </label>
                      <textarea
                        id="answer-body"
                        className="textarea-input"
                        required
                        minLength={15}
                        maxLength={8000}
                        value={answerBody}
                        onChange={(e) => setAnswerBody(e.target.value)}
                      />
                    </div>

                    <div className="inline-grid-2">
                      <div className="field-group">
                        <label className="field-label" htmlFor="ans-year">
                          {isAm ? "የትምህርት ዘመን" : "Academic year"}
                        </label>
                        <input
                          id="ans-year"
                          type="text"
                          className="text-input"
                          maxLength={9}
                          value={academicYear}
                          onChange={(e) => setAcademicYear(e.target.value)}
                        />
                      </div>
                      <div className="field-group">
                        <label className="field-label" htmlFor="ans-sem">
                          {isAm ? "ሴሚስተር" : "Semester"}
                        </label>
                        <select
                          id="ans-sem"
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
                      <label className="field-label" htmlFor="ans-file">
                        {isAm ? "ዲያግራም ምስል (≤2 MB)" : "Diagram image (optional · max 2 MB)"}
                      </label>
                      <input
                        id="ans-file"
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        onChange={(e) => setAnswerFile(e.target.files?.[0] ?? null)}
                      />
                    </div>

                    <button type="submit" className="btn btn-primary" disabled={busy}>
                      {busy ? (isAm ? "በመላክ ላይ…" : "Posting…") : isAm ? "መልስ ላክ" : "Post answer"}
                    </button>
                  </form>
                )}
              </section>
            </>
          )}
        </div>
      </main>
    </>
  );
}
