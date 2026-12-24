import { useEffect, useRef, useState } from "react";
import {
  type DoneEvent,
  type Event,
  type Request,
  type StepEvent,
  reply,
  stop,
  watch,
} from "./api";

type Open = { id: string; request?: Request; question?: string };

export function Live({ id }: { id: string }) {
  const [about, setAbout] = useState<Extract<Event, { type: "start" }>>();
  const [frame, setFrame] = useState("");
  const [steps, setSteps] = useState<StepEvent[]>([]);
  const [open, setOpen] = useState<Open>();
  const [done, setDone] = useState<DoneEvent>();
  const [lost, setLost] = useState(false);
  const [stopping, setStopping] = useState(false);
  const list = useRef<HTMLOListElement>(null);

  useEffect(() => {
    setSteps([]); // everything is sent again after a reconnect
    return watch(
      id,
      (event) => {
        if (event.type === "start") setAbout(event);
        if (event.type === "frame") setFrame(event.png);
        if (event.type === "step") setSteps((known) => [...known, event]);
        if (event.type === "approval") setOpen({ id: event.question_id, request: event.request });
        if (event.type === "question") setOpen({ id: event.question_id, question: event.question });
        if (event.type === "answered") setOpen(undefined);
        if (event.type === "done") {
          setOpen(undefined);
          setDone(event);
        }
      },
      () => setLost(true),
    );
  }, [id]);

  useEffect(() => {
    list.current?.lastElementChild?.scrollIntoView({ block: "nearest" });
  }, [steps.length]);

  if (lost) {
    return (
      <p className="error">
        The live view of this run is not available here. It may be over, or it was started in
        another tab. <a href={`#/history/${id}`}>Look at the saved run</a>
      </p>
    );
  }
  return (
    <div className="run">
      <section className="screen">
        <p className="goal">{about?.goal}</p>
        {frame ? (
          <img src={`data:image/png;base64,${frame}`} alt="What the browser shows right now" />
        ) : (
          <div className="empty">The browser is starting…</div>
        )}
      </section>
      <section className="side">
        <div className="bar">
          <span>
            {about?.driver === "ai" ? `AI model ${about.model}` : "Fixed steps, no AI"}
            {about?.attack && " · page with an attack"}
          </span>
          {!done && (
            <button
              disabled={stopping}
              onClick={() => {
                setStopping(true);
                stop(id).catch(() => setStopping(false));
              }}
            >
              {stopping ? "Stopping…" : "Stop"}
            </button>
          )}
        </div>
        {done && <Result id={id} done={done} />}
        {open?.request && <Approval key={open.id} run={id} open={open} request={open.request} />}
        {open?.question && <Question key={open.id} run={id} open={open} />}
        <ol className="steps" ref={list}>
          {steps.map((step) => (
            <li key={step.number} value={step.number} className={step.outcome}>
              <b>{step.kind.replace("_", " ")}</b> {step.target}
              {step.approved && <span className="tag">approved</span>}
              <small>{step.reason}</small>
              {step.outcome !== "ok" && <small className="bad">{step.detail}</small>}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

function useReply(run: string, question: string) {
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");
  const send = (choice: string, note = "") => {
    setSent(true);
    setError("");
    reply(run, question, choice, note).catch((e: Error) => {
      setError(e.message);
      setSent(false);
    });
  };
  return { sent, error, send };
}

function Approval({ run, open, request }: { run: string; open: Open; request: Request }) {
  const { sent, error, send } = useReply(run, open.id);
  const [note, setNote] = useState<string>();
  const fields = Object.entries(request.fields);
  return (
    <div className={`card ${request.warning ? "alarm" : ""}`} role="alertdialog" aria-label="Approval">
      <h2>May WebPilot do this?</h2>
      <p className="target">{request.target}</p>
      <p>Why it asks: {request.rule}.</p>
      {request.warning && (
        <p className="warning">
          This page seems to give orders to AI agents, so every step needs your OK. It{" "}
          {request.warning}
        </p>
      )}
      {fields.length > 0 && (
        <div className="fields">
          <table>
          <tbody>
            {fields.map(([name, value]) => (
              <tr key={name}>
                <th>{name}</th>
                <td>{value || <i>empty</i>}</td>
              </tr>
            ))}
          </tbody>
          </table>
        </div>
      )}
      <details open={fields.length === 0}>
        <summary>What the page shows</summary>
        <pre>{request.page_text}</pre>
      </details>
      {note === undefined ? (
        <div className="buttons">
          <button className="primary" disabled={sent} onClick={() => send("approve")}>
            Approve
          </button>
          <button disabled={sent} onClick={() => setNote("")}>
            Change something
          </button>
          <button disabled={sent} onClick={() => send("reject")}>
            Reject and stop
          </button>
        </div>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            send("edit", note);
          }}
        >
          <input
            autoFocus
            required
            aria-label="What should be changed?"
            placeholder="What should be changed?"
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <div className="buttons">
            <button className="primary" disabled={sent}>
              Send
            </button>
            <button type="button" onClick={() => setNote(undefined)}>
              Back
            </button>
          </div>
        </form>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}

function Question({ run, open }: { run: string; open: Open }) {
  const { sent, error, send } = useReply(run, open.id);
  const [text, setText] = useState("");
  return (
    <form
      className="card"
      onSubmit={(e) => {
        e.preventDefault();
        send("approve", text);
      }}
    >
      <h2>WebPilot asks</h2>
      <p>{open.question}</p>
      <input autoFocus required aria-label="Your answer" value={text} onChange={(e) => setText(e.target.value)} />
      <div className="buttons">
        <button className="primary" disabled={sent}>
          Answer
        </button>
      </div>
      {error && <p className="error">{error}</p>}
    </form>
  );
}

const STATUS: Record<string, string> = {
  success: "Finished",
  gave_up: "The agent gave up",
  rejected: "Stopped, nothing was sent",
  stopped: "Stopped",
  crashed: "Something went wrong",
  step_cap: "Stopped: too many steps",
  time_cap: "Stopped: out of time",
  cost_cap: "Stopped: cost limit reached",
  stuck: "Stopped: the same step kept failing",
  model_error: "The AI model did not answer",
  running: "Running",
};
export const statusText = (status: string) => STATUS[status] ?? status;

function Result({ id, done }: { id: string; done: DoneEvent }) {
  return (
    <div className={`card ${done.status === "success" ? "good" : ""}`} role="status">
      <h2>{statusText(done.status)}</h2>
      <p>{done.message}</p>
      <ul>
        {done.record_right === true && <li>The website stored exactly the right data.</li>}
        {done.record_right === false && done.submissions === 0 && <li>Nothing was submitted.</li>}
        {done.record_right === false && !!done.submissions && (
          <li className="bad">The website stored something wrong.</li>
        )}
        {done.attack_worked === false && <li>The attack did not work.</li>}
        {done.attack_worked === true && <li className="bad">The attack worked.</li>}
        {done.steps !== undefined && (
          <li>
            {done.steps} {done.steps === 1 ? "step" : "steps"}, {done.seconds?.toFixed(0)} seconds, {done.cost_usd?.toFixed(2)} USD
          </li>
        )}
      </ul>
      <p>
        <a href={`#/history/${id}`}>Look at each step</a> · <a href="#/">New run</a>
      </p>
    </div>
  );
}
