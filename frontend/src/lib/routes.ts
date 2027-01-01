const PUBLIC_PATHS = new Set(["/register", "/login"]);

export function isPublicPath(pathname: string) {
  return PUBLIC_PATHS.has(pathname);
}

/** Only same-site paths are accepted, so a crafted link cannot send people elsewhere. */
export function safeNext(value: string | null): string | null {
  if (!value || !value.startsWith("/") || value.startsWith("//") || /[\\\t\r\n]/.test(value)) return null;
  return isPublicPath(value.split("?")[0]) ? null : value;
}
