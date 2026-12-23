/** Only use an operator-configured Core endpoint. No query, credentials or stale fragment. */
export function copilotEndpoint(raw?: string | null): string | null {
  if (!raw) return null;
  try {
    const endpoint = new URL(raw);
    const local = /^(localhost|127\.0\.0\.1|\[::1\]|[a-z0-9-]+\.localhost)$/i.test(endpoint.hostname);
    if (endpoint.protocol !== "https:" && !(local && endpoint.protocol === "http:")) return null;
    if (endpoint.username || endpoint.password || endpoint.search || endpoint.hash) return null;
    return /^\/copilot\/?$/.test(endpoint.pathname) ? endpoint.origin + "/copilot" : null;
  } catch {
    return null;
  }
}

const playbooks = ["moaref_roles", "channel_review"] as const;
export type Playbook = (typeof playbooks)[number];

// Use only explicitly selected public role titles. Reject contact details and path-like values.
export function publicRole(title: string): boolean {
  return (
    title.length <= 100 &&
    /\p{L}/u.test(title) &&
    /^[\p{L}\p{M}\u200c\p{N} +#().&-]+$/u.test(title) &&
    !/\p{N}{4}|\p{L}\.\p{L}{2,}/u.test(title) &&
    (title.match(/\p{N}/gu) ?? []).length < 5
  );
}

export function reviewHref(
  endpoint: string | null,
  org: string | null | undefined,
  locale: string,
  book: Playbook,
  title?: string,
): string | null {
  const base = copilotEndpoint(endpoint);
  if (!base || !org || !/^org_[A-Za-z0-9_-]{3,60}$/.test(org) || !playbooks.includes(book)) return null;
  const url = new URL(base);
  url.search = new URLSearchParams({ org, lang: locale === "fa" ? "fa" : "en", playbook: book }).toString();
  if (title && publicRole(title)) url.hash = new URLSearchParams({ job: title }).toString();
  return url.toString();
}

/** The assistant itself, in the person's organisation. No page data goes into the link. */
export function assistantHref(endpoint: string | null, org: string | null | undefined, locale: string): string | null {
  const base = copilotEndpoint(endpoint);
  if (!base || !org || !/^org_[A-Za-z0-9_-]{3,60}$/.test(org)) return null;
  return `${base}?${new URLSearchParams({ org, lang: locale === "fa" ? "fa" : "en" })}`;
}
