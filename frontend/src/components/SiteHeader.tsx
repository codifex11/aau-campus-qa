"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { dictionaries } from "@/lib/i18n";

export function SiteHeader() {
  const { user, locale, toggleLocale, signOut } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const t = dictionaries[locale];
  const isAm = locale === "am";
  const [unreadCount, setUnreadCount] = useState(0);

  useEffect(() => {
    if (!user) {
      setUnreadCount(0);
      return;
    }
    apiRequest<{ unread_count: number }>("/notifications/")
      .then((res) => setUnreadCount(res.unread_count || 0))
      .catch(() => {});
  }, [user, pathname]);

  const handleSignOut = async () => {
    await signOut();
    router.push("/login");
  };

  return (
    <div className="header-stack">
      <header className="global-nav">
        <div className="global-nav-inner">
          <Link href={user ? "/" : "/register"} className="brand-link">
            <svg width="16" height="16" viewBox="0 0 64 64" aria-hidden="true">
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
            <span>{isAm ? "AAU" : "AAU Q&A"}</span>
          </Link>

          {user ? (
            <nav className="site-nav" aria-label="Primary">
              <button
                className="menu-button"
                type="button"
                aria-controls="site-menu"
                {...({ popoverTarget: "site-menu", popoverTargetAction: "toggle" } as Record<string, string>)}
              >
                {t.nav.menu}
              </button>

              <ul
                id="site-menu"
                className="site-menu"
                {...({ popover: "auto" } as Record<string, string>)}
              >
                <li>
                  <Link
                    href="/questions"
                    aria-current={pathname.startsWith("/questions") ? "page" : undefined}
                  >
                    {t.nav.questions}
                  </Link>
                </li>
                <li>
                  <Link href="/notices" aria-current={pathname === "/notices" ? "page" : undefined}>
                    {isAm ? "ማስታወቂያዎች" : "Notices"}
                  </Link>
                </li>
                <li>
                  <Link
                    href="/hub"
                    aria-current={
                      ["/hub", "/experiences", "/resources", "/forms", "/deadlines", "/planner"].some(
                        (p) => pathname.startsWith(p)
                      )
                        ? "page"
                        : undefined
                    }
                  >
                    {isAm ? "ማዕከል" : "Hub"}
                  </Link>
                </li>
                <li>
                  <Link
                    href="/notifications"
                    aria-current={pathname === "/notifications" ? "page" : undefined}
                  >
                    {isAm ? "ማሳወቂያ" : "Alerts"}
                    {unreadCount > 0 ? ` (${unreadCount})` : ""}
                  </Link>
                </li>
                <li>
                  <Link href="/profile" aria-current={pathname === "/profile" ? "page" : undefined}>
                    {isAm ? "መገለጫ" : "Profile"}
                  </Link>
                </li>
                <li>
                  <Link
                    href="/settings"
                    aria-current={pathname === "/settings" ? "page" : undefined}
                  >
                    {isAm ? "ቅንብሮች" : "Settings"}
                  </Link>
                </li>
                {(user.role === "DEPT_ADMIN" || user.role === "SYSTEM_ADMIN") && (
                  <>
                    <li>
                      <Link
                        href="/admin/moderation"
                        aria-current={pathname === "/admin/moderation" ? "page" : undefined}
                      >
                        {isAm ? "ቁጥጥር" : "Moderation"}
                      </Link>
                    </li>
                    <li>
                      <Link
                        href="/admin/analytics"
                        aria-current={pathname === "/admin/analytics" ? "page" : undefined}
                      >
                        {isAm ? "ትንታኔ" : "Analytics"}
                      </Link>
                    </li>
                    <li>
                      <Link
                        href="/admin/import"
                        aria-current={pathname === "/admin/import" ? "page" : undefined}
                      >
                        {isAm ? "አስገባ" : "Import"}
                      </Link>
                    </li>
                  </>
                )}
                {user.role === "SYSTEM_ADMIN" && (
                  <li>
                    <Link
                      href="/admin/users"
                      aria-current={pathname === "/admin/users" ? "page" : undefined}
                    >
                      {isAm ? "ማጽደቂያዎች" : "Approvals"}
                    </Link>
                  </li>
                )}
              </ul>
            </nav>
          ) : (
            <div />
          )}

          <div className="nav-actions">
            <button type="button" className="btn-lang-nav" onClick={toggleLocale}>
              {t.nav.langToggleLabel}
            </button>
            {user ? (
              <button type="button" className="btn-lang-nav" onClick={handleSignOut}>
                {isAm ? "ውጣ" : "Sign out"}
              </button>
            ) : pathname === "/login" ? (
              <Link href="/register" className="global-nav-link">
                {isAm ? "ተመዝገብ" : "Sign up"}
              </Link>
            ) : (
              <Link href="/login" className="global-nav-link">
                {t.nav.signIn}
              </Link>
            )}
          </div>
        </div>
      </header>
    </div>
  );
}
