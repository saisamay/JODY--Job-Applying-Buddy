import { cookies } from "next/headers";
import { identityApi } from "../../../../lib/api";
import { saveSession } from "../../../../lib/session";

export async function GET(request: Request) {
  const jar = await cookies(),
    path = "/auth/google/callback";
  const ceremony = jar.get("jody_login_flow")?.value;
  jar.set("jody_login_flow", "", { path, maxAge: 0 });
  const params = new URL(request.url).searchParams;
  const headers = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "Content-Type": "text/html; charset=utf-8",
    "Content-Security-Policy":
      "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
  };
  try {
    if (!ceremony) throw Error();
    await saveSession(
      await identityApi.finish(
        params.get("code") || "",
        params.get("state") || "",
        ceremony,
      ),
    );
    return new Response(
      '<title>Signed in to JODY</title><main><h1>Signed in to JODY</h1><a href="/workspace">Open your workspace</a></main>',
      { headers },
    );
  } catch {
    return new Response(
      '<title>Sign-in unavailable</title><main><h1>Sign-in unavailable</h1><p>Check your invitation or restart sign-in.</p><a href="/signin">Return to sign-in</a></main>',
      { status: 401, headers },
    );
  }
}
