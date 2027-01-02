"use client";

import { useRef, useState } from "react";

import { useAuth } from "@/lib/auth";

export function GuideContent() {
  const { locale } = useAuth();
  const isAm = locale === "am";
  const steps = isAm
    ? [
        "በ@aau.edu.et ኢሜይልዎ ይመዝገቡ፤ ከዚያ ባለ 6 አሃዝ ኮዱን ያስገቡ።",
        "ከመጠየቅዎ በፊት ይፈልጉ።",
        "መልሱ ከሌለ ይጠይቁ። ሲመለስ ማሳወቂያ ይደርስዎታል።",
      ]
    : [
        "Sign up with your @aau.edu.et email, then enter the 6-digit code we send you.",
        "Search before you ask. Your question may already be answered.",
        "Not there? Ask it. You get an alert when someone answers.",
      ];
  return (
    <>
      <video className="guide-video" controls playsInline preload="none" poster="/guide.jpg">
        <source src="/guide.mp4" type="video/mp4" />
      </video>
      <ol className="guide-steps">
        {steps.map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
    </>
  );
}

export function GuideButton({ className, label }: { className: string; label?: string }) {
  const { locale } = useAuth();
  const isAm = locale === "am";
  const title = isAm ? "እንዴት ነው የሚሠራው?" : "How it works";
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        type="button"
        className={className}
        aria-label={label ? undefined : title}
        title={title}
        aria-haspopup="dialog"
        onClick={() => {
          setOpen(true);
          dialog.current?.showModal();
        }}
      >
        {label ?? "?"}
      </button>
      <dialog
        ref={dialog}
        className="guide-dialog"
        aria-label={title}
        onClose={() => setOpen(false)}
        onClick={(e) => {
          if (e.target === dialog.current) dialog.current?.close();
        }}
      >
        <div className="guide-body">
          <div className="guide-head">
            <h2 className="guide-title">{title}</h2>
            <button type="button" className="btn-lang-nav" onClick={() => dialog.current?.close()}>
              {isAm ? "ዝጋ" : "Close"}
            </button>
          </div>
          {open && <GuideContent />}
        </div>
      </dialog>
    </>
  );
}
