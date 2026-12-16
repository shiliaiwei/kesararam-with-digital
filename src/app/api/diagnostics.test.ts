import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getSession } from "@/lib/auth";
import type { JWTPayload } from "@/lib/auth";
import { GET as mediaConnection } from "@/app/api/cloudinary/test/route";
import { GET as mediaDebug } from "@/app/api/cloudinary/debug/route";
import { GET as staffMediaDebug } from "@/app/api/staff/media/cloudinary/test/route";
import { GET as databaseDebug } from "@/app/api/debug/db/route";
import { GET as health } from "@/app/api/health/route";
import { GET as categoryImages } from "@/app/api/cloudinary/category-images/route";
import { GET as slideImages } from "@/app/api/cloudinary/slide-images/route";

const mocks = vi.hoisted(() => ({
  config: vi.fn(),
  ping: vi.fn(),
  resources: vi.fn(),
  neon: vi.fn(),
}));

vi.mock("@/lib/auth", () => ({ getSession: vi.fn() }));
vi.mock("cloudinary", () => ({
  v2: { config: mocks.config, api: { ping: mocks.ping, resources: mocks.resources } },
}));
vi.mock("@neondatabase/serverless", () => ({ neon: mocks.neon }));

function session(role: JWTPayload["role"]): JWTPayload {
  return { id: 1, email: "proptest_diagnostics@example.com", name: "proptest_diagnostics", role };
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.stubEnv("NODE_ENV", "development");
  vi.stubEnv("NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME", "proptest_cloud");
  vi.stubEnv("CLOUDINARY_API_KEY", "synthetic_api_identifier");
  vi.stubEnv("CLOUDINARY_API_SECRET", "synthetic_provider_secret");
  vi.mocked(getSession).mockResolvedValue(null);
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

const diagnosticRoutes = [
  ["media connection", mediaConnection],
  ["media debug", mediaDebug],
  ["staff media debug", staffMediaDebug],
  ["database debug", databaseDebug],
] as const;

describe("diagnostic access", () => {
  it.each(diagnosticRoutes)("rejects anonymous access to %s before using credentials", async (_name, handler) => {
    const response = await handler();
    expect(response.status).toBe(401);
    expect(response.headers.get("Cache-Control")).toBe("no-store");
    expect(mocks.config).not.toHaveBeenCalled();
    expect(mocks.ping).not.toHaveBeenCalled();
    expect(mocks.resources).not.toHaveBeenCalled();
    expect(mocks.neon).not.toHaveBeenCalled();
  });

  it.each(diagnosticRoutes)("rejects student and teacher access to %s", async (_name, handler) => {
    for (const role of ["student", "teacher"] as const) {
      vi.mocked(getSession).mockResolvedValue(session(role));
      expect((await handler()).status).toBe(403);
    }
    expect(mocks.config).not.toHaveBeenCalled();
    expect(mocks.neon).not.toHaveBeenCalled();
  });

  it.each([
    ["media debug", mediaDebug],
    ["staff media debug", staffMediaDebug],
    ["database debug", databaseDebug],
  ] as const)("keeps %s disabled in production", async (_name, handler) => {
    vi.stubEnv("NODE_ENV", "production");
    vi.mocked(getSession).mockResolvedValue(session("admin"));
    expect((await handler()).status).toBe(404);
    expect(getSession).not.toHaveBeenCalled();
    expect(mocks.config).not.toHaveBeenCalled();
    expect(mocks.neon).not.toHaveBeenCalled();
  });

  it.each(["staff", "admin"] as const)("allows %s to check media connectivity without listing assets", async (role) => {
    vi.stubEnv("NODE_ENV", "production");
    vi.mocked(getSession).mockResolvedValue(session(role));
    mocks.ping.mockResolvedValue({ status: "ok" });
    const response = await mediaConnection();
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ success: true, connection: "OK", message: "Cloudinary connection successful" });
    expect(mocks.ping).toHaveBeenCalledOnce();
    expect(mocks.resources).not.toHaveBeenCalled();
  });

  it.each([
    ["media connection", mediaConnection, 502],
    ["media debug", mediaDebug, 500],
    ["staff media debug", staffMediaDebug, 500],
  ] as const)("does not return or log provider error details from %s", async (_name, handler, status) => {
    vi.mocked(getSession).mockResolvedValue(session("admin"));
    const marker = "synthetic private provider detail";
    mocks.ping.mockRejectedValue(new Error(marker));
    mocks.resources.mockRejectedValue(new Error(marker));
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    const response = await handler();
    expect(response.status).toBe(status);
    expect(await response.text()).not.toContain(marker);
    expect(logged).not.toHaveBeenCalled();
  });

  it("returns a generic health response without configuration details", async () => {
    expect(await (await health()).json()).toEqual({ status: "ok" });
  });

  it.each([
    ["category images", categoryImages],
    ["slide images", slideImages],
  ] as const)("keeps provider errors private in the public %s route", async (_name, handler) => {
    const marker = "synthetic private provider detail";
    mocks.resources.mockRejectedValue(new Error(marker));
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    vi.spyOn(console, "log").mockImplementation(() => {});
    const response = await handler();
    expect(response.status).toBe(500);
    expect(await response.text()).not.toContain(marker);
    expect(JSON.stringify(logged.mock.calls)).not.toContain(marker);
  });
});
