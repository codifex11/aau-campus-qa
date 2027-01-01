"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { GuideContent } from "@/components/Guide";
import { PasswordToggleIcon } from "@/components/PasswordToggleIcon";
import { SiteHeader } from "@/components/SiteHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { safeNext } from "@/lib/routes";

interface Department {
  department_id: number;
  department_code: string;
  department_name: string;
}

export default function RegisterPage() {
  const { locale } = useAuth();
  const isAm = locale === "am";

  const [step, setStep] = useState<"register" | "otp" | "done">("register");
  const [departments, setDepartments] = useState<Department[]>([]);

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<"STUDENT" | "INSTRUCTOR" | "DEPT_ADMIN">("STUDENT");
  const [departmentId, setDepartmentId] = useState("");
  const [yearLevel, setYearLevel] = useState("2ND");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [passwordError, setPasswordError] = useState<string | null>(null);

  const [otpCode, setOtpCode] = useState("");
  const [requiresApproval, setRequiresApproval] = useState(false);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [loginHref, setLoginHref] = useState("/login");

  useEffect(() => {
    const next = safeNext(new URLSearchParams(window.location.search).get("next"));
    if (next) setLoginHref(`/login?next=${encodeURIComponent(next)}`);
  }, []);

  useEffect(() => {
    apiRequest<Department[]>("/departments/")
      .then((list) => {
        setDepartments(list);
        if (list.length > 0) setDepartmentId(String(list[0].department_id));
      })
      .catch(() => setDepartments([]));
  }, []);

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setPasswordError(null);
    setNotice(null);
    const cleanEmail = email.trim().toLowerCase();
    if (!/^[a-z0-9._%+\-]+@aau\.edu\.et$/.test(cleanEmail)) {
      setError(
        isAm
          ? "እባክዎ ዩኒቨርሲቲው የሰጠዎትን ትክክለኛ @aau.edu.et ኢሜይል ያስገቡ።"
          : "Please enter a valid university email ending in @aau.edu.et."
      );
      return;
    }
    if (password.length < 6) {
      setPasswordError(
        isAm ? "የይለፍ ቃል ቢያንስ 6 ቁምፊዎች መሆን አለበት።" : "Password must be at least 6 characters long."
      );
      document.getElementById("password")?.focus();
      return;
    }
    if (password !== confirmPassword) {
      setPasswordError(isAm ? "የይለፍ ቃሎቹ አይመሳሰሉም።" : "Passwords do not match.");
      document.getElementById("password")?.focus();
      return;
    }
    setEmail(cleanEmail);
    setBusy(true);
    try {
      const res = await apiRequest<{ message: string; requires_admin_approval: boolean }>(
        "/auth/register/",
        {
          method: "POST",
          body: JSON.stringify({
            full_name: fullName.trim(),
            email: cleanEmail,
            role,
            department_id: Number(departmentId),
            year_level: role === "STUDENT" ? yearLevel : null,
            password,
            confirm_password: confirmPassword,
          }),
        }
      );
      setRequiresApproval(res.requires_admin_approval);
      setNotice(res.message);
      setStep("otp");
    } catch (err) {
      if (err instanceof ApiError && (err.data.password || err.data.confirm_password)) {
        setPasswordError(err.message);
        document.getElementById("password")?.focus();
      } else {
        setError(err instanceof ApiError ? err.message : "Could not send verification code.");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const cleanEmail = email.trim().toLowerCase();
    if (!/^[a-z0-9._%+\-]+@aau\.edu\.et$/.test(cleanEmail)) {
      setError(
        isAm
          ? "እባክዎ ትክክለኛ @aau.edu.et ኢሜይል ያስገቡ።"
          : "Please enter a valid @aau.edu.et email address."
      );
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest<{ message: string }>("/auth/verify-otp/", {
        method: "POST",
        body: JSON.stringify({ email: cleanEmail, otp_code: otpCode }),
      });
      setNotice(res.message);
      setStep("done");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Verification failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleResend = async () => {
    setError(null);
    setNotice(null);
    const cleanEmail = email.trim().toLowerCase();
    if (!/^[a-z0-9._%+\-]+@aau\.edu\.et$/.test(cleanEmail)) {
      setError(
        isAm
          ? "መጀመሪያ ትክክለኛ @aau.edu.et ኢሜይል ያስገቡ።"
          : "Enter your @aau.edu.et email first."
      );
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest<{ message: string }>("/auth/resend-otp/", {
        method: "POST",
        body: JSON.stringify({ email: cleanEmail, purpose: "REGISTRATION" }),
      });
      setNotice(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not resend code.");
    } finally {
      setBusy(false);
    }
  };

  const roleOptions: Array<{ key: "STUDENT" | "INSTRUCTOR" | "DEPT_ADMIN"; en: string; am: string }> = [
    { key: "STUDENT", en: "Student", am: "ተማሪ" },
    { key: "INSTRUCTOR", en: "Instructor", am: "መምህር" },
    { key: "DEPT_ADMIN", en: "Dept Admin", am: "አስተዳዳሪ" },
  ];

  return (
    <>
      <SiteHeader />
      <main className="auth-shell auth-shell-stack">
        <div className="auth-card auth-card-wide">
          <div className="auth-header">
            <div className="auth-mark" aria-hidden="true">
              {step === "done" ? (
                <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#ffffff" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <polyline points="20 6 9 17 4 12" />
                </svg>
              ) : (
                <svg width="20" height="20" viewBox="0 0 64 64">
                  <path
                    d="M14 50L32 10L50 50"
                    fill="none"
                    stroke="#ffffff"
                    strokeWidth="6"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                  <path d="M21 38H43" stroke="#ffffff" strokeWidth="6" strokeLinecap="round" />
                </svg>
              )}
            </div>

            {step !== "done" && (
              <div className="auth-steps" aria-label="Registration steps">
                <span className={`auth-step-pill ${step === "register" ? "is-active" : ""}`}>
                  {isAm ? "1. መረጃ" : "1. Details"}
                </span>
                <span style={{ color: "var(--color-hairline)" }}>·</span>
                <span className={`auth-step-pill ${step === "otp" ? "is-active" : ""}`}>
                  {isAm ? "2. ኢሜይል ማረጋገጫ" : "2. Verify email"}
                </span>
              </div>
            )}

            <h1 className="auth-title">
              {step === "register"
                ? isAm
                  ? "ወደ AAU ጥያቄና መልስ ይቀላቀሉ"
                  : "Join AAU Campus Q&A"
                : step === "otp"
                ? isAm
                  ? "ኢሜይልዎን ያረጋግጡ"
                  : "Check your inbox"
                : isAm
                ? "ማረጋገጫ ተጠናቅቋል"
                : "You're verified"}
            </h1>
            {step !== "register" && (
              <p className="auth-subtitle">
                {step === "otp"
                  ? isAm
                    ? `ወደ ${email || "የAAU ኢሜይልዎ"} የተላከውን ባለ 6 አሃዝ ኮድ ያስገቡ።`
                    : `Enter the 6-digit code sent to ${email || "your @aau.edu.et inbox"}.`
                  : isAm
                  ? "ኢሜይልዎ በተሳካ ሁኔታ ተረጋግጧል።"
                  : "Your @aau.edu.et email is confirmed."}
              </p>
            )}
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

          {step === "register" && (
            <form onSubmit={handleRegister}>
              <div className="field-group">
                <span className="field-label" id="role-label">
                  {isAm ? "ሚና" : "I am a"}
                </span>
                <div className="auth-segmented" role="radiogroup" aria-labelledby="role-label">
                  {roleOptions.map((opt) => (
                    <button
                      key={opt.key}
                      type="button"
                      role="radio"
                      aria-checked={role === opt.key}
                      className={`auth-segment-btn ${role === opt.key ? "is-active" : ""}`}
                      onClick={() => setRole(opt.key)}
                    >
                      {isAm ? opt.am : opt.en}
                    </button>
                  ))}
                </div>
                {role !== "STUDENT" && (
                  <span className="field-hint">
                    {isAm
                      ? "ኢሜይልዎ ከተረጋገጠ በኋላ የአስተዳዳሪ ማጽደቂያ ያስፈልጋል።"
                      : "Requires administrator approval after email verification."}
                  </span>
                )}
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="full_name">
                  {isAm ? "ሙሉ ስም" : "Full name"}
                </label>
                <input
                  id="full_name"
                  name="full_name"
                  type="text"
                  autoComplete="name"
                  enterKeyHint="next"
                  placeholder={isAm ? "አበበ ከበደ" : "Abebe Kebede"}
                  required
                  minLength={3}
                  maxLength={100}
                  className="text-input"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                />
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="email">
                  {isAm ? "የAAU ኢሜይል" : "AAU Email"}
                </label>
                <input
                  id="email"
                  name="email"
                  type="email"
                  autoComplete="username"
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  enterKeyHint="next"
                  placeholder="Your AAU email (@aau.edu.et)"
                  required
                  className="text-input"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>

              <div className={role === "STUDENT" ? "inline-grid-2" : undefined}>
                <div className="field-group">
                  <label className="field-label" htmlFor="department_id">
                    {isAm ? "ክፍል" : "Department"}
                  </label>
                  <select
                    id="department_id"
                    name="department_id"
                    required
                    className="select-input"
                    value={departmentId}
                    onChange={(e) => setDepartmentId(e.target.value)}
                  >
                    {departments.length === 0 ? (
                      <option value="1">School of Information Science</option>
                    ) : (
                      departments.map((d) => (
                        <option key={d.department_id} value={d.department_id}>
                          {d.department_name}
                        </option>
                      ))
                    )}
                  </select>
                </div>

                {role === "STUDENT" && (
                  <div className="field-group">
                    <label className="field-label" htmlFor="year_level">
                      {isAm ? "የዓመት ደረጃ" : "Year"}
                    </label>
                    <select
                      id="year_level"
                      name="year_level"
                      required
                      className="select-input"
                      value={yearLevel}
                      onChange={(e) => setYearLevel(e.target.value)}
                    >
                      <option value="1ST">{isAm ? "1ኛ ዓመት" : "1st Year"}</option>
                      <option value="2ND">{isAm ? "2ኛ ዓመት" : "2nd Year"}</option>
                      <option value="3RD">{isAm ? "3ኛ ዓመት" : "3rd Year"}</option>
                      <option value="4TH">{isAm ? "4ኛ ዓመት" : "4th Year"}</option>
                      <option value="PG">{isAm ? "ድህረ ምረቃ" : "Postgraduate"}</option>
                    </select>
                  </div>
                )}
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="password">
                  {isAm ? "የይለፍ ቃል" : "Password"}
                </label>
                {passwordError && (
                  <div className="alert alert-error" role="alert" style={{ marginBlockEnd: 6, padding: "8px 12px", fontSize: 13.5 }}>
                    {passwordError}
                  </div>
                )}
                <div className="auth-input-wrap">
                  <input
                    id="password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="new-password"
                    enterKeyHint="next"
                    required
                    className="text-input"
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      if (passwordError) setPasswordError(null);
                    }}
                    aria-describedby="pw-hint"
                  />
                  <button
                    type="button"
                    className="auth-pw-toggle"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    aria-pressed={showPassword}
                    onClick={() => setShowPassword((v) => !v)}
                  >
                    <PasswordToggleIcon visible={showPassword} />
                  </button>
                </div>
                <span id="pw-hint" className="field-hint">
                  {isAm ? "ቢያንስ 6 ቁምፊዎች።" : "At least 6 characters."}
                </span>
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="confirm_password">
                  {isAm ? "የይለፍ ቃል ያረጋግጡ" : "Confirm password"}
                </label>
                <div className="auth-input-wrap">
                  <input
                    id="confirm_password"
                    name="confirm_password"
                    type={showConfirmPassword ? "text" : "password"}
                    autoComplete="new-password"
                    enterKeyHint="done"
                    required
                    className="text-input"
                    value={confirmPassword}
                    onChange={(e) => {
                      setConfirmPassword(e.target.value);
                      if (passwordError) setPasswordError(null);
                    }}
                  />
                  <button
                    type="button"
                    className="auth-pw-toggle"
                    aria-label={showConfirmPassword ? "Hide confirm password" : "Show confirm password"}
                    aria-pressed={showConfirmPassword}
                    onClick={() => setShowConfirmPassword((v) => !v)}
                  >
                    <PasswordToggleIcon visible={showConfirmPassword} />
                  </button>
                </div>
              </div>

              <button type="submit" className="btn btn-primary auth-submit" disabled={busy}>
                {busy
                  ? isAm
                    ? "በመላክ ላይ…"
                    : "Sending code…"
                  : isAm
                  ? "የማረጋገጫ ኮድ ላክ"
                  : "Send verification code"}
              </button>

              <div className="auth-footer">
                <button
                  type="button"
                  className="auth-inline-link"
                  onClick={() => {
                    setError(null);
                    setNotice(null);
                    setStep("otp");
                  }}
                >
                  {isAm ? "ኮድ ቀድሞውኑ አለኝ →" : "Already have a verification code?"}
                </button>
                <span>
                  {isAm ? "ቀድሞውኑ ተረጋግጠዋል? " : "Already verified? "}
                  <Link href={loginHref} className="auth-inline-link" style={{ fontWeight: 600 }}>
                    {isAm ? "ይግቡ" : "Sign in"}
                  </Link>
                </span>
              </div>
            </form>
          )}

          {step === "otp" && (
            <form onSubmit={handleVerifyOtp}>
              <div className="alert alert-info" style={{ fontSize: 13.5 }}>
                {isAm
                  ? "ባለ 6 አሃዝ ኮዱ በ10 ደቂቃ ውስጥ ያበቃል። ካላገኙት Spam/Junk ማህደርዎን ይፈትሹ።"
                  : "Codes expire in 10 minutes. Check your Spam or Junk folder if you don't see it."}
              </div>

              {!email.trim() && (
                <div className="field-group">
                  <label className="field-label" htmlFor="otp_email">
                    {isAm ? "የAAU ኢሜይል" : "AAU Email"}
                  </label>
                  <input
                    id="otp_email"
                    type="email"
                    autoComplete="username"
                    spellCheck={false}
                    required
                    placeholder="Your AAU email (@aau.edu.et)"
                    className="text-input"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
              )}

              <div className="field-group">
                <label className="field-label" htmlFor="otp_code">
                  {isAm ? "ባለ 6 አሃዝ ኮድ" : "6-digit code"}
                </label>
                <input
                  id="otp_code"
                  name="otp_code"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  enterKeyHint="done"
                  pattern="\d{6}"
                  maxLength={6}
                  placeholder="••••••"
                  required
                  className="text-input otp-input"
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                />
              </div>

              <button type="submit" className="btn btn-primary auth-submit" disabled={busy}>
                {busy
                  ? isAm
                    ? "በማረጋገጥ ላይ…"
                    : "Verifying…"
                  : isAm
                  ? "ኢሜይል አረጋግጥ"
                  : "Verify email"}
              </button>

              <div className="auth-footer">
                <button
                  type="button"
                  className="auth-inline-link"
                  disabled={busy}
                  onClick={handleResend}
                >
                  {isAm ? "ኮድ እንደገና ላክ" : "Resend verification code"}
                </button>
                <button
                  type="button"
                  className="auth-inline-link"
                  onClick={() => {
                    setError(null);
                    setNotice(null);
                    setStep("register");
                  }}
                >
                  ← {isAm ? "ተመለስ" : "Back to details"}
                </button>
              </div>
            </form>
          )}

          {step === "done" && (
            <div>
              {requiresApproval && (
                <div className="alert alert-info" style={{ fontSize: 13.5 }}>
                  {isAm
                    ? "የሰራተኛ መለያዎች በስርዓት አስተዳዳሪ እስኪጸድቁ ድረስ በመጠባበቅ ላይ ይቆያሉ።"
                    : "Staff accounts stay pending until a System Administrator approves them."}
                </div>
              )}
              <Link href={loginHref} className="btn btn-primary auth-submit">
                {isAm ? "ወደ መግቢያ ሂድ" : "Go to sign in"}
              </Link>
            </div>
          )}
        </div>

        {step === "register" && (
          <section className="auth-card auth-card-wide" aria-labelledby="guide-title">
            <h2 id="guide-title" className="guide-title">
              {isAm ? "እንዴት ነው የሚሠራው?" : "How it works"}
            </h2>
            <GuideContent />
          </section>
        )}
      </main>
    </>
  );
}
