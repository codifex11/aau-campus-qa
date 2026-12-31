"use client";

import React from "react";

/**
 * Safe Markdown renderer supporting fenced code blocks (rendered in warm dark
 * `#181715` code-window cards), inline code, and bold text, without using
 * dangerouslySetInnerHTML (NFR-11 XSS prevention).
 */
export function MarkdownBlock({ content }: { content: string }) {
  const segments = content.split(/(```[\s\S]*?```)/g);

  return (
    <div className="md-content">
      {segments.map((seg, i) => {
        if (seg.startsWith("```") && seg.endsWith("```")) {
          const inner = seg.slice(3, -3);
          const firstNewline = inner.indexOf("\n");
          const code = firstNewline >= 0 ? inner.slice(firstNewline + 1) : inner;
          const lang = firstNewline >= 0 ? inner.slice(0, firstNewline).trim() : "";
          return (
            <pre key={i} className="code-panel md-code-block" data-lang={lang || undefined}>
              <code>{code}</code>
            </pre>
          );
        }

        const paragraphs = seg.split(/\n{2,}/).filter((p) => p.trim().length > 0);
        return paragraphs.map((p, j) => (
          <p key={`${i}-${j}`} className="md-paragraph">
            {renderInline(p)}
          </p>
        ));
      })}
    </div>
  );
}

function renderInline(text: string): React.ReactNode[] {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code key={idx} className="md-inline-code">
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    // Preserve single line breaks inside paragraphs
    const lines = part.split("\n");
    if (lines.length === 1) return part;
    return (
      <React.Fragment key={idx}>
        {lines.map((line, k) => (
          <React.Fragment key={k}>
            {line}
            {k < lines.length - 1 && <br />}
          </React.Fragment>
        ))}
      </React.Fragment>
    );
  });
}
