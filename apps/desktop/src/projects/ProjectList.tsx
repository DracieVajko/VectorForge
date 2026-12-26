import { useCallback, useEffect, useState } from "react";

import Dialog from "../components/Dialog";
import { Empty, ErrorNote, IconButton } from "../components/controls";
import { useT } from "../i18n";
import { deleteProject, fetchProjects, type ProjectSummary } from "../services/api";
import { describe, type Problem } from "../services/errors";
import { forgetProject, openProject } from "../stores/project";
import { showError } from "../stores/toast";
import { ask } from "../stores/ui";

/** Saved projects, newest first. `limit` is for the start screen. */
export function ProjectList({ limit, onOpen }: { limit?: number; onOpen?: () => void }) {
  const { t, date } = useT();
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);

  const refresh = useCallback(() => {
    fetchProjects()
      .then(({ projects: found }) => {
        setProjects([...found].sort((a, b) => b.updated_at.localeCompare(a.updated_at)));
        setProblem(null);
      })
      .catch((error: unknown) => setProblem(describe(error)));
  }, []);
  useEffect(refresh, [refresh]);

  async function remove(project: ProjectSummary) {
    const answer = await ask({
      title: t("projects.delete_title"),
      text: t("projects.delete_text", { name: project.name }),
      action: t("common.delete"),
      danger: true,
    });
    if (answer !== "action") return;
    try {
      await deleteProject(project.project_id);
      forgetProject(project.project_id);
    } catch (error) {
      showError(error);
    }
    refresh();
  }

  if (problem) return <ErrorNote {...problem} title={t("common.details")} />;
  if (!projects) return <p className="hint">{t("common.loading")}</p>;
  if (projects.length === 0) {
    return limit ? null : <Empty icon="projects"><p>{t("projects.none")}</p></Empty>;
  }
  return (
    <ul className="list">
      {projects.slice(0, limit).map((project) => (
        <li key={project.project_id}>
          <button
            type="button"
            className="list-main"
            onClick={() => void openProject(project.project_id).then((done) => done && onOpen?.())}
          >
            <strong>{project.name}</strong>
            <span className="hint">{date(project.updated_at)}</span>
          </button>
          <IconButton
            icon="trash"
            label={t("projects.delete", { name: project.name })}
            onClick={() => void remove(project)}
          />
        </li>
      ))}
    </ul>
  );
}

export default function ProjectsDialog({ onClose }: { onClose: () => void }) {
  const { t } = useT();
  return (
    <Dialog title={t("projects.title")} onClose={onClose}>
      <ProjectList onOpen={onClose} />
    </Dialog>
  );
}
