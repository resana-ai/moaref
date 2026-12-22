import { NextResponse } from "next/server";
import { api } from "@/lib/api/client";

/** Downloads a payroll file through a short-lived link (sign-in required; never sent as an attachment). */
export async function GET(_: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { data, response } = await (
    await api()
  ).GET("/v1/payroll-batches/{batch_id}/file", {
    params: { path: { batch_id: id } },
  });
  if (!data) return new NextResponse(null, { status: response.status === 401 ? 401 : 404 });
  return NextResponse.redirect(data.url, { headers: { "Cache-Control": "no-store" } });
}
