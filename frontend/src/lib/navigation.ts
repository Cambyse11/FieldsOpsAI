/** Only same-app paths: `?next=https://evil.example` must not become an open redirect. */
export function safeNext(value: string | null): string {
  return value && value.startsWith("/") && !value.startsWith("//") && !value.startsWith("/\\")
    ? value
    : "/";
}
