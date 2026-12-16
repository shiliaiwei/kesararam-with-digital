import { createHmac, randomBytes } from "node:crypto";
import { SignJWT } from "jose";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { generateProfileToken, verifyProfileToken } from "@/lib/signed-profile-url";
import { signToken, verifyToken } from "@/lib/auth";

const profile = { memberId: "proptest_member", imageUrl: "https://example.com/profile.png" };

beforeEach(() => {
  vi.stubEnv("JWT_SECRET", randomBytes(32).toString("hex"));
  vi.stubEnv("PROFILE_TOKEN_SECRET", undefined);
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("profile token isolation", () => {
  it("issues and verifies a profile token using a derived key", async () => {
    const token = await generateProfileToken(profile.memberId, profile.imageUrl);
    expect(await verifyProfileToken(token)).toEqual(profile);
    expect(await verifyToken(token)).toBeNull();
  });

  it("supports a dedicated profile secret without the session secret", async () => {
    vi.stubEnv("JWT_SECRET", undefined);
    vi.stubEnv("PROFILE_TOKEN_SECRET", randomBytes(32).toString("hex"));
    const token = await generateProfileToken(profile.memberId, profile.imageUrl);
    expect(await verifyProfileToken(token)).toEqual(profile);
  });

  it("rejects a login session as a profile token", async () => {
    const token = await signToken({
      id: 1, email: "proptest_profile@example.com", name: "proptest_profile", role: "admin",
    });
    expect(await verifyProfileToken(token)).toBeNull();
  });

  it("refuses to sign when no secret is configured", async () => {
    vi.stubEnv("JWT_SECRET", undefined);
    vi.stubEnv("PROFILE_TOKEN_SECRET", undefined);
    await expect(generateProfileToken(profile.memberId, profile.imageUrl)).rejects.toThrow("not configured");
    expect(await verifyProfileToken("invalid")).toBeNull();
  });

  it("refuses a blank configured secret", async () => {
    vi.stubEnv("PROFILE_TOKEN_SECRET", "   ");
    await expect(generateProfileToken(profile.memberId, profile.imageUrl)).rejects.toThrow("not configured");
  });

  it.each([
    { memberId: 123, imageUrl: profile.imageUrl },
    { memberId: profile.memberId, imageUrl: null },
    { memberId: "", imageUrl: profile.imageUrl },
  ])("rejects malformed profile claims %j", async (payload) => {
    const key = createHmac("sha256", process.env.JWT_SECRET!)
      .update("Kesararam With Digital profile tokens").digest();
    const token = await new SignJWT(payload)
      .setProtectedHeader({ alg: "HS256" })
      .setIssuer("kesararamwithdigital:profile")
      .setAudience("kesararamwithdigital:profile-image")
      .setIssuedAt()
      .setExpirationTime("1h")
      .sign(key);
    expect(await verifyProfileToken(token)).toBeNull();
  });

  it("requires the profile issuer and audience", async () => {
    const key = createHmac("sha256", process.env.JWT_SECRET!)
      .update("Kesararam With Digital profile tokens").digest();
    const token = await new SignJWT(profile)
      .setProtectedHeader({ alg: "HS256" })
      .setIssuedAt()
      .setExpirationTime("1h")
      .sign(key);
    expect(await verifyProfileToken(token)).toBeNull();
  });
});
