import { NextResponse } from "next/server";
import { getSession } from "@/lib/auth";

export async function getDiagnosticAccessError(
  { developmentOnly = true, allowStaff = false }:
  { developmentOnly?: boolean; allowStaff?: boolean } = {},
): Promise<NextResponse | null> {
  const headers = { "Cache-Control": "no-store" };

  if (developmentOnly && process.env.NODE_ENV === "production") {
    return NextResponse.json({ error: "Not found" }, { status: 404, headers });
  }

  const session = await getSession();
  if (!session) {
    return NextResponse.json({ error: "Not authenticated" }, { status: 401, headers });
  }
  if (session.role !== "admin" && !(allowStaff && session.role === "staff")) {
    return NextResponse.json({ error: "Forbidden" }, { status: 403, headers });
  }

  return null;
}
