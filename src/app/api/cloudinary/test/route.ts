import { NextResponse } from "next/server";
import { v2 as cloudinary } from "cloudinary";
import { getDiagnosticAccessError } from "@/lib/diagnostic-access";

export async function GET() {
  const accessError = await getDiagnosticAccessError({ developmentOnly: false, allowStaff: true });
  if (accessError) return accessError;

  const headers = { "Cache-Control": "no-store" };
  const cloudName = process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME;
  const apiKey = process.env.CLOUDINARY_API_KEY;
  const apiSecret = process.env.CLOUDINARY_API_SECRET;

  if (!cloudName || !apiKey || !apiSecret) {
    return NextResponse.json({
      success: false,
      error: "Media service is unavailable",
      details: "Media service configuration is incomplete",
    }, { status: 503, headers });
  }

  try {
    cloudinary.config({ cloud_name: cloudName, api_key: apiKey, api_secret: apiSecret });
    await cloudinary.api.ping();

    return NextResponse.json({
      success: true,
      connection: "OK",
      message: "Cloudinary connection successful",
    }, { headers });
  } catch {
    return NextResponse.json({
      success: false,
      error: "Failed to connect to media service",
      details: "Please try again later",
    }, { status: 502, headers });
  }
}
