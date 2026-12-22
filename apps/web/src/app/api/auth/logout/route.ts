import { NextResponse } from "next/server";
import { ORG_COOKIE, SESSION_COOKIE } from "@/lib/constants";
import { env } from "@/lib/env";
import { discover, publicUrl } from "@/lib/oidc";

/**
 * Signs the person out here and at Resana Core (RP-initiated logout): Core ends its own session and
 * sends the browser back to `APP_URL`, which must be exactly the client's registered
 * `post_logout_redirect_uris` entry (deploy/resana/product.yaml). Core accepts it only with the
 * client's id; without it, Core keeps the person on its own sign-in page.
 */
export async function POST() {
  const { APP_URL, OIDC_CLIENT_ID } = env();
  const { end_session_endpoint } = await discover().catch(() => ({ end_session_endpoint: undefined }));
  const query = new URLSearchParams({ client_id: OIDC_CLIENT_ID, post_logout_redirect_uri: APP_URL });
  const target = end_session_endpoint ? `${publicUrl(end_session_endpoint)}?${query}` : APP_URL;
  const response = NextResponse.redirect(target, { status: 303 });
  response.cookies.delete(SESSION_COOKIE);
  response.cookies.delete(ORG_COOKIE);
  return response;
}
