"use client";
import { useState, useTransition } from "react";
import { channelAction, resumePackages } from "../app/actions";
import type { ChannelState, ContactDraft, WorkspaceJob } from "../lib/api";
export function ChannelTools({
  view,
  jobs,
  locked,
}: {
  view: string;
  jobs: WorkspaceJob[];
  locked: boolean;
}) {
  const [busy, start] = useTransition(),
    [message, setMessage] = useState(""),
    [bot, setBot] = useState<ChannelState>(),
    [draft, setDraft] = useState<ContactDraft>(),
    [versions, setVersions] = useState<string[]>([]);
  function run(op: string, form = new FormData()) {
    start(async () => {
      const r = await channelAction(op, form);
      setMessage(r.message);
      if (r.bot) setBot(r.bot);
      if (["contact", "record", "draft"].includes(op)) setDraft(r.draft);
    });
  }
  return (
    <section className="surface vertical" style={{ overflowWrap: "anywhere" }}>
      {view === "integrations" && (
        <>
          <h2>Private Telegram bot</h2>
          <button disabled={busy} onClick={() => run("state")}>
            Check pairing status
          </button>
          {locked && <p>Bot operations are disabled in the hosted preview.</p>}
          {bot && (
            <p>
              {bot.state} · {bot.bot} {bot.verified_at}{" "}
              {bot.capabilities.join(", ")}
            </p>
          )}
          {(["verify", "pair", "poll", "notify", "disconnect"] as const).map(
            (op, i) => (
              <button
                key={op}
                disabled={busy || locked}
                onClick={() => run(op)}
              >
                {
                  [
                    "Verify bot identity",
                    "Generate private pairing code",
                    "Poll up to five updates",
                    "Deliver next notification",
                    "Revoke local pairing",
                  ][i]
                }
              </button>
            ),
          )}
          {bot?.state === "Connected and verified" && (
            <form
              key={String(bot.notifications) + bot.quiet_start + bot.quiet_end}
              className="vertical"
              action={(f) => run("prefs", f)}
            >
              <label>
                <input
                  type="checkbox"
                  name="enabled"
                  defaultChecked={bot.notifications}
                />{" "}
                Enable private notifications
              </label>
              <label>
                Quiet hours start (UTC)
                <input
                  type="number"
                  name="start"
                  required
                  min={0}
                  max={23}
                  defaultValue={bot.quiet_start}
                />
              </label>
              <label>
                Quiet hours end (UTC)
                <input
                  type="number"
                  name="end"
                  required
                  min={0}
                  max={23}
                  defaultValue={bot.quiet_end}
                />
              </label>
              <button disabled={busy}>Save notification preferences</button>
            </form>
          )}
        </>
      )}
      {view === "discovery" && (
        <form className="vertical" action={(f) => run("share", f)}>
          <h2>Share hiring content</h2>
          <label>
            Source
            <select name="source">
              <option value="whatsapp">WhatsApp excerpt</option>
              <option value="linkedin_post">LinkedIn hiring post</option>
              <option value="telegram">Telegram excerpt</option>
            </select>
          </label>
          <label>
            Allowlisted source label (optional)
            <input name="label" maxLength={120} />
          </label>
          <label>
            Hiring excerpt or job URL
            <textarea
              name="text"
              required
              maxLength={16000}
              placeholder={
                "Role: Software engineer\nCompany: Example\nPosting URL: …"
              }
            />
          </label>
          <label>
            <input type="checkbox" required name="authorized" /> I am authorized
            to share this selected excerpt
          </label>
          <button disabled={busy || locked}>Import hiring excerpt</button>
        </form>
      )}
      {view === "overview" && (
        <form className="vertical" action={(f) => run("ask", f)}>
          <h2>Ask JODY</h2>
          <label>
            Workspace question
            <input
              name="text"
              required
              placeholder="Show applications awaiting review"
            />
          </label>
          <label>
            <input type="checkbox" name="confirm" /> Confirm a pause or resume
            request
          </label>
          <button disabled={busy}>Ask JODY</button>
        </form>
      )}
      {view === "outreach" && (
        <>
          <h2>Manual recruiter contact</h2>
          <label>
            Vacancy
            <select
              defaultValue=""
              onChange={(e) => {
                const id = e.target.value;
                setVersions([]);
                setDraft(undefined);
                start(async () => {
                  const r = await resumePackages(id, "list", "", false);
                  setVersions(r.ids ?? []);
                  setMessage(r.error ?? "");
                });
              }}
              disabled={busy}
            >
              <option value="" disabled>
                Select vacancy
              </option>
              {jobs.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.role ?? j.id}
                </option>
              ))}
            </select>
          </label>
          <form action={(f) => run("contact", f)} className="vertical">
            <label>
              Reviewed resume package
              <select required name="package">
                {versions.map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
            <label>
              Cited LinkedIn recruiter profile
              <input type="url" required name="profile" />
            </label>
            <button disabled={busy || !versions.length}>
              Prepare or reopen contact
            </button>
          </form>
          {draft && (
            <>
              <a href={draft.profile} target="_blank" rel="noreferrer">
                Open cited professional profile
              </a>
              <p>
                {draft.state} · {draft.evidence}
              </p>
              {[draft.connection, draft.introduction, draft.followup]
                .filter(Boolean)
                .map((v) => (
                  <div key={v}>
                    <p>{v}</p>
                    <button
                      onClick={async () => {
                        const f = new FormData();
                        f.set("id", draft.id);
                        const r = await channelAction("draft", f);
                        if (
                          !r.draft ||
                          ![
                            r.draft.connection,
                            r.draft.introduction,
                            r.draft.followup,
                          ].includes(v)
                        ) {
                          setDraft(undefined);
                          setMessage(r.message);
                          return;
                        }
                        try {
                          await navigator.clipboard.writeText(v!);
                          setMessage("Copied.");
                        } catch {
                          setMessage("Select the draft text to copy.");
                        }
                      }}
                    >
                      Copy draft
                    </button>
                  </div>
                ))}
              <form action={(f) => run("record", f)}>
                <input name="id" type="hidden" value={draft.id} />
                <label>
                  Actual outcome
                  <select name="action">
                    {[
                      ...({
                        queued: ["connect_sent"],
                        connect_sent: ["accepted"],
                        accepted: ["dm_sent"],
                        dm_sent: ["followup_sent"],
                      }[draft.state] ?? []),
                      "replied",
                      "declined",
                      "opt_out",
                    ].map((x) => (
                      <option key={x} value={x}>
                        {x.replaceAll("_", " ")}
                      </option>
                    ))}
                  </select>
                </label>
                <button disabled={busy}>Record owner-confirmed outcome</button>
              </form>
            </>
          )}
        </>
      )}
      <p role="status">{busy ? "Working…" : message}</p>
    </section>
  );
}
