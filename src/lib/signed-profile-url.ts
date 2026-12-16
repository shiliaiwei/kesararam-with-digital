import { SignJWT, jwtVerify } from "jose";
import { createHmac } from "node:crypto";

const ISSUER = "kesararamwithdigital:profile";
const AUDIENCE = "kesararamwithdigital:profile-image";

// Read configuration at runtime so builds do not need signing credentials.
function getSecret() {
  const secret = process.env.PROFILE_TOKEN_SECRET || process.env.JWT_SECRET;
  if (!secret?.trim()) {
    throw new Error("Profile token signing is not configured");
  }

  // Derive a separate key even when the deployment shares its root secret.
  return createHmac("sha256", secret).update("Kesararam With Digital profile tokens").digest();
}

export interface ProfileTokenPayload {
  memberId: string;
  imageUrl: string;
}

export async function generateProfileToken(
  memberId: string,
  imageUrl: string
): Promise<string> {
  return new SignJWT({ memberId, imageUrl })
    .setProtectedHeader({ alg: "HS256" })
    .setIssuer(ISSUER)
    .setAudience(AUDIENCE)
    .setIssuedAt()
    .setExpirationTime("1h")
    .sign(getSecret());
}

export async function verifyProfileToken(
  token: string
): Promise<ProfileTokenPayload | null> {
  try {
    const { payload } = await jwtVerify(token, getSecret(), {
      algorithms: ["HS256"],
      issuer: ISSUER,
      audience: AUDIENCE,
      requiredClaims: ["iat", "exp"],
    });
    if (
      typeof payload.memberId !== "string" ||
      !payload.memberId ||
      typeof payload.imageUrl !== "string" ||
      !payload.imageUrl
    ) {
      return null;
    }
    return { memberId: payload.memberId, imageUrl: payload.imageUrl };
  } catch {
    return null;
  }
}
