import { cookies } from "next/headers";
import { ApiError, handoffApi, packagesApi } from "../../../../../lib/api";
export async function GET(
  _: Request,
  { params }: { params: Promise<{ id: string; kind: string }> },
) {
  const token = (await cookies()).get("jody_session")?.value;
  if (!token) return new Response(null, { status: 401 });
  const { id, kind } = await params;
  const headers = {
    "Cache-Control": "private, no-store",
    "Referrer-Policy": "no-referrer",
  };
  try {
    const m = await handoffApi.material(token, id);
    if (
      kind === "open" &&
      m.channel === "portal" &&
      m.destination.startsWith("https://")
    )
      return new Response(null, {
        status: 303,
        headers: { ...headers, Location: m.destination },
      });
    if (kind === "letter" && m.cover_letter)
      return new Response(m.cover_letter, {
        headers: {
          ...headers,
          "Content-Type": "text/plain; charset=utf-8",
          "Content-Disposition": 'attachment; filename="cover-letter.txt"',
          "X-Content-Type-Options": "nosniff",
        },
      });
    if (kind !== "resume") return new Response(null, { status: 404 });
    const pdf = await packagesApi.file(token, m.package_id, "pdf");
    return new Response(pdf.body, {
      headers: {
        ...headers,
        "Content-Type": "application/pdf",
        "Content-Disposition": 'attachment; filename="resume.pdf"',
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch (e) {
    return new Response(
      e instanceof ApiError ? e.message : "Handoff unavailable.",
      { status: e instanceof ApiError ? e.status : 503, headers },
    );
  }
}
