import Link from "next/link";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { LockKeyhole } from "lucide-react";
import { Brand } from "../../components/identity";
import { LoginForm } from "../../components/forms";
import { api } from "../../lib/api";

import { startGoogle } from "../actions";

export default async function SignIn({
  searchParams,
}: {
  searchParams: Promise<{ error?: string }>;
}) {
  const google = process.env.VERCEL || process.env.JODY_LOGIN_MODE === "google";
  const error = (await searchParams).error;
  const token = (await cookies()).get("jody_session")?.value;
  if (
    token &&
    (await api
      .gate(token)
      .then(() => true)
      .catch(() => false))
  )
    redirect("/workspace");
  const ready = await api
    .ready()
    .then((r) => r.status === "ready")
    .catch(() => false);
  return (
    <main id="main-content" className="signin">
      <div className="signin-brand">
        <Brand />
      </div>
      <section className="panel login">
        <div className="feature-icon">
          <LockKeyhole />
        </div>
        <h1>
          Open your workspace<span>.</span>
        </h1>
        {error && (
          <p role="alert">
            Google sign-in is unavailable. Check the invitation and try again.
          </p>
        )}
        {google ? (
          <form action={startGoogle}>
            <p>Use the Google account on your private invitation.</p>
            <button className="primary">Sign in with Google</button>
          </form>
        ) : (
          <>
            <p className="muted">Use your private owner key to sign in.</p>
            <LoginForm />
          </>
        )}
        <div className="system-note">
          <i className={ready ? "dot" : "dot warn"} />
          {ready ? "Services ready" : "Services unavailable"}
        </div>
      </section>
      <Link href="/">Back to JODY</Link>
    </main>
  );
}
