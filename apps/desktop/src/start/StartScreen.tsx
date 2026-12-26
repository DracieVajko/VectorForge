import { Button } from "../components/controls";
import { useT } from "../i18n";
import { ProjectList } from "../projects/ProjectList";
import { openSample } from "../stores/project";
import { useUi } from "../stores/ui";

/** The first thing a newcomer sees: what the app does and how to begin. */
export default function StartScreen({ onOpen }: { onOpen: () => void }) {
  const { t } = useT();
  const ready = useUi((state) => state.engine === "ready");
  return (
    <main className="start">
      <div className="start-inner">
        <h1>{t("start.title")}</h1>
        <p className="lead">{t("start.lead")}</p>
        <div className="row">
          <Button kind="primary" icon="open" onClick={onOpen}>
            {t("start.open")}
          </Button>
          <Button icon="picture" onClick={() => void openSample()}>
            {t("start.sample")}
          </Button>
        </div>
        <p className="hint">{t("start.drop")}</p>
        <ol className="steps">
          {(["open", "reconstruct", "export"] as const).map((step) => (
            <li key={step}>
              <strong>{t(`start.step.${step}`)}</strong>
              <span>{t(`start.step.${step}.about`)}</span>
            </li>
          ))}
        </ol>
        {ready && (
          <section className="recent" aria-label={t("start.recent")}>
            <h2>{t("start.recent")}</h2>
            <ProjectList limit={4} />
          </section>
        )}
      </div>
    </main>
  );
}
