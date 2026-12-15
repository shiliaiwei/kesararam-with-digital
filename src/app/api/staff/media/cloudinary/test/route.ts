import { NextResponse } from "next/server";
import { v2 as cloudinary } from "cloudinary";
import { getDiagnosticAccessError } from "@/lib/diagnostic-access";

export async function GET() {
  const accessError = await getDiagnosticAccessError({ allowStaff: true });
  if (accessError) return accessError;

  try {
    // Check environment variables
    const config = {
      cloud_name: process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME,
      api_key: process.env.CLOUDINARY_API_KEY ? "SET" : "MISSING",
      api_secret: process.env.CLOUDINARY_API_SECRET ? "SET" : "MISSING",
    };

    cloudinary.config({
      cloud_name: process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME,
      api_key: process.env.CLOUDINARY_API_KEY,
      api_secret: process.env.CLOUDINARY_API_SECRET,
    });

    // Try to fetch resources
    const result = await cloudinary.api.resources({
      type: "upload",
      max_results: 10,
    });

    return NextResponse.json({
      config,
      success: true,
      resourceCount: result.resources?.length || 0,
      resources: result.resources || [],
    }, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json(
      { error: "Cloudinary connection failed" },
      { status: 500, headers: { "Cache-Control": "no-store" } },
    );
  }
}
