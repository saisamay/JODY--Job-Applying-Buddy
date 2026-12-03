"use client";
import { useState, useTransition } from "react";
import { resumePackages } from "../app/actions";
import type { ResumePackage, WorkspaceJob } from "../lib/api";
export function ResumePackages({
  jobs,
  paused,
}: {
  jobs: WorkspaceJob[];
  paused: boolean;
}) {
  const [job, setJob] = useState(jobs[0]?.id ?? "");
  const [report, setReport] = useState<ResumePackage | null>(null);
  const [ids, setIds] = useState<string[]>([]);
  const [letter, setLetter] = useState(false);
  const [message, setMessage] = useState("");
  const [pending, start] = useTransition();
  function run(action: "list" | "prepare" | "read" | "review", id = "") {
    start(async () => {
      const result = await resumePackages(job, action, id, letter);
      if (result.error) {
        setMessage(result.error);
        setReport(null);
        return;
      }
      setIds(result.ids ?? []);
      setReport(result.report ?? null);
      setMessage(result.report ? "" : "No packages for this vacancy.");
    });
  }
  const path = "/workspace/packages/" + report?.id;
  return (
    <section className="surface vertical" style={{ overflowWrap: "anywhere" }}>
      <h2>Application package</h2>
      {jobs.length === 0 ? (
        <p>Save a vacancy to prepare its resume.</p>
      ) : (
        <>
          <label>
            Vacancy{" "}
            <select
              disabled={pending}
              value={job}
              onChange={(e) => {
                setJob(e.target.value);
                setIds([]);
                setReport(null);
                setMessage("");
              }}
            >
              {jobs.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.role || "Saved vacancy"} · {j.id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <label>
            <input
              type="checkbox"
              checked={letter}
              onChange={(e) => setLetter(e.target.checked)}
            />{" "}
            Include cover letter
          </label>
          <div>
            <button
              className="secondary"
              disabled={pending}
              onClick={() => run("list")}
            >
              View versions
            </button>{" "}
            <button
              className="secondary"
              disabled={pending || paused}
              onClick={() => run("prepare")}
            >
              Prepare or regenerate
            </button>
          </div>
          {paused && <small>Preparation paused.</small>}
          <p role="status">{pending ? "Loading package…" : message}</p>
          {ids.length > 0 && (
            <label>
              Package version{" "}
              <select
                value={report?.id ?? ""}
                disabled={pending}
                onChange={(e) => run("read", e.target.value)}
              >
                {ids.map((id, i) => (
                  <option key={id} value={id}>
                    Version {ids.length - i} · {id.slice(0, 8)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {report && (
            <>
              <h3>{report.baseline.label}</h3>
              <p>
                Evidence revision {report.revision} ·{" "}
                {report.status.replaceAll("_", " ")}
              </p>
              <div>
                <a href={path + "/pdf"} target="_blank" rel="noreferrer">
                  Preview PDF
                </a>{" "}
                · <a href={path + "/pdf?download"}>Download PDF</a> ·{" "}
                <a href={path + "/tex"}>Download LaTeX</a>
              </div>
              <details>
                <summary>Changes and evidence</summary>
                <ul>
                  {report.changes.map((c, i) => (
                    <li key={i}>
                      {c.before ?? "Added"} → {c.after ?? "Removed"} · {c.text}
                    </li>
                  ))}
                </ul>
                <ul>
                  {report.claims.map((c) => (
                    <li key={c.id}>
                      {c.quote}{" "}
                      <small>
                        {c.reference || c.source_id} · line {c.line}
                      </small>
                    </li>
                  ))}
                </ul>
              </details>
              <details>
                <summary>Qualification gaps</summary>
                {Object.entries(report.missing).map(([k, v]) => (
                  <p key={k}>
                    {k.replaceAll("_", " ")} · {v.join(", ") || "None"}
                  </p>
                ))}
              </details>
              <details>
                <summary>
                  Internal ATS estimate {report.ats.score}/100 · target{" "}
                  {report.ats.target}
                </summary>
                <ul>
                  {report.ats.components.map((c) => (
                    <li key={c.label}>
                      {c.label} · {c.percent ?? "N/A"} (weight {c.weight}) ·{" "}
                      {c.explanation}
                    </li>
                  ))}
                </ul>
                {report.history.map((h) => (
                  <p key={h.attempt}>
                    {h.attempt ? "Refinement " + h.attempt : "Initial PDF"} ·{" "}
                    {h.score}/100
                  </p>
                ))}
              </details>
              {report.letter && (
                <details>
                  <summary>Cover letter</summary>
                  <p style={{ whiteSpace: "pre-line" }}>{report.letter}</p>
                </details>
              )}
              <button
                className="secondary"
                disabled={pending || paused || report.status !== "needs_review"}
                onClick={() => run("review", report.id)}
              >
                Mark package reviewed
              </button>
            </>
          )}
        </>
      )}
    </section>
  );
}
