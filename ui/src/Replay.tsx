import { useEffect, useState } from "react";
import { type SavedRun, getRun } from "./api";
import { when } from "./History";
import { statusText } from "./Live";

export function Replay({ id }: { id: string }) {
  const [run, setRun] = useState<SavedRun>();
  const [error, setError] = useState("");
  const [at, setAt] = useState(0);
  const last = (run?.steps.length ?? 1) - 1;

  useEffect(() => {
    getRun(id).then(setRun, (e: Error) => setError(e.message));
  }, [id]);
  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).tagName === "INPUT") return;
      if (e.key === "ArrowRight") setAt((n) => Math.min(n + 1, last));
      if (e.key === "ArrowLeft") setAt((n) => Math.max(n - 1, 0));
    };
    addEventListener("keydown", press);
    return () => removeEventListener("keydown", press);
  }, [last]);

  if (error) return <p className="error">{error}</p>;
  if (!run) return <p>Loading…</p>;
  const step = run.steps[at];
  const decision = run.approvals.find((a) => a.id === step?.approval_id);
  return (
    <div className="run">
      <section className="screen">
        <p className="goal">{run.goal}</p>
        {step ? (
          <img
            src={`/runs/${id}/pictures/${step.number - 1}`}
            alt={`The page before step ${step.number}`}
          />
        ) : (
          <div className="empty">This run has no steps.</div>
        )}
        {step && (
          <div className="player">
            <button disabled={at === 0} onClick={() => setAt(at - 1)}>
              Back
            </button>
            <input
              type="range"
              aria-label="Step"
              min={0}
              max={last}
              value={at}
              onChange={(e) => setAt(Number(e.target.value))}
            />
            <button disabled={at === last} onClick={() => setAt(at + 1)}>
              Next
            </button>
          </div>
        )}
      </section>
      <section className="side">
        <div className="bar">
          <span>
            {when(run.started_at)} · {statusText(run.status)}
          </span>
          <a href="#/history">All runs</a>
        </div>
        {step && (
          <div className="card">
            <h2>
              Step {step.number} of {run.steps.length}
            </h2>
            <dl>
              <dt>Action</dt>
              <dd>
                {step.action.kind.replace("_", " ")} {step.target}
                {["text", "option", "file"].map(
                  (key) => step.action[key] != null && <code key={key}>{String(step.action[key])}</code>,
                )}
              </dd>
              <dt>Reason given</dt>
              <dd>{step.reasoning}</dd>
              <dt>Safety rule</dt>
              <dd>
                {step.policy_label}: {step.policy_rule}
              </dd>
              {decision && (
                <>
                  <dt>Asked for approval</dt>
                  <dd>
                    {decision.choice} by {decision.approver}
                  </dd>
                </>
              )}
              <dt>Effect</dt>
              <dd className={step.outcome === "ok" ? "" : "bad"}>
                {step.outcome}: {step.detail}
              </dd>
            </dl>
          </div>
        )}
        <p className="muted">Black bars cover personal data. The arrow keys work too.</p>
      </section>
    </div>
  );
}
