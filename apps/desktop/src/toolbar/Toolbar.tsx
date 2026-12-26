import { TOOLS } from "../canvas/tools";
import { IconButton } from "../components/controls";
import { useT } from "../i18n";
import { useWorkspace } from "../stores/workspace";

const center = () => {
  const box = document.getElementById("canvas")?.getBoundingClientRect();
  return { x: (box?.width ?? 0) / 2, y: (box?.height ?? 0) / 2 };
};

/** Tools at the side of the canvas and the zoom under it. */
export function Tools() {
  const { t } = useT();
  const tool = useWorkspace((state) => state.tool);
  const active = useWorkspace((state) => state.artwork !== null && !state.showSource);
  const { setTool } = useWorkspace.getState();
  return (
    <div className="tools" role="toolbar" aria-label={t("tools.title")} aria-orientation="vertical">
      {TOOLS.map(({ id, icon, key }) => (
        <IconButton
          key={id}
          icon={icon}
          label={t(`tool.${id}`)}
          keys={key}
          aria-pressed={tool === id}
          disabled={!active && id !== "pan" && id !== "zoom"}
          onClick={() => setTool(id)}
        />
      ))}
    </div>
  );
}

export function ZoomBar() {
  const { t, number } = useT();
  const zoom = useWorkspace((state) => state.viewport.zoom);
  const both = useWorkspace((state) => state.artwork !== null && state.source !== null);
  const showSource = useWorkspace((state) => state.showSource);
  const { zoomBy, fit, setShowSource } = useWorkspace.getState();
  return (
    <div className="zoom-bar">
      {both && (
        <div className="segmented" role="group" aria-label={t("view.title")}>
          <button type="button" aria-pressed={showSource} onClick={() => setShowSource(true)}>
            {t("view.source")}
          </button>
          <button type="button" aria-pressed={!showSource} onClick={() => setShowSource(false)}>
            {t("view.result")}
          </button>
        </div>
      )}
      <div className="zoom-buttons">
        <button type="button" className="icon-btn" aria-label={t("zoom.out")} onClick={() => zoomBy(1 / 1.25, center())}>
          −
        </button>
        <output aria-label={t("zoom.level")}>{number(zoom * 100, 0)} %</output>
        <button type="button" className="icon-btn" aria-label={t("zoom.in")} onClick={() => zoomBy(1.25, center())}>
          +
        </button>
        <IconButton icon="fit" label={t("zoom.fit")} keys="0" onClick={fit} />
      </div>
    </div>
  );
}
