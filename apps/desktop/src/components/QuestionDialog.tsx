import { useT } from "../i18n";
import { useUi } from "../stores/ui";
import { Button } from "./controls";
import Dialog from "./Dialog";

export default function QuestionDialog() {
  const { t } = useT();
  const question = useUi((state) => state.question);
  if (!question) return null;
  const { title, text, action, other, danger, answer } = question;
  return (
    <Dialog
      title={title}
      onClose={() => answer("cancel")}
      footer={
        <>
          <Button onClick={() => answer("cancel")}>{t("common.cancel")}</Button>
          {other && <Button onClick={() => answer("other")}>{other}</Button>}
          <Button kind={danger ? "danger" : "primary"} onClick={() => answer("action")}>
            {action}
          </Button>
        </>
      }
    >
      <p>{text}</p>
    </Dialog>
  );
}
