import { NextResponse } from "next/server";
import { api } from "@/lib/api/client";

/** Opens a referral's résumé through a 60-second link (the API audits every view). */
export async function GET(_: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { data, response } = await (
    await api()
  ).GET("/v1/referrals/{referral_id}/resume-url", {
    params: { path: { referral_id: id } },
  });
  if (!data) return new NextResponse(null, { status: response.status === 401 ? 401 : 404 });
  return NextResponse.redirect(data.url, { headers: { "Cache-Control": "no-store" } });
}
