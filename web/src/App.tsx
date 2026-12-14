import { useEffect, useState } from "react";

import { getHealth } from "./api";
import type { Health } from "./types";

export function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [unreachable, setUnreachable] = useState(false);

  useEffect(() => {
    getHealth().then(setHealth, () => setUnreachable(true));
  }, []);

  return (
    <main className="app">
      <header className="masthead">
        <h1>
          Sanad <span lang="ar">سند</span>
        </h1>
        <p>Ask about Oman Vision 2040 in Arabic or English. Every answer cites its sources.</p>
      </header>
      <p className="status" role="status">
        {unreachable
          ? "Cannot reach the Sanad server."
          : health
            ? `${health.indexed_chunks} passages indexed · ${health.llm.model}`
            : "Connecting…"}
      </p>
    </main>
  );
}
