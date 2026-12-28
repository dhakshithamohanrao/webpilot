import { useEffect, useRef, useState } from "react";
import { hearGoal, hearYes, readOut } from "./api";

const LONGEST = 60_000;
type Recording = { recorder: MediaRecorder; purpose: "goal" | "yes" };

/** Speak the goal in German, see and hear it again, then say "Ja". */
export function Voice(props: { goal: string; onGoal: (goal: string) => void; onYes: () => void }) {
  const [recording, setRecording] = useState<Recording>();
  const [busy, setBusy] = useState(false);
  const [caption, setCaption] = useState("");
  const [heard, setHeard] = useState("");
  const player = useRef<HTMLAudioElement>(null);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => void (alive.current = false);
  }, []);
  useEffect(() => {
    if (!recording) return;
    const timer = setTimeout(() => stop(recording), LONGEST);
    return () => {
      clearTimeout(timer);
      stop(recording);
    };
  }, [recording]);

  function stop({ recorder }: Recording) {
    if (recorder.state !== "inactive") recorder.stop();
  }

  async function record(purpose: Recording["purpose"]) {
    player.current?.pause();
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setCaption("The browser may not use the microphone. You can type the goal instead.");
      return;
    }
    const pieces: Blob[] = [];
    const recorder = new MediaRecorder(stream);
    recorder.ondataavailable = (event) => pieces.push(event.data);
    recorder.onstop = () => {
      stream.getTracks().forEach((track) => track.stop());
      setRecording(undefined);
      if (alive.current) void understand(purpose, new Blob(pieces, { type: recorder.mimeType }));
    };
    recorder.start();
    setCaption(purpose === "goal" ? "Listening. Say in German what you want." : "Listening. Say “Ja”.");
    setRecording({ recorder, purpose });
  }

  async function understand(purpose: Recording["purpose"], sound: Blob) {
    setBusy(true);
    setCaption("One moment…");
    try {
      if (purpose === "yes") {
        const { yes, text } = await hearYes(sound);
        if (yes) props.onYes();
        setCaption(yes ? "“Ja”. Starting." : `Heard “${text}”. That is no clear yes, so nothing was started.`);
        return;
      }
      const { text } = await hearGoal(sound);
      if (!text) {
        setCaption("Nothing was understood. Please try again.");
        return;
      }
      props.onGoal(text);
      setHeard(text);
      setCaption(`Ich habe verstanden: ${text} Soll ich das machen?`);
      const speech = await readOut(text);
      if (speech && player.current && alive.current) {
        player.current.src = URL.createObjectURL(speech);
        await player.current.play().catch(() => undefined); // some browsers want a click first
      }
    } catch (e) {
      setCaption((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const button = (purpose: Recording["purpose"], label: string) =>
    recording?.purpose === purpose ? (
      <button type="button" className="recording" onClick={() => stop(recording)}>
        Stop recording
      </button>
    ) : (
      <button type="button" disabled={busy || !!recording} onClick={() => record(purpose)}>
        {label}
      </button>
    );

  return (
    <div className="voice">
      {button("goal", "Speak the goal in German")}
      {/* A changed text was not the one that was read out. */}
      {heard && heard === props.goal && button("yes", "Answer “Ja”")}
      <p role="status">{caption}</p>
      <audio ref={player} />
      <small>The recording is turned into text on this computer and not kept.</small>
    </div>
  );
}
