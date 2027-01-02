import { NextRequest, NextResponse } from "next/server";

import { isPublicPath } from "@/lib/routes";

const AUTH_COOKIE_NAME = "campus_qa_session";

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  if (isPublicPath(pathname)) {
    return NextResponse.next();
  }

  const hasSessionCookie = Boolean(request.cookies.get(AUTH_COOKIE_NAME)?.value);
  if (!hasSessionCookie) {
    const url = request.nextUrl.clone();
    url.pathname = "/register";
    url.search = `?next=${encodeURIComponent(pathname + request.nextUrl.search)}`;
    return NextResponse.redirect(url);
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    "/((?!api/|media/|_next/|manifest\\.webmanifest|sw\\.js|icon\\.svg|robots\\.txt|guide\\.mp4|guide\\.jpg|favicon\\.ico).*)",
  ],
};
