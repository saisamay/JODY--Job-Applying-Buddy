import type { components } from "../../../packages/shared/api";

type Schema = components["schemas"];
export type SavedJob = Schema["Job"];
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function fetchApi(
  path: string,
  method = "GET",
  token?: string,
  body?: unknown,
  key?: string,
  metadata?: Record<string, string>,
): Promise<Response> {
  const origin = process.env.API_BASE_URL;
  if (process.env.VERCEL && (!origin || !/^https:\/\//.test(origin))) {
    throw new ApiError(503, "Configure the HTTPS preview API.");
  }
  const headers = new Headers(metadata);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (key) headers.set("Idempotency-Key", key);
  if (body)
    headers.set(
      "Content-Type",
      body instanceof Blob ? "application/pdf" : "application/json",
    );
  let response: Response;
  try {
    response = await fetch(new URL(path, origin || "http://127.0.0.1:8000"), {
      method,
      headers,
      body:
        body instanceof Blob ? body : body ? JSON.stringify(body) : undefined,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(
        process.env.VERCEL
          ? 90_000
          : path.endsWith("/packages") ||
              path.endsWith("/compare") ||
              path.startsWith("/api/v1/gmail/")
            ? 600_000
            : 10_000,
      ),
    });
  } catch {
    throw new ApiError(
      503,
      "The API is unavailable or waking up. Try again shortly.",
    );
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new ApiError(
      response.status,
      typeof error.detail === "string"
        ? error.detail
        : "Service temporarily unavailable.",
    );
  }
  return response;
}

async function request<T>(...args: Parameters<typeof fetchApi>): Promise<T> {
  return (await fetchApi(...args)).json();
}

export const api = {
  gate: (token: string) =>
    request<Schema["GateState"]>("/api/v1/system/kill-switch", "GET", token),
  setGate: (token: string, paused: boolean, key: string) =>
    request<Schema["Pause"]>(
      "/api/v1/system/kill-switch",
      "POST",
      token,
      { paused },
      key,
    ),
  ready: () => request<Schema["Ready"]>("/health/ready"),
  login: (body: Schema["Login"]) =>
    request<Schema["SessionToken"]>("/api/v1/session", "POST", undefined, body),
  logout: (token: string) => fetchApi("/api/v1/session", "DELETE", token),
  jobs: (token: string) => request<SavedJob[]>("/api/v1/jobs", "GET", token),
  save: (token: string, body: Schema["ManualJob"]) =>
    request<SavedJob>("/api/v1/jobs/manual", "POST", token, body),
};

// Server-side client for the onboarding UI. Keep bearer tokens in the server session.
const candidatePath = "/api/v1/candidate";
export const candidateApi = {
  read: (token: string) =>
    request<Schema["Candidate"]>(candidatePath, "GET", token),
  edit: (token: string, body: Schema["Edit"], key: string) =>
    request<Schema["Version"]>(candidatePath, "PATCH", token, body, key),
  suggest: (token: string, body: Schema["Suggest"], key: string) =>
    request<Schema["Version"]>(
      candidatePath + "/suggestions",
      "PATCH",
      token,
      body,
      key,
    ),
  verify: (token: string, body: Schema["Review"], key: string) =>
    request<Schema["Version"]>(
      candidatePath + "/review",
      "POST",
      token,
      body,
      key,
    ),
  advance: (token: string, body: Schema["Advance"], key: string) =>
    request<Schema["Version"]>(
      candidatePath + "/onboarding",
      "POST",
      token,
      body,
      key,
    ),
  permissions: (
    token: string,
    body: Partial<Schema["Permissions"]>,
    key: string,
  ) =>
    request<Partial<Schema["Permissions"]>>(
      "/api/v1/profile/settings",
      "PATCH",
      token,
      body,
      key,
    ),
  preview: (token: string, body: Schema["PreviewRequest"]) =>
    request<Schema["Preview"]>(
      candidatePath + "/application-preview",
      "POST",
      token,
      body,
    ),
  upload: (
    token: string,
    pdf: Blob,
    label: string,
    role: string | null,
    revision: number,
    key: string,
  ) => {
    const metadata: Record<string, string> = {
      "X-Resume-Label": encodeURIComponent(label),
    };
    if (role) metadata["X-Resume-Role"] = encodeURIComponent(role);
    return request<Schema["Uploaded"]>(
      candidatePath + "/resumes?revision=" + revision,
      "POST",
      token,
      pdf,
      key,
      metadata,
    );
  },
  download: (token: string, id: string) =>
    fetchApi(
      candidatePath + "/resumes/" + encodeURIComponent(id),
      "GET",
      token,
    ),
  editResume: (
    token: string,
    id: string,
    body: Schema["ResumeEdit"],
    key: string,
  ) =>
    request<Schema["Version"]>(
      candidatePath + "/resumes/" + encodeURIComponent(id),
      "PATCH",
      token,
      body,
      key,
    ),
  removeResume: (token: string, id: string, revision: number, key: string) =>
    request<Schema["Version"]>(
      candidatePath +
        "/resumes/" +
        encodeURIComponent(id) +
        "?revision=" +
        revision,
      "DELETE",
      token,
      undefined,
      key,
    ),
};

export type ProjectSource = Pick<
  Schema["SourceInfo"],
  "id" | "label" | "reference" | "kind"
>;
export type JobScreen = Schema["Screening"];
export const workspaceApi = {
  trust: (
    token: string,
    id: string,
    body: Schema["TrustCommand"],
    key: string,
  ) =>
    request(
      "/api/v1/workspace/jobs/" + encodeURIComponent(id) + "/trust",
      "POST",
      token,
      body,
      key,
    ),
  evaluate: (token: string, id?: string) =>
    request<{ evaluated: number }>(
      "/api/v1/workspace/evaluate" +
        (id ? "?job_id=" + encodeURIComponent(id) : ""),
      "POST",
      token,
    ),
  legacyReview: (token: string, id: string) =>
    request<JobScreen>(
      "/api/v1/workspace/jobs/" + encodeURIComponent(id) + "/legacy-review",
      "POST",
      token,
    ),
  evidence: (token: string, id: string) =>
    request<Schema["SourceFact"][]>(
      "/api/v1/workspace/jobs/" + encodeURIComponent(id) + "/evidence",
      "GET",
      token,
    ),
  projectSources: async (token: string): Promise<ProjectSource[]> => {
    const profile = await request<Schema["CareerProfile"]>(
      "/api/v1/career/profile",
      "GET",
      token,
    );
    return profile.sources
      .filter((s) => ["github", "portfolio", "portfolio_html"].includes(s.kind))
      .map(({ id, label, reference, kind }) => ({
        id,
        label,
        reference,
        kind,
      }));
  },
  read: (token: string) =>
    request<Schema["Workspace"]>("/api/v1/workspace", "GET", token),
  compare: (token: string, id: string) =>
    request<Schema["Comparison"]>(
      "/api/v1/career/jobs/" + encodeURIComponent(id) + "/compare",
      "POST",
      token,
    ),
  settings: (token: string, trust: number, ats: number, key: string) =>
    request(
      "/api/v1/profile/settings",
      "PATCH",
      token,
      { min_trust_score_auto_apply: trust, min_ats_score_threshold: ats },
      key,
    ),
  forgetCredential: (token: string, provider: string, key: string) =>
    request(
      "/api/v1/integrations/" + encodeURIComponent(provider),
      "DELETE",
      token,
      undefined,
      key,
    ),
  credential: (token: string, provider: string, value: string, key: string) =>
    request(
      "/api/v1/integrations/" + encodeURIComponent(provider),
      "PUT",
      token,
      { credential: value },
      key,
    ),
};
export type WorkspaceData = Schema["Workspace"];
export type WorkspaceJob = Schema["JobView"];
export type WorkspaceEntry = Schema["Entry"];
export type ResumeInfo = Schema["ResumeInfo"];
export type Comparison = Schema["Comparison"];
export const policyApi = {
  allow: (t: string, body: Schema["SourcePolicy"], k: string) =>
    request("/api/v1/workspace/source-policy", "PUT", t, body, k),
  block: (t: string, body: Schema["BlockPolicy"], k: string) =>
    request("/api/v1/workspace/block-policy", "PUT", t, body, k),
};

export const gmailApi = {
  status: (t: string) =>
    request<Schema["GmailStatus"]>("/api/v1/gmail", "GET", t),
  connect: (t: string, capability = "discovery") =>
    request<Schema["Consent"]>(
      "/api/v1/gmail/connect?capability=" + encodeURIComponent(capability),
      "POST",
      t,
    ),
  callback: (t: string, state: string, code: string) =>
    request("/api/v1/gmail/callback", "POST", t, { state, code }),
  policy: (t: string, body: Schema["Policy"]) =>
    request("/api/v1/gmail/policy", "PUT", t, body),
  action: (t: string, action: "sync" | "disconnect") =>
    request<Schema["GmailStatus"]>("/api/v1/gmail/" + action, "POST", t),
};

export type ResumePackage = {
  id: string;
  job_id: string;
  revision: number;
  baseline: { label: string };
  status: string;
  claims: {
    id: string;
    quote: string;
    source_id: string;
    line: number;
    reference: string;
  }[];
  changes: { text: string; before: number | null; after: number | null }[];
  missing: Record<string, string[]>;
  letter: string | null;
  ats: {
    score: number;
    target: number;
    components: {
      label: string;
      percent: number | null;
      weight: number;
      explanation: string;
    }[];
  };
  history: { attempt: number; score: number }[];
};
function packageId(id: string) {
  if (!/^[\da-f]{8}(-[\da-f]{4}){3}-[\da-f]{12}$/i.test(id))
    throw new ApiError(422, "Invalid record identifier.");
  return id;
}
export const packagesApi = {
  versions: (t: string, j: string) =>
    request<string[]>(`/api/v1/career/jobs/${packageId(j)}/packages`, "GET", t),
  prepare: (t: string, j: string, letter: boolean, key: string) =>
    request<{ id: string }>(
      `/api/v1/career/jobs/${packageId(j)}/packages`,
      "POST",
      t,
      { cover_letter: letter },
      key,
    ),
  read: (t: string, id: string) =>
    request<ResumePackage>(
      `/api/v1/career/packages/${packageId(id)}`,
      "GET",
      t,
    ),
  review: (t: string, id: string, key: string) =>
    request(
      `/api/v1/career/packages/${packageId(id)}/review`,
      "POST",
      t,
      undefined,
      key,
    ),
  file: (t: string, id: string, kind: "pdf" | "tex") =>
    fetchApi(
      `/api/v1/career/packages/${packageId(id)}/files/${kind}`,
      "GET",
      t,
    ),
};

export type PacketInput = Schema["PacketPreparation"];
export type VaultInput = Schema["VaultEdit"];
export type PacketDecision = Schema["Decision"];
export type VaultRecord = VaultInput & {
  id: string;
  withdrawn: boolean;
  confirmed: string;
  expires: string;
  provenance: string;
};
export type PacketAnswer = {
  question: string;
  kind: string;
  required: boolean;
  value: string | null;
  source: string | null;
  references: string[];
  revision?: number;
};
export type Packet = {
  require_letter: boolean;
  documents: Record<string, string>;
  packet_id: string;
  digest: string;
  state: string;
  revision: number;
  package_id: string;
  resume_version_id: string;
  method: string;
  channel: "email" | "portal";
  posting_only: boolean;
  destination: string;
  destination_source: string;
  answers: PacketAnswer[];
  subject: string | null;
  body: string | null;
  cover_letter: string | null;
  gaps: Record<string, string[]>;
  ats: number;
  target: number;
  missing: string[];
  approval_expires: string | null;
  blocking_reason?: string;
};
export type PacketView = {
  packet: Packet | null;
  options: Record<string, [string, string, string]>;
  history?: { action: string; at: string; reference?: string }[];
};
type Material = Pick<
  Packet,
  | "package_id"
  | "destination"
  | "channel"
  | "answers"
  | "body"
  | "subject"
  | "cover_letter"
>;
const handoffPath = "/api/v1/handoff";
export const handoffApi = {
  view: (t: string, j: string) =>
    request<PacketView>(handoffPath + "/jobs/" + packageId(j), "GET", t),
  prepare: (t: string, b: PacketInput, k: string) =>
    request(handoffPath + "/packets", "POST", t, b, k),
  decide: (t: string, id: string, b: PacketDecision, k: string) =>
    request(handoffPath + "/packets/" + packageId(id), "POST", t, b, k),
  vault: (t: string) =>
    request<VaultRecord[]>(handoffPath + "/vault", "GET", t),
  save: (t: string, b: VaultInput, k: string) =>
    request(handoffPath + "/vault", "POST", t, b, k),
  remove: (t: string, id: string, k: string) =>
    request(handoffPath + "/vault/" + packageId(id), "DELETE", t, undefined, k),
  material: (t: string, id: string) =>
    request<Material>(
      handoffPath + "/packets/" + packageId(id) + "/material",
      "GET",
      t,
    ),
};

export type MailNotice = {
  id: string;
  kind: string;
  read: boolean;
  at: string;
  application_id: string | null;
  classification?: string;
  facts?: Record<string, string>;
  review?: boolean;
  state?: string;
  advanced?: boolean;
  message?: string;
  thread?: string;
  role?: string;
  company?: string;
};
export const mailTools = {
  sync: (t: string, id: string) =>
    request<{ state: string }>(
      "/api/v1/gmail/response-sync/" + packageId(id),
      "POST",
      t,
    ),
  list: (t: string) =>
    request<MailNotice[]>("/api/v1/gmail/activity", "GET", t),
  read: (t: string, id: string) =>
    request("/api/v1/gmail/activity/" + packageId(id) + "/read", "POST", t),
  hygiene: (t: string, id: string, action: string, label: string) =>
    request<{ state: string }>(
      "/api/v1/gmail/activity/" + packageId(id) + "/hygiene",
      "POST",
      t,
      { action, label, confirm: true },
    ),
  response: (t: string, id: string, message: string) =>
    request<{ state: string }>(
      "/api/v1/gmail/responses/" + packageId(id),
      "POST",
      t,
      { message_id: message },
    ),
  authorize: (t: string, id: string, digest: string, key: string) =>
    request<{ approval_id: string }>(
      "/api/v1/gmail/delivery/" + packageId(id) + "/approve",
      "POST",
      t,
      { digest },
      key,
    ),
  send: (t: string, id: string, digest: string, approval: string) =>
    request<{ state: string }>(
      "/api/v1/gmail/delivery/" +
        packageId(id) +
        "/dispatch/" +
        packageId(approval),
      "POST",
      t,
      { digest },
    ),
};

export type ChannelState = {
  state: string;
  bot: string | null;
  verified_at: string | null;
  notifications: boolean;
  capabilities: string[];
  quiet_start: number;
  quiet_end: number;
};
export type ContactDraft = {
  id: string;
  profile: string;
  state: string;
  connection?: string;
  introduction?: string;
  followup?: string;
  evidence: string;
};
const channels = "/api/v1/channels";
export const channelApi = {
  status: (t: string) =>
    request<ChannelState>(channels + "/telegram", "GET", t),
  bot: (t: string, op: string) => {
    if (!["verify", "pair", "poll", "notify", "disconnect"].includes(op))
      throw new ApiError(422, "Unknown operation");
    return request<Record<string, unknown>>(
      channels + "/telegram" + (op === "disconnect" ? "" : "/" + op),
      op === "disconnect" ? "DELETE" : "POST",
      t,
    );
  },
  prefs: (t: string, enabled: boolean, start: number, end: number) =>
    request(channels + "/telegram/preferences", "PUT", t, {
      enabled,
      start,
      end,
    }),
  share: (
    t: string,
    source: string,
    text: string,
    label: string,
    authorized: boolean,
    key: string,
  ) =>
    request<{ opportunities: { job_id: string; new: boolean }[] }>(
      channels + "/share",
      "POST",
      t,
      { source, text, label, authorized },
      key,
    ),
  ask: (t: string, text: string, confirm: boolean) =>
    request<{ answer: string }>(channels + "/command", "POST", t, {
      text,
      confirm,
    }),
  contact: (t: string, package_id: string, profile: string, key: string) =>
    request<{ id: string }>(
      channels + "/contacts",
      "POST",
      t,
      { package_id, profile },
      key,
    ),
  draft: (t: string, id: string) =>
    request<ContactDraft>(channels + "/contacts/" + packageId(id), "GET", t),
  record: (t: string, id: string, action: string, key: string) =>
    request<{ state: string }>(
      channels + "/contacts/" + packageId(id),
      "POST",
      t,
      { action },
      key,
    ),
};

export const identityApi = {
  start: () =>
    request<{ url: string; ceremony: string }>("/auth/google/start", "POST"),
  finish: (code: string, state: string, ceremony: string) =>
    request<Schema["SessionToken"]>(
      "/auth/google/callback",
      "POST",
      undefined,
      { code, state, ceremony },
    ),
  renew: (token: string) =>
    request<Schema["SessionToken"]>("/api/v1/session/renew", "POST", token),
  devices: (token: string) =>
    request<{ id: string; expires: string }[]>(
      "/api/v1/session/devices",
      "GET",
      token,
    ),
  revoke: (token: string, id: string) =>
    fetchApi(
      "/api/v1/session/devices/" + encodeURIComponent(id),
      "DELETE",
      token,
    ),
};
