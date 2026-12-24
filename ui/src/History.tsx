import { useEffect, useState } from "react";
import { type RunRow, getRuns } from "./api";
import { statusText } from "./Live";

export function History() {
  const [runs, setRuns] = useState<RunRow[]>();
  const [error, setError] = useState("");
  useEffect(() => {
    getRuns().then(setRuns, (e: Error) => setError(e.message));
  }, []);
  if (error) return <p className="error">{error}</p>;
  if (!runs) return <p>Loading…</p>;
  return (
    <>
      <h1>History</h1>
      <p className="muted">Personal data is masked. Runs are deleted after 7 days.</p>
      {runs.length === 0 ? (
        <p>
          There are no runs yet. <a href="#/">Start one</a>
        </p>
      ) : (
        <table className="history">
          <thead>
            <tr>
              <th>Started</th>
              <th>Goal</th>
              <th>Result</th>
              <th>Model</th>
              <th>Cost</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => (
              <tr key={run.id}>
                <td>
                  <a href={`#/history/${run.id}`}>{when(run.started_at)}</a>
                </td>
                <td>{run.goal}</td>
                <td>{statusText(run.status)}</td>
                <td>{run.model === "scripted" ? "fixed steps" : run.model}</td>
                <td>{run.cost_usd.toFixed(2)} USD</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

// SQLite returns times without a zone. They are always UTC.
export const when = (time: string) =>
  new Date(/Z|[+-]\d\d:\d\d$/.test(time) ? time : `${time}Z`).toLocaleString(undefined, {
    dateStyle: "short",
    timeStyle: "short",
  });
