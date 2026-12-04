"use server";
import { cookies } from "next/headers";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { randomUUID } from "node:crypto";
import {
  identityApi,
  ApiError,
  api,
  candidateApi,
  workspaceApi,
  packagesApi,
  handoffApi,
  type PacketInput,
  type PacketDecision,
  type VaultInput,
  gmailApi,
  mailTools,
  channelApi,
  policyApi,
  type Comparison,
} from "../lib/api";

import { saveSession } from "../lib/session";

function message(error: unknown) {
  return error instanceof ApiError
    ? error.message
    : "Request failed. Please try again.";
}

export async function signIn(
  previous: string,
  form: FormData,
): Promise<string> {
  try {
    const session = await api.login({ key: String(form.get("key") || "") });
    await saveSession(session);
  } catch (error) {
    return message(error);
  }
  redirect("/workspace");
}

export async function signOut(): Promise<string> {
  const jar = await cookies();
  const token = jar.get("jody_session")?.value;
  try {
    if (token) await api.logout(token);
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 401))
      return message(error);
  }
  jar.delete("jody_session");
  redirect("/signin");
}

export async function saveJob(
  previous: string,
  form: FormData,
): Promise<string> {
  const token = (await cookies()).get("jody_session")?.value;
  if (!token) return "Sign in again to save this job.";
  try {
    await api.save(token, {
      description: String(form.get("description") || ""),
      source_url: String(form.get("source_url") || "").trim() || null,
    });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      (await cookies()).delete("jody_session");
      revalidatePath("/workspace");
    }
    return message(error);
  }
  revalidatePath("/workspace");
  return "Job saved.";
}

export async function changePause(
  previous: string,
  form: FormData,
): Promise<string> {
  const token = (await cookies()).get("jody_session")?.value;
  if (!token) return "Sign in to change the global pause.";
  const desired = form.get("paused");
  if (desired !== "true" && desired !== "false")
    return "Invalid pause setting.";
  try {
    await api.setGate(token, desired === "true", String(form.get("command")));
  } catch (error) {
    return message(error);
  }
  revalidatePath("/workspace");
  return "";
}

async function ownerToken() {
  const t = (await cookies()).get("jody_session")?.value;
  if (!t) throw new ApiError(401, "Sign in again to continue.");
  return t;
}
export async function uploadResume(_: string, form: FormData) {
  try {
    const token = await ownerToken();
    const pdf = form.get("file");
    const limit = process.env.VERCEL ? 4 : 5;
    if (!(pdf instanceof File) || !pdf.size || pdf.size > limit * 1048576)
      return `Select a PDF up to ${limit} MiB.`;
    await candidateApi.upload(
      token,
      pdf,
      String(form.get("label") || ""),
      String(form.get("role") || "") || null,
      Number(form.get("revision")),
      String(form.get("command")),
    );
  } catch (e) {
    return message(e);
  }
  revalidatePath("/workspace");
  return "Resume uploaded.";
}
export async function saveLinks(_: string, form: FormData) {
  try {
    await candidateApi.edit(
      await ownerToken(),
      {
        revision: Number(form.get("revision")),
        fields: {
          github: String(form.get("github") || "") || null,
          portfolio: String(form.get("portfolio") || "") || null,
        },
      },
      String(form.get("command")),
    );
  } catch (e) {
    return message(e);
  }
  revalidatePath("/workspace");
  return "Profile links saved.";
}
export async function savePreferences(_: string, form: FormData) {
  try {
    await workspaceApi.settings(
      await ownerToken(),
      Number(form.get("trust")),
      Number(form.get("ats")),
      randomUUID(),
    );
  } catch (e) {
    return message(e);
  }
  revalidatePath("/workspace");
  return "Settings saved.";
}
export async function storeCredential(_: string, form: FormData) {
  const provider = String(form.get("provider"));
  if (
    !["github", "gmail", "resume_git", "gemini", "groq", "openrouter"].includes(
      provider,
    )
  )
    return "Unknown provider.";
  try {
    await workspaceApi.credential(
      await ownerToken(),
      provider,
      String(form.get("credential") || ""),
      randomUUID(),
    );
  } catch (e) {
    return message(e);
  }
  revalidatePath("/workspace");
  return "Credential stored.";
}
export async function forgetCredential(_: string, form: FormData) {
  const provider = String(form.get("provider"));
  if (!form.get("confirmed")) return "Confirm removal first.";
  try {
    await workspaceApi.forgetCredential(
      await ownerToken(),
      provider,
      randomUUID(),
    );
  } catch (error) {
    return message(error);
  }
  revalidatePath("/workspace");
  return "Credential removed from JODY.";
}

export async function compareJob(
  id: string,
): Promise<{ result?: Comparison; error?: string }> {
  try {
    return { result: await workspaceApi.compare(await ownerToken(), id) };
  } catch (e) {
    return { error: message(e) };
  }
}
export async function changePolicy(_: string, form: FormData) {
  const kind = form.get("kind"),
    value = String(form.get("value") || ""),
    enabled = form.get("operation") === "add";
  try {
    const t = await ownerToken();
    if (kind === "company" || kind === "domain" || kind === "email")
      await policyApi.block(
        t,
        {
          kind,
          value,
          reason: String(form.get("reason") || "Owner policy"),
          enabled,
        },
        randomUUID(),
      );
    else if (
      kind === "whatsapp" ||
      kind === "linkedin_feed" ||
      kind === "linkedin_post" ||
      kind === "manual"
    )
      await policyApi.allow(
        t,
        { kind, identifier: value, enabled },
        randomUUID(),
      );
    else return "Choose a valid policy type.";
  } catch (e) {
    return message(e);
  }
  revalidatePath("/workspace");
  return enabled ? "Policy saved." : "Policy removed.";
}

export async function editUpload(_: string, form: FormData) {
  try {
    const t = await ownerToken(),
      id = String(form.get("id")),
      revision = Number(form.get("revision"));
    if (form.get("operation") === "remove") {
      if (form.get("confirm") !== "yes")
        return "Confirm removal of the selected upload.";
      await candidateApi.removeResume(t, id, revision, randomUUID());
    } else {
      await candidateApi.editResume(
        t,
        id,
        {
          label: String(form.get("label") || ""),
          target_role: String(form.get("role") || "") || null,
          revision,
        },
        randomUUID(),
      );
    }
  } catch (e) {
    return message(e);
  }
  revalidatePath("/workspace");
  return form.get("operation") === "remove"
    ? "Upload removed."
    : "Resume details saved.";
}

export async function gmailAction(_: string, form: FormData) {
  const action = form.get("action");
  let url = "";
  try {
    const t = await ownerToken();
    if (["connect", "responses", "send", "modify"].includes(String(action))) {
      url = (
        await gmailApi.connect(
          t,
          action === "connect" ? "discovery" : String(action),
        )
      ).url;
      (await cookies()).set("jody_gmail_return", t, {
        httpOnly: true,
        sameSite: "lax",
        secure: process.env.NODE_ENV === "production",
        path: "/gmail/callback",
        maxAge: 300,
      });
    } else if (action === "policy") {
      await gmailApi.policy(t, {
        senders: String(form.get("senders")).split(","),
        label: String(form.get("label") || ""),
        subject: String(form.get("subject") || ""),
        days: Number(form.get("days")),
        limit: Number(form.get("limit")),
        providers: [],
      });
    } else if (action === "sync" || action === "disconnect") {
      await gmailApi.action(t, action);
    } else return "Unknown action.";
  } catch (e) {
    return message(e);
  }
  if (url) redirect(url);
  revalidatePath("/workspace");
  return "Gmail settings and status refreshed.";
}

export async function screenJobs(id?: string, legacy = false) {
  try {
    const token = await ownerToken();
    if (id && legacy)
      return {
        screen: await workspaceApi.legacyReview(token, id),
        message: "Historical source reviewed.",
      };
    const result = await workspaceApi.evaluate(token, id);
    revalidatePath("/workspace");
    return {
      message: result.evaluated
        ? `Evaluated ${result.evaluated} job(s).`
        : "No due work, or evaluation is paused.",
    };
  } catch (e) {
    return { message: message(e) };
  }
}
export async function readJobSources(id: string) {
  try {
    return { sources: await workspaceApi.evidence(await ownerToken(), id) };
  } catch (e) {
    return { message: message(e) };
  }
}

export async function reviewTrust(
  id: string,
  assessmentId: string | null,
  _previous: string,
  form: FormData,
) {
  try {
    const token = await ownerToken();
    await workspaceApi.trust(
      token,
      id,
      {
        action: String(form.get("action")) as
          "reassess" | "approve" | "skip" | "block" | "confirmed_scam",
        assessment_id: assessmentId,
        reference: String(form.get("reference") || ""),
        note: String(form.get("note") || ""),
      },
      randomUUID(),
    );
    revalidatePath("/workspace");
    return "Trust assessment updated.";
  } catch (e) {
    return message(e);
  }
}

export async function resumePackages(
  job: string,
  action: "list" | "prepare" | "read" | "review",
  id: string,
  letter: boolean,
) {
  try {
    const t = await ownerToken();
    if (action === "prepare")
      id = (await packagesApi.prepare(t, job, letter, randomUUID())).id;
    if (action === "review") await packagesApi.review(t, id, randomUUID());
    const ids = await packagesApi.versions(t, job);
    const selected = ids.includes(id) ? id : ids[0];
    return {
      ids,
      report: selected ? await packagesApi.read(t, selected) : null,
    };
  } catch (e) {
    return { error: message(e) };
  }
}

export async function applicationPacket(
  job: string,
  command:
    | { op: "read" }
    | { op: "prepare"; input: PacketInput }
    | { op: "decision"; id: string; input: PacketDecision },
) {
  try {
    const t = await ownerToken();
    if (command.op === "prepare")
      await handoffApi.prepare(t, command.input, randomUUID());
    if (command.op === "decision")
      await handoffApi.decide(t, command.id, command.input, randomUUID());
    const [view, versions] = await Promise.all([
      handoffApi.view(t, job),
      packagesApi.versions(t, job),
    ]);
    if (command.op !== "read") revalidatePath("/workspace");
    return { view, versions };
  } catch (e) {
    return { error: message(e) };
  }
}
export async function manageAnswers(
  command:
    | { op: "read" }
    | { op: "save"; input: VaultInput }
    | { op: "remove"; id: string },
) {
  try {
    const t = await ownerToken();
    if (command.op === "save")
      await handoffApi.save(t, command.input, randomUUID());
    if (command.op === "remove")
      await handoffApi.remove(t, command.id, randomUUID());
    return { records: await handoffApi.vault(t) };
  } catch (e) {
    return { error: message(e) };
  }
}
export async function handoffCopy(
  id: string,
  field: "body" | "subject" | "destination" | "answer",
  index: number,
) {
  try {
    const m = await handoffApi.material(await ownerToken(), id);
    return { value: field === "answer" ? m.answers[index]?.value : m[field] };
  } catch (e) {
    return { error: message(e) };
  }
}

export async function mailOperation(
  op: string,
  id = "",
  value = "",
  extra = "",
) {
  try {
    const t = await ownerToken();
    let status = "Inbox refreshed";
    if (op === "read") await mailTools.read(t, id);
    else if (op === "bounded") status = (await mailTools.sync(t, id)).state;
    else if (op === "response")
      status = (await mailTools.response(t, id, value)).state;
    else if (op === "authorize")
      status = (await mailTools.authorize(t, id, value, randomUUID()))
        .approval_id;
    else if (op === "send")
      status = (await mailTools.send(t, id, value, extra)).state;
    else if (["archive", "trash", "undo", "label"].includes(op))
      status = (await mailTools.hygiene(t, id, op, extra)).state;
    return { status, items: await mailTools.list(t) };
  } catch (e) {
    return { status: message(e) };
  }
}

export async function channelAction(op: string, form: FormData) {
  try {
    const t = await ownerToken(),
      v = (k: string) => String(form.get(k) ?? "");
    if (op === "share") {
      const r = await channelApi.share(
        t,
        v("source"),
        v("text"),
        v("label"),
        v("authorized") === "on",
        randomUUID(),
      );
      revalidatePath("/workspace");
      return {
        message:
          r.opportunities.length +
          " sightings recorded, " +
          r.opportunities.filter((x) => x.new).length +
          " new vacancies.",
      };
    }
    if (op === "ask")
      return {
        message: (await channelApi.ask(t, v("text"), v("confirm") === "on"))
          .answer,
      };
    if (op === "contact" || op === "draft" || op === "record") {
      let id = v("id");
      if (op === "contact")
        id = (
          await channelApi.contact(t, v("package"), v("profile"), randomUUID())
        ).id;
      if (op === "record") {
        const r = await channelApi.record(t, id, v("action"), randomUUID());
        if (["failed", "replied"].includes(r.state))
          return { message: "Contact sequence closed." };
      }
      return {
        draft: await channelApi.draft(t, id),
        message: "Contact record loaded.",
      };
    }
    let note = "";
    if (op === "prefs")
      await channelApi.prefs(
        t,
        v("enabled") === "on",
        Number(v("start")),
        Number(v("end")),
      );
    else if (op !== "state") {
      const r = await channelApi.bot(t, op);
      note = String(
        r.command ??
          r.state ??
          (r.updates as string[] | undefined)?.join(", ") ??
          "",
      );
    }
    return { bot: await channelApi.status(t), message: note };
  } catch (e) {
    return { message: message(e) };
  }
}

export async function startGoogle() {
  let url: string;
  try {
    const result = await identityApi.start();
    (await cookies()).set("jody_login_flow", result.ceremony, {
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "lax",
      maxAge: 300,
      path: "/auth/google/callback",
    });
    url = result.url;
  } catch {
    redirect("/signin?error=google");
  }
  redirect(url);
}
export async function revokeDevice(form: FormData) {
  await identityApi.revoke(await ownerToken(), String(form.get("device")));
  revalidatePath("/signin/devices");
}
export async function renewSession() {
  try {
    await saveSession(await identityApi.renew(await ownerToken()));
  } catch {
    redirect("/signin?error=google");
  }
  redirect("/workspace");
}
