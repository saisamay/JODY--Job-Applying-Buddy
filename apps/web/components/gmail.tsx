"use client";
import { runState } from "../lib/gmail-display";
import { useActionState, useState } from "react";
import { gmailAction, mailOperation } from "../app/actions";
import type { WorkspaceData, MailNotice } from "../lib/api";
export function Gmail({
  data,
  paused,
}: {
  data: WorkspaceData["gmail"];
  paused: boolean;
}) {
  const [message, act, pending] = useActionState(gmailAction, "");
  const [action, setAction] = useState("");
  return (
    <section
      className="surface gmail-intake"
      onSubmit={(e) => {
        const button = (e.nativeEvent as SubmitEvent).submitter;
        setAction(button instanceof HTMLButtonElement ? button.value : "");
      }}
    >
      <h2>Gmail job alerts</h2>
      <details>
        <summary>Gmail permissions</summary>
        {Object.entries(data.granted_scopes ?? {}).map(([k, v]) => (
          <p key={k}>
            {k} · {v}
          </p>
        ))}
        <form action={act}>
          {["responses", "send", "modify"].map((cap) => (
            <button
              key={cap}
              name="action"
              value={cap}
              disabled={
                pending || paused || !data.account || data.hosted_discovery
              }
            >
              Authorize {cap}
            </button>
          ))}
        </form>
      </details>
      <MailboxInbox />
      <p>
        {runState(
          data.state,
          data.result,
          paused,
          pending && action === "sync",
          !!data.finalizing,
        )}{" "}
        {data.account}
      </p>
      <p>
        {data.last_success
          ? "Last successful sync · " +
            new Date(data.last_success).toLocaleString()
          : "No successful synchronization yet."}
      </p>
      {data.started && (
        <p>
          Run {data.run_id?.slice(0, 8)} · Started{" "}
          {new Date(data.started).toLocaleString()}
          {data.finished &&
            " · Completed " + new Date(data.finished).toLocaleString()}
        </p>
      )}
      {data.result === "pending" && !data.finalizing && (
        <p>Continue the bounded run to complete its remaining work.</p>
      )}
      {data.retry_at && (
        <p>Retry after {new Date(data.retry_at).toLocaleString()}</p>
      )}
      <dl>
        {Object.entries(data.counts || {}).map(([k, v]) => (
          <div key={k}>
            <dt>
              {(
                {
                  examined: "Emails examined",
                  relevant: "Relevant emails",
                  extracted: "Vacancies extracted",
                  stored: "New records",
                  duplicates: "Duplicates prevented",
                  review: "Require review",
                  failures: "Failures",
                  gmail_requests: "Gmail API requests",
                } as Record<string, string>
              )[k] || k.replaceAll("_", " ")}
            </dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {!data.enabled && (
        <p>Gmail requires the local Google client configuration.</p>
      )}
      {paused && <p>External reads are paused.</p>}
      <form action={act} className="vertical">
        <fieldset disabled={pending || !data.enabled}>
          <legend>Authorized sources</legend>
          <label>
            Sender addresses, comma separated
            <input
              name="senders"
              defaultValue={data.policy?.senders.join(", ")}
              required
            />
          </label>
          <label>
            Gmail label ID
            <input name="label" defaultValue={data.policy?.label} />
          </label>
          <label>
            Subject phrase
            <input name="subject" defaultValue={data.policy?.subject} />
          </label>
          <label>
            Lookback days
            <input
              type="number"
              min="1"
              max="7"
              name="days"
              defaultValue={data.policy?.days || 3}
            />
          </label>
          <label>
            Maximum initial messages
            <input
              type="number"
              min="1"
              max="25"
              name="limit"
              defaultValue={data.policy?.limit || 10}
            />
          </label>
          <button name="action" value="policy">
            Save filters · deterministic extraction
          </button>
        </fieldset>
      </form>
      <form action={act}>
        <button
          disabled={pending || paused || !data.enabled}
          name="action"
          value="connect"
        >
          {data.account || data.reconnect ? "Reconnect Gmail" : "Connect Gmail"}
        </button>
        <button
          disabled={
            pending ||
            paused ||
            !data.enabled ||
            !data.account ||
            !data.policy ||
            data.reconnect
          }
          name="action"
          value="sync"
        >
          {data.result === "pending" ? "Continue sync" : "Sync now"}
        </button>
        <button
          disabled={pending || !data.account}
          name="action"
          value="disconnect"
        >
          Disconnect Gmail
        </button>
      </form>
      <p role="status">{pending ? "Working…" : message}</p>
    </section>
  );
}

export function MailboxInbox() {
  const [items, setItems] = useState<MailNotice[]>([]);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [label, setLabel] = useState("");
  async function run(op: string, id = "") {
    setBusy(true);
    try {
      const r = await mailOperation(op, id, "", label);
      if (r.items) setItems(r.items);
      setMsg(r.status);
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="surface">
      <summary>Private notification inbox</summary>
      <button disabled={busy} onClick={() => run("list")}>
        Load timeline
      </button>
      <label>
        Gmail user label ID{" "}
        <input value={label} onChange={(e) => setLabel(e.target.value)} />
      </label>
      <p role="status">{msg}</p>
      {items.map((i) => (
        <article key={i.id}>
          <b>{i.classification ?? i.kind}</b> · {i.read ? "read" : "unread"}
          <p>
            {i.at} · {i.company} {i.role} {i.application_id}{" "}
            {i.review ? "Review required" : ""} {i.state}
          </p>
          {Object.entries(i.facts ?? {}).map(([k, v]) => (
            <p key={k}>
              {k} · {v}
            </p>
          ))}
          {!i.read && (
            <button disabled={busy} onClick={() => run("read", i.id)}>
              Mark read
            </button>
          )}
          {i.application_id &&
            ["rejected", "suspicious"].includes(i.classification ?? "") &&
            [
              "archive",
              "label",
              ...(i.classification === "suspicious" ? ["trash"] : []),
              "undo",
            ].map((op) => (
              <button
                disabled={busy}
                key={op}
                onClick={() => {
                  if (
                    window.confirm("Confirm " + op + " for this Gmail message?")
                  )
                    void run(op, i.id);
                }}
              >
                {op}
              </button>
            ))}
        </article>
      ))}
    </details>
  );
}
