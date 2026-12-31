"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { SiteHeader } from "@/components/SiteHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface NotificationItem {
  notification_id: number;
  notification_type: string;
  message: string;
  link_url: string | null;
  is_read: boolean;
  created_at: string;
  telegram_status: string | null;
}

interface NotificationResponse {
  unread_count: number;
  results: NotificationItem[];
}

export default function NotificationsPage() {
  const { user, locale } = useAuth();
  const isAm = locale === "am";

  const [data, setData] = useState<NotificationResponse>({ unread_count: 0, results: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadNotifications = useCallback(async () => {
    if (!user) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const res = await apiRequest<NotificationResponse>("/notifications/");
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load notifications.");
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    void loadNotifications();
  }, [loadNotifications]);

  const markRead = async (id: number) => {
    try {
      await apiRequest(`/notifications/${id}/read/`, { method: "POST" });
      await loadNotifications();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update notification.");
    }
  };

  const markAllRead = async () => {
    try {
      await apiRequest("/notifications/read-all/", { method: "POST" });
      await loadNotifications();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not mark notifications as read.");
    }
  };

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        <div className="container" style={{ maxInlineSize: 820 }}>
          <div className="meta-row" style={{ justifyContent: "space-between", marginBlockEnd: "1rem" }}>
            <div>
              <h1 className="page-title" style={{ marginBlockEnd: 6 }}>
                {isAm ? "ማሳወቂያዎች" : "Notifications"}
              </h1>
              <p className="field-hint">
                {data.unread_count} {isAm ? "ያልተነበቡ" : "unread"}
              </p>
            </div>
            {user && data.unread_count > 0 && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={markAllRead}>
                {isAm ? "ሁሉንም የተነበቡ አድርግ" : "Mark all as read"}
              </button>
            )}
          </div>

          {!user ? (
            <div className="alert alert-info">
              <Link href="/login" className="text-link-coral">
                {isAm ? "ይግቡ" : "Sign in"}
              </Link>{" "}
              {isAm ? "ማሳወቂያዎችዎን ለማየት።" : "to view your notifications."}
            </div>
          ) : error ? (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          ) : loading ? (
            <div className="alert alert-info">{isAm ? "በመጫን ላይ…" : "Loading notifications…"}</div>
          ) : data.results.length === 0 ? (
            <div className="alert alert-info">
              {isAm ? "ምንም ማሳወቂያ የለም።" : "You are all caught up. No notifications yet."}
            </div>
          ) : (
            data.results.map((n) => (
              <article
                key={n.notification_id}
                className={`thread-section ${n.is_read ? "" : "accent-bar-blue"}`}
                style={{
                  marginBlockEnd: "0.75rem",
                }}
              >
                <div className="meta-row" style={{ justifyContent: "space-between", marginBlockEnd: 6 }}>
                  <div className="meta-row">
                    <span className={n.is_read ? "badge-pill" : "badge-coral"}>
                      {n.notification_type.replace("_", " ")}
                    </span>
                    {n.telegram_status && (
                      <span className="badge-pill" title="Telegram delivery status">
                        TG: {n.telegram_status}
                      </span>
                    )}
                    <span className="field-hint">{new Date(n.created_at).toLocaleString()}</span>
                  </div>
                  {!n.is_read && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => markRead(n.notification_id)}
                    >
                      {isAm ? "ተነቧል" : "Mark read"}
                    </button>
                  )}
                </div>
                <p style={{ margin: "0 0 8px" }}>{n.message}</p>
                {n.link_url && (
                  <Link href={n.link_url} className="text-link-coral">
                    {isAm ? "ይመልከቱ →" : "Open →"}
                  </Link>
                )}
              </article>
            ))
          )}
        </div>
      </main>
    </>
  );
}
