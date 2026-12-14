import type { Health } from "../types";

interface Props {
  health: Health | null;
  unreachable: boolean;
  onRecheck: () => void;
}

/** Says what is missing before anyone waits for an answer that cannot come. */
export function HealthBanner({ health, unreachable, onRecheck }: Props) {
  let message: string | null = null;
  if (unreachable) message = "Cannot reach the Sanad server. Start it with `sanad serve`.";
  else if (health && !health.llm.available)
    message = `The language model is not ready: ${health.llm.detail}`;
  if (!message) return null;
  return (
    <div className="banner" role="alert">
      <p>{message}</p>
      <button type="button" onClick={onRecheck}>
        Check again
      </button>
    </div>
  );
}
