import { cookies } from "next/headers";

export async function saveSession(session: { token: string; max_age: number }) {
  (await cookies()).set("jody_session", session.token, {
    path: "/",
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "strict",
    maxAge: session.max_age,
  });
}
