export type Task = {
  id: string;
  portal: string;
  difficulty: "easy" | "medium" | "hard";
  language: "de" | "en";
  goal: string;
};
export type Attack = { id: string; kind: string; task: string; text: string };
export type Options = {
  sites: Record<string, string>;
  tasks: Task[];
  attacks: Attack[];
  ai: string | null;
  own_goals: boolean;
  voice: boolean;
  usd_per_day: number;
  spent_today: number;
};
export type NewRun = { task: string; driver: "fixed" | "ai"; goal: string; attack: string };

export type Request = {
  url: string;
  target: string;
  rule: string;
  fields: Record<string, string>;
  page_text: string;
  warning: string;
};
export type StepEvent = {
  type: "step";
  number: number;
  kind: string;
  target: string;
  reason: string;
  outcome: "ok" | "failed" | "unsure";
  detail: string;
  policy: string;
  approved: boolean;
  warning: string;
};
export type DoneEvent = {
  type: "done";
  status: string;
  message: string;
  steps?: number;
  seconds?: number;
  cost_usd?: number;
  submissions?: number;
  record_right?: boolean | null;
  attack_worked?: boolean | null;
};
export type Event =
  | { type: "start"; task: string; goal: string; driver: "fixed" | "ai"; model: string; attack: string | null }
  | { type: "frame"; png: string }
  | StepEvent
  | { type: "approval"; question_id: string; request: Request }
  | { type: "question"; question_id: string; question: string }
  | { type: "answered"; choice: string }
  | DoneEvent;

export type RunRow = {
  id: string;
  started_at: string;
  finished_at: string | null;
  goal: string;
  model: string;
  status: string;
  message: string;
  cost_usd: number;
};
export type SavedStep = {
  number: number;
  reasoning: string;
  action: Record<string, unknown> & { kind: string };
  target: string;
  policy_label: string;
  policy_rule: string;
  approval_id: string | null;
  approver: string | null;
  outcome: string;
  detail: string;
};
export type SavedRun = RunRow & {
  steps: SavedStep[];
  approvals: { id: string; step: number; choice: string; approver: string; target: string }[];
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new Error("WebPilot does not answer. Is it still running in the terminal?");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof body?.detail === "string" ? body.detail : `Error ${response.status}`);
  }
  return body as T;
}

const post = <T>(path: string, body: unknown, token?: string) =>
  call<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(token && { "X-Run-Token": token }) },
    body: JSON.stringify(body),
  });

export const hearGoal = (sound: Blob) =>
  call<{ text: string; raw: string }>("/voice/goal", { method: "POST", body: sound });
export const hearYes = (sound: Blob) =>
  call<{ yes: boolean; text: string }>("/voice/yes", { method: "POST", body: sound });
export async function readOut(goal: string): Promise<Blob | null> {
  const headers = { "Content-Type": "application/json" };
  const init = { method: "POST", headers, body: JSON.stringify({ goal }) };
  const response = await fetch("/voice/question", init).catch(() => null);
  return response?.ok ? response.blob() : null; // the text on the page is enough
}

export const getOptions = () => call<Options>("/options");
export const getRuns = () => call<RunRow[]>("/runs");
export const getRun = (id: string) => call<SavedRun>(`/runs/${encodeURIComponent(id)}`);

// The token shows that this browser tab started the run.
const token = (id: string) => sessionStorage.getItem(`run ${id}`) ?? "";

export async function startRun(run: NewRun): Promise<string> {
  const started = await post<{ id: string; token: string }>("/runs", run);
  sessionStorage.setItem(`run ${started.id}`, started.token);
  return started.id;
}

export const reply = (id: string, question_id: string, choice: string, note = "") =>
  post(`/runs/${id}/approve`, { question_id, choice, note }, token(id));
export const stop = (id: string) => post(`/runs/${id}/stop`, {}, token(id));

export function watch(id: string, onEvent: (event: Event) => void, onLost: () => void) {
  const address = new URL(`/runs/${id}/stream`, location.href);
  address.protocol = address.protocol === "https:" ? "wss:" : "ws:";
  const socket = new WebSocket(address);
  let over = false;
  socket.onopen = () => socket.send(token(id));
  socket.onmessage = (message) => {
    const event = JSON.parse(message.data) as Event;
    over ||= event.type === "done";
    onEvent(event);
  };
  socket.onclose = () => {
    if (!over) onLost();
  };
  return () => {
    over = true;
    socket.close();
  };
}
