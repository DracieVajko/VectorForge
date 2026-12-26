import { useEffect, useRef, useState } from "react";

import { useT } from "../i18n";
import { closeProject, saveNow, useProject } from "../stores/project";
import { useUi, type DialogId } from "../stores/ui";
import { useWorkspace } from "../stores/workspace";
import { Button, IconButton } from "./controls";
import Icon, { type IconName } from "./Icon";

const MENU: readonly { id: DialogId; icon: IconName }[] = [
  { id: "projects", icon: "projects" },
  { id: "batch", icon: "batch" },
  { id: "datasets", icon: "datasets" },
  { id: "computer", icon: "computer" },
  { id: "settings", icon: "settings" },
];

export default function TopBar({ onOpen }: { onOpen: () => void }) {
  const { t } = useT();
  const { artwork, source, version, past, future } = useWorkspace();
  const { undo, redo } = useWorkspace.getState();
  const { name, savedVersion, saving, setName } = useProject();
  const update = useUi((state) => state.update);
  const openSettings = useUi((state) => state.openSettings);
  const open = useUi((state) => state.open);
  const unsaved = artwork !== null && version !== savedVersion;

  return (
    <header className="top">
      <button type="button" className="brand" onClick={() => void closeProject()} title={t("top.home")}>
        <img src="./icon.png" alt="" width={28} height={28} />
        <span>VectorForge</span>
      </button>
      {(artwork || source) && (
        <div className="document">
          <input
            className="document-name"
            aria-label={t("project.name")}
            placeholder={t("project.untitled")}
            maxLength={200}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
          {artwork && (
            <span className="hint" role="status">
              {t(saving ? "project.saving" : unsaved ? "project.unsaved" : "project.is_saved")}
            </span>
          )}
        </div>
      )}
      <div className="top-actions">
        {update?.newer && (
          <Button onClick={() => openSettings("updates")}>
            {t("update.available", { version: update.latest })}
          </Button>
        )}
        {artwork && (
          <>
            <IconButton icon="undo" label={t("top.undo")} keys="Ctrl+Z" disabled={past.length === 0} onClick={undo} />
            <IconButton icon="redo" label={t("top.redo")} keys="Ctrl+Y" disabled={future.length === 0} onClick={redo} />
            <Button className="collapse" icon="save" title="Ctrl+S" disabled={!unsaved} busy={saving} onClick={() => void saveNow()}>
              {t("common.save")}
            </Button>
          </>
        )}
        {(artwork || source) && (
          <Button className="collapse" icon="open" title="Ctrl+O" onClick={onOpen}>
            {t("top.open")}
          </Button>
        )}
        {artwork && (
          <Button className="collapse" kind="primary" icon="export" title="Ctrl+E" onClick={() => open("export")}>
            {t("top.export")}
          </Button>
        )}
        <Menu />
      </div>
    </header>
  );
}

function Menu() {
  const { t } = useT();
  const open = useUi((state) => state.open);
  const [shown, setShown] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!shown) return;
    box.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    const away = (event: globalThis.PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setShown(false);
    };
    window.addEventListener("pointerdown", away);
    return () => window.removeEventListener("pointerdown", away);
  }, [shown]);

  function onKeyDown(event: React.KeyboardEvent) {
    const items = Array.from(box.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? []);
    const at = items.indexOf(document.activeElement as HTMLElement);
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step && at >= 0) {
      event.preventDefault();
      items[(at + step + items.length) % items.length].focus();
    } else if (event.key === "Escape" && shown) {
      setShown(false);
      box.current?.querySelector<HTMLElement>("button")?.focus();
    } else if (event.key === "Tab") {
      setShown(false);
    }
  }

  return (
    <div className="menu" ref={box} onKeyDown={onKeyDown}>
      <IconButton
        icon="more"
        label={t("top.menu")}
        aria-haspopup="menu"
        aria-expanded={shown}
        onClick={() => setShown(!shown)}
      />
      {shown && (
        <div className="menu-list" role="menu" aria-label={t("top.menu")}>
          {MENU.map(({ id, icon }) => (
            <button
              key={id}
              type="button"
              role="menuitem"
              onClick={() => {
                // The dialog gives focus back to where it was: not to this item.
                box.current?.querySelector<HTMLElement>("button")?.focus();
                setShown(false);
                open(id);
              }}
            >
              <Icon name={icon} />
              {t(`${id}.title`)}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
