"use client";

import { useEffect, useRef } from "react";

export function FileInput({
  file,
  onPick,
  ...props
}: Omit<React.InputHTMLAttributes<HTMLInputElement>, "type" | "onChange"> & {
  file: File | null;
  onPick: (file: File | null) => void;
}) {
  const input = useRef<HTMLInputElement>(null);

  // The browser keeps its own copy of the choice, so clear it when ours is cleared.
  useEffect(() => {
    if (!file && input.current) input.current.value = "";
  }, [file]);

  return (
    <div className="file-row">
      <input {...props} ref={input} type="file" onChange={(e) => onPick(e.target.files?.[0] ?? null)} />
      {file && (
        <button type="button" className="file-remove" aria-label={`Remove ${file.name}`} title="Remove file" onClick={() => onPick(null)}>
          ✕
        </button>
      )}
    </div>
  );
}
