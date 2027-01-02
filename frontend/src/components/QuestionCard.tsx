import Link from "next/link";

export interface QuestionSummary {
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
  has_verified: boolean;
  author: {
    full_name: string;
    role: string;
    is_anonymous_masked: boolean;
  };
}

export function QuestionCard({
  question: q,
  isAm,
  onOpen,
}: {
  question: QuestionSummary;
  isAm: boolean;
  onOpen?: () => void;
}) {
  return (
    <Link href={`/questions/${q.question_id}`} className="question-card" onClick={onOpen}>
      <div className="meta-row">
        <span className="badge-pill">{q.department_code}</span>
        {q.course_code && <span className="badge-pill">{q.course_code}</span>}
        {q.has_verified && <span className="badge-verified">{isAm ? "የተረጋገጠ" : "Verified"}</span>}
        {q.has_accepted && (
          <span className="badge-accepted">{isAm ? "ተቀባይነት ያለው መልስ" : "Accepted"}</span>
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
  );
}
