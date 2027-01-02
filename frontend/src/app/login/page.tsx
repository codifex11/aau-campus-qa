"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PasswordToggleIcon } from "@/components/PasswordToggleIcon";
import { GuideButton } from "@/components/Guide";
import { SiteHeader } from "@/components/SiteHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { type AppUser, useAuth } from "@/lib/auth";
import { safeNext } from "@/lib/routes";

export default function LoginPage() {
  const { locale, setSession } = useAuth();
  const router = useRouter();
  const isAm = locale === "am";

  const [mode, setMode] = useState<"login" | "forgot" | "reset">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [passwordError, setPasswordError] = useState<string | null>(null);

  const [otpCode, setOtpCode] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setPasswordError(null);
    setNotice(null);
    const cleanEmail = email.trim().toLowerCase();
    setBusy(true);
    try {
      const res = await apiRequest<{ user: AppUser }>("/auth/login/", {
        method: "POST",
        body: JSON.stringify({ email: cleanEmail, password, remember_me: rememberMe }),
      });
      setSession(res.user);
      const next = safeNext(new URLSearchParams(window.location.search).get("next"));
      router.push(next ?? (res.user.role === "SYSTEM_ADMIN" ? "/admin/users" : "/questions"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to sign in.");
    } finally {
      setBusy(false);
    }
  };

  const handleForgot = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const cleanEmail = email.trim().toLowerCase();
    setEmail(cleanEmail);
    setBusy(true);
    try {
      const res = await apiRequest<{ message: string }>("/auth/forgot-password/", {
        method: "POST",
        body: JSON.stringify({ email: cleanEmail }),
      });
      setNotice(res.message);
      setMode("reset");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not send reset code.");
    } finally {
      setBusy(false);
    }
  };

  const handleReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setPasswordError(null);
    setNotice(null);
    if (newPassword.length < 6) {
      setPasswordError(
        isAm ? "የይለፍ ቃል ቢያንስ 6 ቁምፊዎች መሆን አለበት።" : "Password must be at least 6 characters long."
      );
      document.getElementById("new-password")?.focus();
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError(isAm ? "የይለፍ ቃሎቹ አይመሳሰሉም።" : "Passwords do not match.");
      document.getElementById("new-password")?.focus();
      return;
    }
    const cleanEmail = email.trim().toLowerCase();
    setBusy(true);
    try {
      const res = await apiRequest<{ message: string }>("/auth/reset-password/", {
        method: "POST",
        body: JSON.stringify({
          email: cleanEmail,
          otp_code: otpCode,
          new_password: newPassword,
          confirm_password: confirmPassword,
        }),
      });
      setNotice(res.message);
      setPassword("");
      setOtpCode("");
      setNewPassword("");
      setConfirmPassword("");
      setMode("login");
    } catch (err) {
      if (err instanceof ApiError && (err.data.new_password || err.data.confirm_password)) {
        setPasswordError(err.message);
        document.getElementById("new-password")?.focus();
      } else {
        setError(err instanceof ApiError ? err.message : "Password reset failed.");
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <SiteHeader />
      <main className="auth-shell">
        <div className="auth-card">
          <div className="auth-header">
            <div className="auth-mark" aria-hidden="true">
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
            </div>
            <h1 className="auth-title">
              {mode === "login"
                ? isAm
                  ? "ይግቡ"
                  : "Sign in"
                : mode === "forgot"
                ? isAm
                  ? "የይለፍ ቃል ዳግም ያስጀምሩ"
                  : "Reset password"
                : isAm
                ? "አዲስ የይለፍ ቃል ያስገቡ"
                : "Set new password"}
            </h1>
            <p className="auth-subtitle">
              {mode === "login"
                ? isAm
                  ? "AAU የካምፓስ ጥያቄና መልስ"
                  : "AAU Campus Q&A"
                : mode === "forgot"
                ? isAm
                  ? "ባለ 6 አሃዝ ኮድ ወደ @aau.edu.et ኢሜይልዎ እንልካለን።"
                  : "Enter your @aau.edu.et email to receive a 6-digit code."
                : isAm
                ? `ወደ ${email || "ኢሜይልዎ"} የተላከውን ኮድ ያስገቡ።`
                : `Enter the code sent to ${email || "your inbox"}.`}
            </p>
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

          {mode === "login" && (
            <form onSubmit={handleLogin}>
              <div className="field-group">
                <label className="field-label" htmlFor="login-email">
                  {isAm ? "ኢሜይል" : "Email"}
                </label>
                <input
                  id="login-email"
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

              <div className="field-group">
                <div className="auth-label-row">
                  <label className="field-label" htmlFor="login-password">
                    {isAm ? "የይለፍ ቃል" : "Password"}
                  </label>
                  <button
                    type="button"
                    className="auth-inline-link"
                    onClick={() => {
                      setError(null);
                      setNotice(null);
                      setMode("forgot");
                    }}
                  >
                    {isAm ? "ረሱት?" : "Forgot password?"}
                  </button>
                </div>
                <div className="auth-input-wrap">
                  <input
                    id="login-password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    enterKeyHint="done"
                    required
                    className="text-input"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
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
              </div>

              <label className="checkbox-row" style={{ fontSize: 14, minBlockSize: 30, marginBlockEnd: 10 }}>
                <input
                  type="checkbox"
                  checked={rememberMe}
                  onChange={(e) => setRememberMe(e.target.checked)}
                />
                <span>{isAm ? "አስታውሰኝ (14 ቀናት)" : "Keep me signed in for 14 days"}</span>
              </label>

              <button type="submit" className="btn btn-primary auth-submit" disabled={busy}>
                {busy ? (isAm ? "በመግባት ላይ…" : "Signing in…") : isAm ? "ግባ" : "Sign in"}
              </button>

              <div className="auth-footer">
                <span>
                  {isAm ? "አዲስ ነዎት? " : "First time here? "}
                  <Link href="/register" className="auth-inline-link" style={{ fontWeight: 600 }}>
                    {isAm ? "በAAU ኢሜይል ይቀላቀሉ" : "Sign up with your AAU email"}
                  </Link>
                </span>
                <GuideButton className="auth-inline-link" label={isAm ? "እንዴት ነው የሚሠራው?" : "How it works"} />
              </div>
            </form>
          )}

          {mode === "forgot" && (
            <form onSubmit={handleForgot}>
              <div className="field-group">
                <label className="field-label" htmlFor="forgot-email">
                  {isAm ? "የAAU ኢሜይል" : "AAU Email"}
                </label>
                <input
                  id="forgot-email"
                  name="email"
                  type="email"
                  autoComplete="username"
                  spellCheck={false}
                  enterKeyHint="done"
                  placeholder="Your AAU email (@aau.edu.et)"
                  required
                  className="text-input"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
              <button type="submit" className="btn btn-primary auth-submit" disabled={busy}>
                {busy ? (isAm ? "በመላክ ላይ…" : "Sending code…") : isAm ? "ኮድ ላክ" : "Send reset code"}
              </button>
              <div className="auth-footer">
                <button
                  type="button"
                  className="auth-inline-link"
                  onClick={() => {
                    setError(null);
                    setNotice(null);
                    setMode("login");
                  }}
                >
                  ← {isAm ? "ወደ መግቢያ ተመለስ" : "Back to sign in"}
                </button>
              </div>
            </form>
          )}

          {mode === "reset" && (
            <form onSubmit={handleReset}>
              <div className="field-group">
                <label className="field-label" htmlFor="reset-otp">
                  {isAm ? "ባለ 6 አሃዝ ኮድ" : "6-digit code"}
                </label>
                <input
                  id="reset-otp"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  enterKeyHint="next"
                  pattern="\d{6}"
                  maxLength={6}
                  required
                  className="text-input otp-input"
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                />
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="new-password">
                  {isAm ? "አዲስ የይለፍ ቃል" : "New password"}
                </label>
                {passwordError && (
                  <div className="alert alert-error" role="alert" style={{ marginBlockEnd: 6, padding: "8px 12px", fontSize: 13.5 }}>
                    {passwordError}
                  </div>
                )}
                <div className="auth-input-wrap">
                  <input
                    id="new-password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="new-password"
                    enterKeyHint="next"
                    required
                    className="text-input"
                    value={newPassword}
                    onChange={(e) => {
                      setNewPassword(e.target.value);
                      if (passwordError) setPasswordError(null);
                    }}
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
                <span className="field-hint">
                  {isAm ? "ቢያንስ 6 ቁምፊዎች።" : "At least 6 characters."}
                </span>
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="confirm-new-password">
                  {isAm ? "አዲስ የይለፍ ቃል ያረጋግጡ" : "Confirm new password"}
                </label>
                <div className="auth-input-wrap">
                  <input
                    id="confirm-new-password"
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
                {busy ? (isAm ? "በማስቀመጥ ላይ…" : "Updating…") : isAm ? "የይለፍ ቃል ቀይር" : "Update password"}
              </button>
              <div className="auth-footer">
                <button
                  type="button"
                  className="auth-inline-link"
                  onClick={() => {
                    setError(null);
                    setNotice(null);
                    setMode("login");
                  }}
                >
                  ← {isAm ? "ወደ መግቢያ ተመለስ" : "Back to sign in"}
                </button>
              </div>
            </form>
          )}
        </div>
      </main>
    </>
  );
}
