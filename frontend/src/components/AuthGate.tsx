"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { useAuth } from "@/lib/auth";
// Loaded at startup so it hears the browser's back button before the router does.
import "@/lib/listMemory";
import { isPublicPath } from "@/lib/routes";

export function AuthGate({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const isPublic = isPublicPath(pathname);

  useEffect(() => {
    if (!loading && !user && !isPublic) {
      router.replace(`/register?next=${encodeURIComponent(pathname + window.location.search)}`);
    }
  }, [loading, user, isPublic, router]);

  if (isPublic) {
    return <>{children}</>;
  }

  if (loading || !user) {
    return null;
  }

  return <>{children}</>;
}
