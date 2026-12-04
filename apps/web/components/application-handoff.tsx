"use client";
import { mailOperation } from "../app/actions";
import { useState, useTransition } from "react";
import { applicationPacket, handoffCopy, manageAnswers } from "../app/actions";
import type {
  PacketDecision,
  PacketInput,
  PacketView,
  VaultInput,
  VaultRecord,
  WorkspaceJob,
} from "../lib/api";

const vaultDefaults: VaultInput = {
  question: "",
  value: "",
  scope: "global",
  scope_value: "",
  revision: 0,
  days: 90,
  sensitive: false,
};
export function AnswerVault() {
  const [entries, setEntries] = useState<VaultRecord[]>([]);
  const [edit, setEdit] = useState<VaultInput>(vaultDefaults);
  const [message, setMessage] = useState("");
  const [busy, start] = useTransition();
  function run(cmd: Parameters<typeof manageAnswers>[0]) {
    start(async () => {
      const r = await manageAnswers(cmd);
      if (r.error) {
        setMessage(r.error);
        return;
      }
      setEntries(r.records ?? []);
      setEdit(vaultDefaults);
      setMessage(cmd.op === "read" ? "Answer vault loaded." : "Vault updated.");
    });
  }
  return (
    <details className="surface">
      <summary>Reusable answer vault</summary>
      <div className="vertical">
        <button
          className="secondary"
          disabled={busy}
          onClick={() => run({ op: "read" })}
        >
          Load saved answers
        </button>
        {entries.map((a) => (
          <div key={a.id}>
            <b>{a.question}</b> · {a.scope} {a.scope_value} · revision{" "}
            {a.revision} · {a.withdrawn ? "withdrawn" : "owner confirmed"}
            <p>{a.withdrawn ? "" : a.value}</p>
            <small>
              Confirmed {a.confirmed.slice(0, 10)} · expires{" "}
              {a.expires.slice(0, 10)}
            </small>{" "}
            <button
              className="secondary"
              disabled={busy}
              onClick={() =>
                setEdit({
                  question: a.question,
                  value: a.value,
                  scope: a.scope,
                  scope_value: a.scope_value,
                  revision: a.revision,
                  days: 90,
                  sensitive: a.sensitive,
                })
              }
            >
              Edit answer
            </button>{" "}
            <button
              className="secondary"
              disabled={busy || a.withdrawn}
              onClick={() => run({ op: "remove", id: a.id })}
            >
              Withdraw answer
            </button>
          </div>
        ))}
        <form
          className="vertical"
          onSubmit={(e) => {
            e.preventDefault();
            run({ op: "save", input: edit });
          }}
        >
          <label>
            Question{" "}
            <input
              required
              maxLength={300}
              value={edit.question}
              onChange={(e) => setEdit({ ...edit, question: e.target.value })}
            />
          </label>
          <label>
            Confirmed answer{" "}
            <textarea
              required
              maxLength={3000}
              value={edit.value}
              onChange={(e) => setEdit({ ...edit, value: e.target.value })}
            />
          </label>
          <label>
            Reuse scope{" "}
            <select
              value={edit.scope}
              onChange={(e) =>
                setEdit({
                  ...edit,
                  scope: e.target.value as VaultInput["scope"],
                  scope_value: "",
                })
              }
            >
              <option value="global">Global</option>
              <option value="company">Company</option>
              <option value="job">Vacancy</option>
            </select>
          </label>
          {edit.scope !== "global" && (
            <label>
              {edit.scope === "company" ? "Exact company name" : "Vacancy ID"}{" "}
              <input
                required
                value={edit.scope_value}
                onChange={(e) =>
                  setEdit({ ...edit, scope_value: e.target.value })
                }
              />
            </label>
          )}
          <label>
            Valid for days{" "}
            <input
              type="number"
              required
              min={1}
              max={365}
              value={edit.days}
              onChange={(e) =>
                setEdit({ ...edit, days: Number(e.target.value) })
              }
            />
          </label>
          <label>
            <input
              type="checkbox"
              checked={edit.sensitive}
              onChange={(e) =>
                setEdit({ ...edit, sensitive: e.target.checked })
              }
            />{" "}
            Confirm separately for every application
          </label>
          <button className="secondary" disabled={busy}>
            Confirm and save reusable answer
          </button>
        </form>
        <p role="status">{message}</p>
      </div>
    </details>
  );
}

type Cmd = Parameters<typeof applicationPacket>[1];
export function ApplicationHandoff({
  jobs,
  paused,
}: {
  jobs: WorkspaceJob[];
  paused: boolean;
}) {
  const [job, setJob] = useState(jobs[0]?.id ?? "");
  return (
    <section className="surface vertical" style={{ overflowWrap: "anywhere" }}>
      <h2>Application handoff</h2>
      {jobs.length ? (
        <>
          <label>
            Handoff vacancy{" "}
            <select value={job} onChange={(e) => setJob(e.target.value)}>
              {jobs.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.role || "Saved vacancy"} · {j.id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <PacketEditor key={job} job={job} paused={paused} />
        </>
      ) : (
        <p>Save and review a vacancy to prepare its application.</p>
      )}
    </section>
  );
}
function PacketEditor({ job, paused }: { job: string; paused: boolean }) {
  const [view, setView] = useState<PacketView | null>(null);
  const [versions, setVersions] = useState<string[]>([]);
  const [packageId, selectPackage] = useState("");
  const [channel, setChannel] = useState<"portal" | "email">("portal");
  const [posting, setPosting] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [ack, setAck] = useState(false);
  const [letter, setLetter] = useState(true);
  const [requiredLetter, setRequiredLetter] = useState(false);
  const [questions, setQuestions] = useState<PacketInput["questions"]>([]);
  const [body, setBody] = useState("");
  const [approval, setApproval] = useState("");
  const [messageId, setMessageId] = useState("");
  const [reference, setReference] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, start] = useTransition();
  const p = view?.packet;
  const option =
    view?.options[channel === "portal" && posting ? "posting" : channel];
  function run(cmd: Cmd) {
    start(async () => {
      const r = await applicationPacket(job, cmd);
      if (!r.view) {
        setMsg(r.error || "Application unavailable.");
        return;
      }
      setView(r.view);
      setVersions(r.versions ?? []);
      const next = r.view.packet;
      selectPackage(next?.package_id ?? r.versions?.[0] ?? "");
      setChannel(next?.channel ?? "portal");
      setPosting(next?.posting_only ?? false);
      setQuestions(
        next?.answers.map((a) => ({
          question: a.question,
          required: a.required,
          answer:
            a.source === "confirmed_for_packet" && a.kind !== "sensitive"
              ? a.value
              : null,
        })) ?? [],
      );
      setRequiredLetter(next?.require_letter ?? false);
      setBody("");
      setReference("");
      setConfirmed(false);
      setAck(false);
      setMsg(
        next
          ? "Packet " + next.state.replaceAll("_", " ")
          : "No packet prepared for this vacancy.",
      );
    });
  }
  function decide(action: PacketDecision["action"]) {
    if (p)
      run({
        op: "decision",
        id: p.packet_id,
        input: { action, digest: p.digest, reference, acknowledge_gaps: ack },
      });
  }
  function copy(field: Parameters<typeof handoffCopy>[1], i = 0) {
    if (p)
      start(async () => {
        const r = await handoffCopy(p.packet_id, field, i);
        if (r.value) {
          try {
            await navigator.clipboard.writeText(r.value);
            setMsg("Copied.");
          } catch {
            setMsg(
              "Clipboard unavailable. Select the reviewed text to copy it.",
            );
          }
        } else setMsg(r.error ?? "No answer to copy.");
      });
  }
  const editable =
    !p || !["handoff_started", "submitted", "uncertain"].includes(p.state);
  return (
    <>
      <button
        className="secondary"
        disabled={busy}
        onClick={() => run({ op: "read" })}
      >
        Load application packet
      </button>
      {view && editable && (
        <details
          className="vertical"
          open={!p || p.state === "needs_clarification"}
        >
          <summary>
            {p ? "Edit packet revision" : "Prepare application"}
          </summary>
          <form
            className="vertical"
            onSubmit={(e) => {
              e.preventDefault();
              run({
                op: "prepare",
                input: {
                  package_id: packageId,
                  previous: p?.packet_id,
                  channel,
                  confirm_destination: confirmed,
                  questions,
                  include_letter: letter,
                  require_letter: requiredLetter,
                  email_body: body || null,
                  posting_only: posting,
                },
              });
            }}
          >
            <label>
              Reviewed resume package{" "}
              <select
                required
                value={packageId}
                onChange={(e) => selectPackage(e.target.value)}
              >
                {versions.map((id, i) => (
                  <option value={id} key={id}>
                    Version {versions.length - i} · {id.slice(0, 8)}
                  </option>
                ))}
              </select>
            </label>
            {!versions.length && (
              <p>Generate and review a resume package first.</p>
            )}
            <label>
              Handoff channel{" "}
              <select
                value={channel}
                onChange={(e) => {
                  setChannel(e.target.value as typeof channel);
                  setConfirmed(false);
                }}
              >
                <option value="portal">Portal or manual link</option>
                <option value="email">Recruiter email</option>
              </select>
            </label>
            {channel === "portal" && (
              <label>
                <input
                  type="checkbox"
                  checked={posting}
                  onChange={(e) => {
                    setPosting(e.target.checked);
                    setConfirmed(false);
                  }}
                />{" "}
                Use original vacancy posting
              </label>
            )}
            <p>
              {option?.[1] || "Destination needs evidence."} ·{" "}
              {option?.[2].replaceAll("_", " ")}
            </p>
            <label>
              <input
                type="checkbox"
                disabled={!option?.[1]}
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
              />{" "}
              I verified this destination for this vacancy
            </label>
            <label>
              <input
                type="checkbox"
                checked={letter}
                onChange={(e) => setLetter(e.target.checked)}
              />{" "}
              Include available cover letter
            </label>
            <label>
              <input
                type="checkbox"
                checked={requiredLetter}
                onChange={(e) => setRequiredLetter(e.target.checked)}
              />{" "}
              Vacancy requires a cover letter
            </label>
            {channel === "email" && p?.body && (
              <label>
                Edit email body using reviewed sentences{" "}
                <textarea
                  placeholder={p.body}
                  value={body}
                  onChange={(e) => setBody(e.target.value)}
                />
              </label>
            )}
            {questions.map((q, i) => (
              <fieldset key={i}>
                <legend>Application field {i + 1}</legend>
                <label>
                  Question{" "}
                  <input
                    required
                    maxLength={300}
                    value={q.question}
                    onChange={(e) =>
                      setQuestions(
                        questions.map((v, n) =>
                          n === i ? { ...v, question: e.target.value } : v,
                        ),
                      )
                    }
                  />
                </label>
                <label>
                  Answer for this packet{" "}
                  <textarea
                    value={q.answer ?? ""}
                    onChange={(e) =>
                      setQuestions(
                        questions.map((v, n) =>
                          n === i
                            ? { ...v, answer: e.target.value || null }
                            : v,
                        ),
                      )
                    }
                  />
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={q.required}
                    onChange={(e) =>
                      setQuestions(
                        questions.map((v, n) =>
                          n === i ? { ...v, required: e.target.checked } : v,
                        ),
                      )
                    }
                  />{" "}
                  Required field
                </label>
                <button
                  type="button"
                  className="secondary"
                  onClick={() =>
                    setQuestions(questions.filter((_, n) => n !== i))
                  }
                >
                  Remove field
                </button>
              </fieldset>
            ))}
            <button
              type="button"
              className="secondary"
              onClick={() =>
                setQuestions([
                  ...questions,
                  { question: "", required: true, answer: null },
                ])
              }
            >
              Add application field
            </button>
            <button
              className="secondary"
              disabled={busy || paused || !packageId}
            >
              Save packet revision
            </button>
          </form>
        </details>
      )}
      {p && (
        <>
          <h3>
            Packet {p.revision} · {p.state.replaceAll("_", " ")}
          </h3>
          <p>
            {p.method} · {p.destination || "Destination unresolved"} ·{" "}
            {p.destination_source.replaceAll("_", " ")}
          </p>
          <p>
            Resume {p.resume_version_id} · ATS {p.ats}/{p.target} target
          </p>
          {p.blocking_reason && <p role="status">{p.blocking_reason}</p>}
          {p.approval_expires && (
            <small>
              Authorization expires{" "}
              {new Date(p.approval_expires).toLocaleString()}
            </small>
          )}
          {p.missing.map((m) => (
            <p key={m}>Clarification required · {m}</p>
          ))}
          {p.answers.map((a, i) => (
            <div key={i}>
              <b>{a.question}</b>
              <p>{a.value ?? "Awaiting clarification"}</p>
              <small>
                {a.source?.replaceAll("_", " ")} {a.references.join(", ")}
              </small>
              {a.source === "confirmed_for_packet" && a.value && (
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    start(async () => {
                      const r = await manageAnswers({
                        op: "save",
                        input: {
                          ...vaultDefaults,
                          question: a.question,
                          value: a.value!,
                          scope: "job",
                          scope_value: job,
                          sensitive: a.kind === "sensitive",
                        },
                      });
                      setMsg(
                        r.error ?? "Confirmed answer saved for this vacancy.",
                      );
                    })
                  }
                >
                  Save answer for this vacancy
                </button>
              )}
              {p.state === "handoff_started" && a.value && (
                <button
                  className="secondary"
                  disabled={busy || paused}
                  onClick={() => copy("answer", i)}
                >
                  Copy answer
                </button>
              )}
            </div>
          ))}
          <p>Documents · {Object.keys(p.documents).join(", ")}</p>
          {p.cover_letter && (
            <details>
              <summary>Cover letter</summary>
              <p style={{ whiteSpace: "pre-line" }}>{p.cover_letter}</p>
            </details>
          )}
          {p.subject && (
            <details>
              <summary>Email draft</summary>
              <b>{p.subject}</b>
              <p style={{ whiteSpace: "pre-line" }}>{p.body}</p>
            </details>
          )}
          <p>
            Qualification gaps ·{" "}
            {Object.values(p.gaps).flat().join(", ") || "None recorded"}
          </p>
          {p.state === "prepared" && (
            <button
              className="secondary"
              disabled={busy || paused}
              onClick={() => decide("request")}
            >
              Request handoff approval
            </button>
          )}
          {p.state === "awaiting_approval" && (
            <>
              <label>
                <input
                  type="checkbox"
                  checked={ack}
                  onChange={(e) => setAck(e.target.checked)}
                />{" "}
                I reviewed the ATS estimate and qualification gaps
              </label>
              <button
                className="secondary"
                disabled={busy || paused}
                onClick={() => decide("approve")}
              >
                Approve this exact packet
              </button>
            </>
          )}
          {p.channel === "email" && p.state === "approved" && (
            <div>
              <button
                disabled={busy || paused}
                onClick={() =>
                  start(async () => {
                    const r = await mailOperation(
                      "authorize",
                      p.packet_id,
                      p.digest,
                    );
                    setApproval(r.status);
                    setMsg(r.status);
                  })
                }
              >
                Approve exact email for Gmail delivery
              </button>
              <button
                disabled={busy || paused || !/^[-a-f0-9]{36}$/.test(approval)}
                onClick={() =>
                  start(async () => {
                    const r = await mailOperation(
                      "send",
                      p.packet_id,
                      p.digest,
                      approval,
                    );
                    setApproval("");
                    setMsg(r.status);
                  })
                }
              >
                Send approved email via Gmail
              </button>
            </div>
          )}
          {p.channel === "email" && p.state === "submitted" && (
            <button
              disabled={busy || paused}
              onClick={() => {
                if (
                  window.confirm(
                    "Read up to five recruitment matches from this recipient in the past seven days, one message per step?",
                  )
                )
                  start(async () =>
                    setMsg(
                      (await mailOperation("bounded", p.packet_id)).status,
                    ),
                  );
              }}
            >
              Start or continue bounded response sync
            </button>
          )}
          {p.channel === "email" && p.state === "submitted" && (
            <label>
              Authorized Gmail response message ID{" "}
              <input
                value={messageId}
                onChange={(e) => setMessageId(e.target.value)}
              />
              <button
                disabled={busy || paused || !messageId}
                onClick={() =>
                  start(async () => {
                    setMsg(
                      (await mailOperation("response", p.packet_id, messageId))
                        .status,
                    );
                  })
                }
              >
                Read this response only
              </button>
            </label>
          )}
          {p.state === "approved" && (
            <button
              className="secondary"
              disabled={busy || paused}
              onClick={() => decide("begin")}
            >
              Start one manual handoff
            </button>
          )}
          {["approved", "awaiting_approval"].includes(p.state) && (
            <button
              className="secondary"
              disabled={busy}
              onClick={() => decide("reject")}
            >
              Reject packet
            </button>
          )}
          {[
            "needs_clarification",
            "prepared",
            "approved",
            "awaiting_approval",
          ].includes(p.state) && (
            <button
              className="secondary"
              disabled={busy}
              onClick={() => decide("cancel")}
            >
              Cancel packet
            </button>
          )}
          {p.state === "handoff_started" && !p.blocking_reason && !paused && (
            <>
              <a href={"/workspace/handoff/" + p.packet_id + "/resume"}>
                Download approved resume
              </a>
              {p.cover_letter && (
                <a href={"/workspace/handoff/" + p.packet_id + "/letter"}>
                  Download approved cover letter
                </a>
              )}
              {p.channel === "portal" ? (
                <a
                  href={"/workspace/handoff/" + p.packet_id + "/open"}
                  target="_blank"
                  rel="noreferrer"
                >
                  Open validated destination
                </a>
              ) : (
                <div>
                  {(["destination", "subject", "body"] as const).map((f) => (
                    <button
                      className="secondary"
                      key={f}
                      disabled={busy}
                      onClick={() => copy(f)}
                    >
                      Copy {f}
                    </button>
                  ))}
                </div>
              )}
              <p>Complete the application manually, then record its outcome.</p>
            </>
          )}
          {["handoff_started", "uncertain"].includes(p.state) && (
            <>
              <label>
                Confirmation reference (optional){" "}
                <input
                  value={reference}
                  maxLength={250}
                  onChange={(e) => setReference(e.target.value)}
                />
              </label>
              <button
                className="secondary"
                disabled={busy}
                onClick={() => decide("submitted")}
              >
                I confirm I submitted this application
              </button>
              {p.state !== "uncertain" && (
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() => decide("uncertain")}
                >
                  Submission outcome uncertain
                </button>
              )}
              <button
                className="secondary"
                disabled={busy}
                onClick={() => decide("failed")}
              >
                I confirmed submission did not occur
              </button>
            </>
          )}
          <details>
            <summary>Application history</summary>
            {view?.history?.map((h, i) => (
              <p key={i}>
                {h.at.slice(0, 19)} UTC · {h.action.replace("handoff.", "")}{" "}
                {h.reference}
              </p>
            ))}
          </details>
        </>
      )}
      <p role="status">{busy ? "Working…" : msg}</p>
    </>
  );
}
