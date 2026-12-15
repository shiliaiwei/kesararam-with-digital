import { randomBytes } from "node:crypto";
import { SignJWT } from "jose";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { signToken, verifyToken } from "@/lib/auth";
import { signPending2fa } from "@/lib/twofa";

const account = {
  id: 1,
  email: "proptest_session@example.com",
  name: "proptest_session",
  role: "student" as const,
};

beforeEach(() => {
  vi.stubEnv("JWT_SECRET", randomBytes(32).toString("hex"));
});

afterEach(() => {
  vi.unstubAllEnvs();
});

async function signedPayload(payload: Record<string, unknown>, algorithm = "HS256") {
  return new SignJWT(payload)
    .setProtectedHeader({ alg: algorithm })
    .setIssuedAt()
    .setExpirationTime("1h")
    .sign(new TextEncoder().encode(process.env.JWT_SECRET));
}

describe("session token validation", () => {
  it("accepts an issued session for each supported role", async () => {
    for (const role of ["student", "teacher", "staff", "admin"] as const) {
      const token = await signToken({ ...account, role });
      expect(await verifyToken(token)).toMatchObject({ ...account, role });
    }
  });

  it("rejects a pending second factor token as a session", async () => {
    expect(await verifyToken(await signPending2fa(account.id))).toBeNull();
  });

  it.each([
    { id: "1" },
    { id: 0 },
    { id: 1.5 },
    { role: "owner" },
    { email: null },
    { name: null },
    { scope: "2fa_pending" },
    { avatar: { url: "https://example.com/avatar.png" } },
  ])("rejects invalid session claims %j", async (override) => {
    expect(await verifyToken(await signedPayload({ ...account, ...override }))).toBeNull();
  });

  it("rejects a different signing algorithm even with the correct secret", async () => {
    expect(await verifyToken(await signedPayload(account, "HS512"))).toBeNull();
  });

  it("rejects a signed token without an expiry", async () => {
    const token = await new SignJWT(account)
      .setProtectedHeader({ alg: "HS256" })
      .setIssuedAt()
      .sign(new TextEncoder().encode(process.env.JWT_SECRET));
    expect(await verifyToken(token)).toBeNull();
  });

  it("rejects expired and tampered tokens", async () => {
    const token = await new SignJWT(account)
      .setProtectedHeader({ alg: "HS256" })
      .setIssuedAt()
      .setExpirationTime(Math.floor(Date.now() / 1000) - 1)
      .sign(new TextEncoder().encode(process.env.JWT_SECRET));
    expect(await verifyToken(token)).toBeNull();
    expect(await verifyToken(`${await signToken(account)}invalid`)).toBeNull();
  });
});
