import { cookies } from "next/headers";
import { ApiError, packagesApi } from "../../../../../lib/api";
export async function GET(
  req: Request,
  { params }: { params: Promise<{ id: string; kind: string }> },
) {
  const token = (await cookies()).get("jody_session")?.value;
  if (!token) return new Response(null, { status: 401 });
  const { id, kind } = await params;
  if (kind !== "pdf" && kind !== "tex")
    return new Response(null, { status: 404 });
  try {
    const res = await packagesApi.file(token, id, kind);
    const inline =
      kind === "pdf" && !new URL(req.url).searchParams.has("download");
    return new Response(res.body, {
      headers: {
        "Content-Type": kind === "pdf" ? "application/pdf" : "text/plain",
        "Content-Disposition": `${inline ? "inline" : "attachment"}; filename="resume.${kind}"`,
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "frame-ancestors 'self'",
      },
    });
  } catch (e) {
    return new Response("Artifact unavailable.", {
      status: e instanceof ApiError ? e.status : 503,
      headers: { "Cache-Control": "no-store" },
    });
  }
}
