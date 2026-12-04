import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import Link from "next/link";
import { identityApi } from "../../../lib/api";
import { renewSession, revokeDevice } from "../../actions";

export default async function Devices() {
  const token = (await cookies()).get("jody_session")?.value;
  if (!token) redirect("/signin");
  const devices = await identityApi.devices(token).catch(() => null);
  return (
    <main className="signin">
      <section className="panel login">
        <h1>Signed-in devices</h1>
        {devices === null ? (
          <p role="alert">Reload or sign in again to manage sessions.</p>
        ) : (
          <>
            {devices.map((d) => (
              <form action={revokeDevice} key={d.id}>
                <input type="hidden" name="device" value={d.id} />
                <p>
                  Session {d.id.slice(0, 8)} · expires {d.expires}
                </p>
                <button>Revoke session</button>
              </form>
            ))}
            <form action={renewSession}>
              <button>Renew this Google session</button>
            </form>
          </>
        )}
        <Link href="/workspace">Return to workspace</Link>
      </section>
    </main>
  );
}
