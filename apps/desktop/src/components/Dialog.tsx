import { useEffect, useId, useRef, type ReactNode } from "react";

interface DialogProps {
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Modal dialog with animated backdrop, Escape handling, scrollable body and
 * a focus trap: focus moves into the dialog on open, cycles inside it with
 * Tab and returns to the element that opened it on close.
 */
export default function Dialog({ title, onClose, children, wide }: DialogProps) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = dialogRef.current;
    if (!node) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    node.focus();

    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = Array.from(node.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (focusable.length === 0) {
        event.preventDefault();
        node.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (event.shiftKey) {
        if (active === first || active === node || !node.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !node.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      if (previous?.isConnected) previous.focus();
    };
  }, [onClose]);

  return (
    <div
      className="vf-dialog-backdrop"
      onClick={onClose}
      role="presentation"
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        data-wide={wide ? "true" : "false"}
        className="vf-dialog focus:outline-none"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="vf-dialog-head">
          <h2 id={titleId} className="vf-dialog-title">
            {title}
          </h2>
          <button
            onClick={onClose}
            className="vf-icon-btn hover:bg-[var(--vf-panel-3)]"
            aria-label="Close dialog"
          >
            ✕
          </button>
        </header>
        <div className="vf-dialog-body vf-scroll">{children}</div>
      </div>
    </div>
  );
}
