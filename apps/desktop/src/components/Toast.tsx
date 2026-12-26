import { useEffect } from "react";

import { useT } from "../i18n";
import { useToast } from "../stores/toast";
import { Button, IconButton } from "./controls";

const INFO_MS = 6000;

/** Short messages. An error stays until the user closes it. */
export default function Toast() {
  const { t } = useT();
  const { toast, dismiss } = useToast();

  useEffect(() => {
    if (!toast || toast.tone === "error" || toast.action) return;
    const timer = setTimeout(dismiss, INFO_MS);
    return () => clearTimeout(timer);
  }, [toast, dismiss]);

  return (
    <div className="toast-place" role="status" aria-live="polite">
      {toast && (
        <div key={toast.id} className={`toast toast-${toast.tone}`}>
          <div className="toast-text">
            <p>{toast.message}</p>
            {toast.detail && (
              <details>
                <summary>{t("common.details")}</summary>
                <code>{toast.detail}</code>
              </details>
            )}
          </div>
          {toast.action && (
            <Button
              onClick={() => {
                toast.action?.run();
                dismiss();
              }}
            >
              {toast.action.label}
            </Button>
          )}
          <IconButton icon="close" label={t("common.close")} onClick={dismiss} />
        </div>
      )}
    </div>
  );
}
