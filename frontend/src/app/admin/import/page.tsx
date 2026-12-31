"use client";

import Link from "next/link";
import { useState } from "react";

import { SiteHeader } from "@/components/SiteHeader";
import { ApiError, apiRequest, downloadAuthenticatedFile } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface RowError {
  row: number;
  title: string;
  errors: string[];
}

interface PreviewRow {
  row: number;
  title: string;
  question_id?: number;
  course_code: string | null;
  tags: string[];
  verified?: boolean;
  status: "READY" | "IMPORTED" | "SKIPPED_DUPLICATE";
}

interface ImportResult {
  dry_run: boolean;
  filename: string;
  total_rows: number;
  imported_count: number;
  would_import_count: number;
  skipped_duplicates: number;
  error_count: number;
  errors: RowError[];
  preview: PreviewRow[];
}

export default function AdminImportPage() {
  const { user, loading, locale } = useAuth();
  const isAm = locale === "am";
  const isAdmin = Boolean(user && (user.role === "DEPT_ADMIN" || user.role === "SYSTEM_ADMIN"));

  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);

  const handleDownloadTemplate = async () => {
    setError(null);
    try {
      await downloadAuthenticatedFile("/admin/faqs/template/", "aau-faq-import-template.csv");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to download template.");
    }
  };

  const runUpload = async (dryRun: boolean) => {
    if (!file) {
      setError(isAm ? "እባክዎ መጀመሪያ CSV ፋይል ይምረጡ።" : "Please choose a UTF-8 .csv file first.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("dry_run", dryRun ? "true" : "false");
      const data = await apiRequest<ImportResult>("/admin/faqs/import/", {
        method: "POST",
        body: fd,
      });
      setResult(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Import failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        <div className="container">
          <div className="wide-card">
            <div className="meta-row" style={{ justifyContent: "space-between", marginBlockEnd: 12 }}>
              <span className="badge-pill">{isAm ? "የFAQ ማስገቢያ" : "BULK FAQ IMPORT"}</span>
              <div className="table-actions">
                <Link href="/admin/analytics" className="btn btn-secondary btn-sm">
                  {isAm ? "ትንታኔ" : "Analytics"}
                </Link>
                <Link href="/admin/moderation" className="btn btn-secondary btn-sm">
                  {isAm ? "ቁጥጥር" : "Moderation"}
                </Link>
              </div>
            </div>

            <h1 className="page-title">
              {isAm ? "የFAQ CSV ጅምላ ማስገቢያ" : "Bulk FAQ CSV Import"}
            </h1>
            <p className="page-subtitle">
              {isAm
                ? "በ UTF-8 የተቀመጡ ተደጋጋሚ ጥያቄዎችን እና መልሶችን (እስከ 5 MB / 500 ረድፎች) ያረጋግጡ ወይም ያስገቡ።"
                : "Validate and import UTF-8 English & Amharic FAQ pairs (max 5 MB, max 500 rows per upload). Duplicates are safely skipped."}
            </p>

            {loading ? (
              <div className="alert alert-info">{isAm ? "በመጫን ላይ…" : "Loading…"}</div>
            ) : !isAdmin ? (
              <div>
                <div className="alert alert-error">
                  {isAm
                    ? "ይህ ገጽ ለክፍል አስተዳዳሪዎችና ለስርዓት አስተዳዳሪዎች ብቻ ነው።"
                    : "Access restricted to Department Admins and System Admins."}
                </div>
                <Link href="/login" className="btn btn-primary">
                  {isAm ? "ግባ" : "Sign in"}
                </Link>
              </div>
            ) : (
              <>
                {error && (
                  <div className="alert alert-error" role="alert">
                    {error}
                  </div>
                )}

                <section className="verify-box" style={{ marginBlockEnd: "1.5rem" }}>
                  <div className="meta-row" style={{ justifyContent: "space-between", marginBlockEnd: 12 }}>
                    <strong>{isAm ? "1. የCSV ፋይል ይምረጡ" : "1. Upload UTF-8 CSV file"}</strong>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={handleDownloadTemplate}
                    >
                      {isAm ? "ናሙና CSV አውርድ" : "Download sample template"}
                    </button>
                  </div>

                  <div className="field-group">
                    <label className="field-label" htmlFor="faq-csv-file">
                      {isAm ? "CSV ፋይል (UTF-8 · ≤5 MB · ≤500 ረድፎች)" : "CSV file (UTF-8 · ≤ 5 MB · ≤ 500 rows)"}
                    </label>
                    <input
                      id="faq-csv-file"
                      type="file"
                      accept=".csv,text/csv"
                      className="text-input"
                      onChange={(e) => {
                        const chosen = e.target.files?.[0] ?? null;
                        setFile(chosen);
                        setResult(null);
                        setError(null);
                      }}
                    />
                    <p className="field-hint">
                      Required columns: <code>title</code>, <code>question_body</code>,{" "}
                      <code>answer_body</code>. Optional: <code>department_code</code>,{" "}
                      <code>course_code</code>, <code>tags</code>, <code>academic_year</code>,{" "}
                      <code>semester</code>, <code>verified</code>, <code>review_due_date</code>.
                    </p>
                  </div>

                  <div className="table-actions">
                    <button
                      type="button"
                      className="btn btn-secondary"
                      disabled={busy || !file}
                      onClick={() => runUpload(true)}
                    >
                      {busy
                        ? isAm
                          ? "በመፈተሽ ላይ…"
                          : "Working…"
                        : isAm
                        ? "መጀመሪያ ፈትሽ (Dry Run)"
                        : "Validate (dry run)"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={busy || !file}
                      onClick={() => runUpload(false)}
                    >
                      {busy
                        ? isAm
                          ? "በማስገባት ላይ…"
                          : "Importing…"
                        : isAm
                        ? "አስገባ"
                        : "Import FAQs"}
                    </button>
                  </div>
                </section>

                {result && (
                  <section aria-live="polite">
                    <div
                      className={`alert ${
                        result.error_count > 0 ? "alert-error" : "alert-success"
                      }`}
                    >
                      {result.dry_run
                        ? `Dry run completed for ${result.filename}: ${result.would_import_count} row(s) ready, ${result.skipped_duplicates} duplicate(s) skipped, ${result.error_count} error(s). No database changes were made.`
                        : `Import finished for ${result.filename}: ${result.imported_count} FAQ(s) imported, ${result.skipped_duplicates} duplicate(s) skipped, ${result.error_count} error(s).`}
                    </div>

                    <div className="stat-grid">
                      <div className="stat-card">
                        <div className="stat-value">{result.total_rows}</div>
                        <div className="stat-label">{isAm ? "ጠቅላላ ረድፎች" : "Total rows"}</div>
                      </div>
                      <div className="stat-card">
                        <div className="stat-value">
                          {result.dry_run ? result.would_import_count : result.imported_count}
                        </div>
                        <div className="stat-label">
                          {result.dry_run
                            ? isAm
                              ? "ዝግጁ"
                              : "Ready to import"
                            : isAm
                            ? "የገቡ"
                            : "Imported"}
                        </div>
                      </div>
                      <div className="stat-card">
                        <div className="stat-value">{result.skipped_duplicates}</div>
                        <div className="stat-label">{isAm ? "ተደጋጋሚ (የተዘለሉ)" : "Duplicates skipped"}</div>
                      </div>
                      <div className="stat-card">
                        <div className="stat-value">{result.error_count}</div>
                        <div className="stat-label">{isAm ? "ስህተቶች" : "Row errors"}</div>
                      </div>
                    </div>

                    {result.errors.length > 0 && (
                      <div style={{ marginBlockEnd: "1.5rem" }}>
                        <h2 className="feature-card-title" style={{ marginBlockStart: 0 }}>
                          {isAm ? "የረድፍ ስህተቶች" : "Validation errors"}
                        </h2>
                        <div className="data-table-wrap">
                          <table className="data-table">
                            <thead>
                              <tr>
                                <th>Row</th>
                                <th>Title</th>
                                <th>Issues</th>
                              </tr>
                            </thead>
                            <tbody>
                              {result.errors.map((err) => (
                                <tr key={`${err.row}-${err.title}`}>
                                  <td>#{err.row}</td>
                                  <td>{err.title || "(blank)"}</td>
                                  <td>{err.errors.join(" ")}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}

                    {result.preview.length > 0 && (
                      <div>
                        <h2 className="feature-card-title" style={{ marginBlockStart: 0 }}>
                          {isAm ? "ቅድመ እይታ (የመጀመሪያዎቹ 15)" : "Preview (first 15 rows)"}
                        </h2>
                        <div className="data-table-wrap">
                          <table className="data-table">
                            <thead>
                              <tr>
                                <th>Row</th>
                                <th>Title</th>
                                <th>Course</th>
                                <th>Tags</th>
                                <th>Status</th>
                              </tr>
                            </thead>
                            <tbody>
                              {result.preview.map((p) => (
                                <tr key={`${p.row}-${p.title}`}>
                                  <td>#{p.row}</td>
                                  <td>
                                    {p.question_id ? (
                                      <Link href={`/questions/${p.question_id}`} className="text-link-coral">
                                        {p.title}
                                      </Link>
                                    ) : (
                                      p.title
                                    )}
                                  </td>
                                  <td>{p.course_code || "-"}</td>
                                  <td>{p.tags.join(", ") || "-"}</td>
                                  <td>
                                    <span
                                      className={
                                        p.status === "IMPORTED"
                                          ? "badge-accepted"
                                          : p.status === "READY"
                                          ? "badge-verified"
                                          : "badge-warning"
                                      }
                                    >
                                      {p.status}
                                    </span>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                  </section>
                )}
              </>
            )}
          </div>
        </div>
      </main>
    </>
  );
}
