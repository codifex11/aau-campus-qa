"use client";

export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en">
      <body style={{ fontFamily: "system-ui, sans-serif", margin: 0, padding: "4rem 1.5rem", textAlign: "center" }}>
        <h1 style={{ fontSize: "1.875rem", marginBottom: "0.75rem" }}>Service temporarily unavailable</h1>
        <p style={{ color: "#555", marginBottom: "1.5rem" }}>
          AAU Campus Q&amp;A is temporarily unavailable. Please refresh or try again shortly.
        </p>
        <button
          type="button"
          onClick={() => reset()}
          style={{
            background: "#1c1c1a",
            color: "#ffffff",
            border: "none",
            borderRadius: "9999px",
            padding: "0.65rem 1.4rem",
            fontSize: "1rem",
            cursor: "pointer",
          }}
        >
          Retry
        </button>
      </body>
    </html>
  );
}
