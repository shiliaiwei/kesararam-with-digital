import { NextRequest, NextResponse } from "next/server";
import { getSession } from "@/lib/auth";

declare global {
  // eslint-disable-next-line no-var
  var __kwdEmailOtpStore: Map<number, { code: string; newEmail: string; expiresAt: number; attempts: number }> | undefined;
}

export async function POST(_request: NextRequest) {
  const session = await getSession();
  if (!session) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  // Email delivery is not configured. Discard previously logged codes without
  // generating another code or changing the account.
  global.__kwdEmailOtpStore?.delete(session.id);

  return NextResponse.json(
    { error: "Email changes are temporarily unavailable." },
    { status: 503 },
  );
}
