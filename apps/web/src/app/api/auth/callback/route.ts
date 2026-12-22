import { type NextRequest, NextResponse } from "next/server";
import { OIDC_COOKIE, ORG_COOKIE, SESSION_COOKIE } from "@/lib/constants";
import { env } from "@/lib/env";
import { discover, readTokens, safeReturnTo, serverUrl, unseal } from "@/lib/oidc";
import { failedLogin } from "@/lib/sign-in-retry";

interface Pending {
  state: string;
  verifier: string;
  returnTo: string;
}

async function firstOrg(token: string): Promise<string | null> {
  try {
    const response = await fetch(`${env().API_INTERNAL_URL}/v1/me`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!response.ok) return null;
    const me = (await response.json()) as { org_id?: string | null };
    return me.org_id ?? null;
  } catch {
    return null;
  }
}

export async function GET(request: NextRequest) {
  const { APP_URL, OIDC_CLIENT_ID, OIDC_CLIENT_SECRET } = env();
  const pending = await unseal<Pending>(request.cookies.get(OIDC_COOKIE)?.value);
  const code = request.nextUrl.searchParams.get("code");
  if (!pending || !code || request.nextUrl.searchParams.get("state") !== pending.state) {
    return failedLogin(pending?.returnTo);
  }

  const found = await discover().catch(() => undefined);
  if (!found) return failedLogin(pending.returnTo);
  const body = new URLSearchParams({
    grant_type: "authorization_code",
    code,
    redirect_uri: `${APP_URL}/api/auth/callback`,
    client_id: OIDC_CLIENT_ID,
    code_verifier: pending.verifier,
  });
  if (OIDC_CLIENT_SECRET) body.set("client_secret", OIDC_CLIENT_SECRET);
  const tokenResponse = await fetch(serverUrl(found.token_endpoint), {
    method: "POST",
    body,
    cache: "no-store",
    signal: AbortSignal.timeout(10_000),
  }).catch(() => undefined);
  if (!tokenResponse?.ok) return failedLogin(pending.returnTo);
  const tokens = await readTokens(tokenResponse).catch(() => undefined);
  if (!tokens) return failedLogin(pending.returnTo);

  const response = NextResponse.redirect(new URL(safeReturnTo(pending.returnTo), APP_URL));
  const cookie = {
    httpOnly: true,
    secure: APP_URL.startsWith("https://"),
    sameSite: "lax" as const,
    path: "/",
    maxAge: tokens.expires_in ?? 3600,
  };
  response.cookies.set(SESSION_COOKIE, tokens.access_token, cookie);
  // the organisation the person works in here (the first one; a switcher can change it later)
  const org = await firstOrg(tokens.access_token);
  if (org) response.cookies.set(ORG_COOKIE, org, { ...cookie, maxAge: 60 * 60 * 24 * 365 });
  response.cookies.delete({ name: OIDC_COOKIE, path: "/api/auth" });
  return response;
}
