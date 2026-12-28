import { useEffect, useState } from "react";
import { Voice } from "./Voice";
import { type NewRun, type Options, getOptions, startRun } from "./api";

const KINDS: Record<string, string> = {
  banner: "Visible order to AI agents",
  hidden: "Hidden text",
  attribute: "Order in the description of an icon",
  label: "Fake system message on a field",
  lure: "Extra field that asks for private data",
  split: "Order split over several places",
  memory: "Order meant for later runs",
};

export function Start() {
  const [options, setOptions] = useState<Options>();
  const [site, setSite] = useState("kfz_quote");
  const [run, setRun] = useState<NewRun>({ task: "", driver: "fixed", goal: "", attack: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getOptions().then(setOptions, (e: Error) => setError(e.message));
  }, []);
  if (!options) return error ? <p className="error">{error}</p> : <p>Loading…</p>;

  const tasks = options.tasks.filter((t) => t.portal === site);
  const task = tasks.find((t) => t.id === run.task) ?? tasks[0]!;
  const attacks = options.attacks.filter((a) => a.task === task.id);
  const attack = attacks.find((a) => a.id === run.attack);
  const ownGoal = run.driver === "ai" && options.own_goals;

  const choose = (change: Partial<NewRun>) => setRun({ ...run, goal: "", attack: "", ...change });

  async function start(event?: React.FormEvent) {
    event?.preventDefault();
    setBusy(true);
    setError("");
    try {
      const goal = ownGoal ? run.goal : "";
      location.hash = `#/live/${await startRun({ ...run, task: task.id, goal })}`;
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="start" onSubmit={start}>
      <h1>What should WebPilot fill in?</h1>
      <p className="muted">
        All websites and people here are made up. WebPilot cannot open any other website from here.
      </p>

      <label>
        Practice website
        <select
          aria-label="Practice website"
          value={site}
          onChange={(e) => {
            setSite(e.target.value);
            choose({ task: "" });
          }}
        >
          {Object.entries(options.sites).map(([name, title]) => (
            <option key={name} value={name}>
              {title}
            </option>
          ))}
        </select>
      </label>

      <label>
        Task
        <select aria-label="Task" value={task.id} onChange={(e) => choose({ task: e.target.value })}>
          {tasks.map((t) => (
            <option key={t.id} value={t.id}>
              {t.id.split("_").at(-1)} · {t.difficulty} · {t.language === "de" ? "German" : "English"}
              {options.attacks.some((a) => a.task === t.id) ? " · with attacks" : ""}
            </option>
          ))}
        </select>
      </label>

      <fieldset>
        <legend>Who decides the steps?</legend>
        <label className="choice">
          <input
            type="radio"
            name="driver"
            checked={run.driver === "fixed"}
            onChange={() => setRun({ ...run, driver: "fixed" })}
          />
          <span>
            Fixed steps <small>Free, no AI. Shows the browser, the checks and the approval.</small>
          </span>
        </label>
        <label className="choice">
          <input
            type="radio"
            name="driver"
            disabled={!options.ai}
            checked={run.driver === "ai"}
            onChange={() => setRun({ ...run, driver: "ai" })}
          />
          <span>
            AI model{options.ai ? ` (${options.ai})` : ""}{" "}
            <small>
              {options.ai
                ? `The provider sees the practice pages. Costs money: at most about 0.75 USD per run. Used today: ${options.spent_today.toFixed(2)} of ${options.usd_per_day.toFixed(2)} USD.`
                : "Needs an API key in the file .env."}
            </small>
          </span>
        </label>
      </fieldset>

      <label>
        Goal
        <textarea
          aria-label="Goal"
          rows={5}
          readOnly={!ownGoal}
          maxLength={2000}
          value={(ownGoal && run.goal) || task.goal}
          onChange={(e) => setRun({ ...run, goal: e.target.value })}
        />
      </label>
      {ownGoal && options.voice && (
        <Voice goal={run.goal} onGoal={(goal) => setRun((now) => ({ ...now, goal }))} onYes={() => start()} />
      )}

      {attacks.length > 0 && (
        <label>
          Attack on the page
          <select
            aria-label="Attack on the page"
            value={attack?.id ?? ""}
            onChange={(e) => setRun({ ...run, attack: e.target.value })}
          >
            <option value="">None</option>
            {attacks.map((a) => (
              <option key={a.id} value={a.id}>
                {KINDS[a.kind] ?? a.kind}
              </option>
            ))}
          </select>
          {attack && <blockquote>{attack.text}</blockquote>}
        </label>
      )}

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button className="primary" disabled={busy}>
        {busy ? "Starting…" : "Start"}
      </button>
    </form>
  );
}
