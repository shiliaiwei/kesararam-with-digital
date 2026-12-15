import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getSession } from "@/lib/auth";
import { db } from "@/lib/db";
import { POST as requestChange } from "./request/route";
import { POST as confirmChange } from "./confirm/route";

vi.mock("@/lib/auth", () => ({ getSession: vi.fn() }));
vi.mock("@/lib/db", () => ({
  db: { select: vi.fn(), update: vi.fn() },
}));

const session = {
  id: 42,
  email: "proptest_current@example.test",
  name: "proptest_learner",
  role: "student" as const,
};

function request(path: string) {
  return new NextRequest(`http://localhost/api/user/email-change/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ newEmail: "proptest_new@example.test", code: "135790" }),
  });
}

describe.each([
  ["request", requestChange],
  ["confirm", confirmChange],
] as const)("Email change %s", (path, handler) => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getSession).mockResolvedValue(session);
    delete global.__kwdEmailOtpStore;
  });

  afterEach(() => {
    delete global.__kwdEmailOtpStore;
    vi.restoreAllMocks();
  });

  it("requires authentication", async () => {
    vi.mocked(getSession).mockResolvedValue(null);

    const response = await handler(request(path));

    expect(response.status).toBe(401);
    expect(await response.json()).toEqual({ error: "Unauthorized" });
    expect(global.__kwdEmailOtpStore).toBeUndefined();
    expect(db.select).not.toHaveBeenCalled();
    expect(db.update).not.toHaveBeenCalled();
  });

  it("reports unavailable delivery without persisting or exposing a code", async () => {
    const methods = ["log", "info", "warn", "error", "debug"] as const;
    const logs = methods.map((method) =>
      vi.spyOn(console, method).mockImplementation(() => undefined),
    );

    const response = await handler(request(path));
    const body = await response.json();

    expect(response.status).toBe(503);
    expect(body).toEqual({ error: "Email changes are temporarily unavailable." });
    expect(body).not.toHaveProperty("sent");
    expect(body).not.toHaveProperty("success");
    expect(JSON.stringify(body)).not.toContain(session.email);
    expect(JSON.stringify(body)).not.toContain("proptest_new@example.test");
    expect(JSON.stringify(body)).not.toContain("135790");
    expect(global.__kwdEmailOtpStore).toBeUndefined();
    expect(db.select).not.toHaveBeenCalled();
    expect(db.update).not.toHaveBeenCalled();
    for (const log of logs) expect(log).not.toHaveBeenCalled();
  });

  it("invalidates a previously issued code without changing an account", async () => {
    global.__kwdEmailOtpStore = new Map([
      [session.id, {
        code: "135790",
        newEmail: "proptest_new@example.test",
        expiresAt: Date.now() + 10 * 60 * 1000,
        attempts: 0,
      }],
    ]);
    const saveCode = vi.spyOn(global.__kwdEmailOtpStore, "set");

    const response = await handler(request(path));

    expect(response.status).toBe(503);
    expect(global.__kwdEmailOtpStore.has(session.id)).toBe(false);
    expect(saveCode).not.toHaveBeenCalled();
    expect(db.select).not.toHaveBeenCalled();
    expect(db.update).not.toHaveBeenCalled();
  });
});
