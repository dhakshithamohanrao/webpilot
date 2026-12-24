import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { History } from "./History";
import { Live } from "./Live";
import { Replay } from "./Replay";
import { Start } from "./Start";
import "./style.css";

function useRoute(): string[] {
  const read = () => location.hash.replace(/^#\/?/, "").split("/");
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const change = () => setRoute(read());
    addEventListener("hashchange", change);
    return () => removeEventListener("hashchange", change);
  }, []);
  return route;
}

function App() {
  const [view, id] = useRoute();
  const link = (to: string, text: string, active: boolean) => (
    <a href={to} aria-current={active ? "page" : undefined}>
      {text}
    </a>
  );
  return (
    <>
      <header>
        <strong>WebPilot</strong>
        <nav>
          {link("#/", "New run", view === "" || view === "live")}
          {link("#/history", "History", view === "history")}
        </nav>
      </header>
      <main>
        {view === "live" && id ? (
          <Live key={id} id={id} />
        ) : view === "history" && id ? (
          <Replay key={id} id={id} />
        ) : view === "history" ? (
          <History />
        ) : (
          <Start />
        )}
      </main>
    </>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
