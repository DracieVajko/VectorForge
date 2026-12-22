import { useEffect } from "react";
import { useToast } from "../stores/toast";

/** Single transient notification rendered at the bottom-right of the shell. */
export default function Toast() {
  const message = useToast((s) => s.message);
  const nonce = useToast((s) => s.nonce);
  const clear = useToast((s) => s.clear);

  useEffect(() => {
    if (!message) return;
    const timer = window.setTimeout(clear, 2200);
    return () => window.clearTimeout(timer);
  }, [message, nonce, clear]);

  if (!message) return null;

  return (
    <div key={nonce} className="vf-toast-host" role="status" aria-live="polite">
      <span className="vf-pill vf-pill-info">VectorForge</span>
      <span>{message}</span>
    </div>
  );
}
