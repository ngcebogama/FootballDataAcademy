import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { Block, LessonDetail, ProgrammeDetail } from "../api/types";
import CodeLab from "../components/CodeLab";
import TutorPanel from "../components/TutorPanel";

const BLOCK_TITLES: Record<string, string> = {
  concept: "Core concept",
  football_application: "Football application",
  code_example: "Worked example",
  exercise: "Practice exercise",
  deliverable: "Expected deliverable",
};

export default function LessonRoom() {
  const { lessonId } = useParams<{ lessonId: string }>();
  const navigate = useNavigate();
  const [lesson, setLesson] = useState<LessonDetail | null>(null);
  const [siblings, setSiblings] = useState<{ id: string; title: string }[]>([]);
  const [completed, setCompleted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const startedAt = useRef<number>(Date.now());

  const load = useCallback(async () => {
    if (!lessonId) return;
    setError(null);
    try {
      const detail = await api.get<LessonDetail>(`/curriculum/lessons/${lessonId}`);
      setLesson(detail);
      startedAt.current = Date.now();
      const programme = await api.get<ProgrammeDetail>(
        `/curriculum/programmes/${detail.programme_slug}`,
      );
      setSiblings(
        programme.modules.flatMap((module) =>
          module.lessons.map((item) => ({ id: item.id, title: item.title })),
        ),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load this lesson.");
    }
  }, [lessonId]);

  useEffect(() => {
    setCompleted(false);
    void load();
  }, [load]);

  const markComplete = async () => {
    if (!lesson) return;
    setSaving(true);
    try {
      const seconds = Math.max(Math.round((Date.now() - startedAt.current) / 1000), 1);
      await api.put(`/learning/lessons/${lesson.id}/progress`, {
        status: "completed",
        time_spent_seconds: seconds,
      });
      setCompleted(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save your progress.");
    } finally {
      setSaving(false);
    }
  };

  const codeSample = lesson?.blocks.find((block) => block.kind === "code_example")?.code ?? "";
  const index = siblings.findIndex((row) => row.id === lessonId);
  const previous = index > 0 ? siblings[index - 1] : null;
  const next = index >= 0 && index < siblings.length - 1 ? siblings[index + 1] : null;

  if (error && !lesson) return <p className="error">{error}</p>;
  if (!lesson) return <div className="panel">Loading lesson…</div>;

  const renderBlock = (block: Block) => {
    if (block.kind === "code_example") {
      return (
        <div key={block.id}>
          <h3>{block.title || BLOCK_TITLES.code_example}</h3>
          <pre className="code">{block.code}</pre>
        </div>
      );
    }
    if (block.kind === "exercise" || block.kind === "deliverable") {
      return (
        <div className="callout" key={block.id}>
          <strong>{block.title || BLOCK_TITLES[block.kind]}</strong>
          <br />
          {block.body}
        </div>
      );
    }
    return (
      <div key={block.id}>
        <h3>{block.title || BLOCK_TITLES[block.kind] || block.kind}</h3>
        <p>{block.body}</p>
      </div>
    );
  };

  return (
    <>
      <div className="section-head">
        <div>
          <div className="eyebrow">
            {lesson.module_title} · Lesson {lesson.position}
          </div>
          <h2>{lesson.title}</h2>
          <p>{lesson.topic}</p>
        </div>
        <span className={`badge ${completed ? "ok" : ""}`}>
          {completed ? "completed" : "in progress"}
        </span>
      </div>

      <div className="callout">
        <strong>Objective:</strong> {lesson.objective}
        {lesson.competencies.length > 0 && (
          <div className="actions" style={{ marginTop: 8 }}>
            {lesson.competencies.map((competency) => (
              <span className="tag" key={competency.id}>
                {competency.code} — {competency.name}
              </span>
            ))}
          </div>
        )}
      </div>

      {error && <p className="error">{error}</p>}

      <div className="split">
        <div className="panel lesson">
          {lesson.blocks.map(renderBlock)}
          <div className="actions">
            <button
              className="btn"
              disabled={!previous}
              onClick={() => previous && navigate(`/lessons/${previous.id}`)}
            >
              ← Previous
            </button>
            <button className="btn primary" onClick={markComplete} disabled={saving || completed}>
              {completed ? "Completed ✓" : saving ? "Saving…" : "Mark complete"}
            </button>
            <button className="btn" disabled={!next} onClick={() => next && navigate(`/lessons/${next.id}`)}>
              Next →
            </button>
          </div>
        </div>

        <div className="stack">
          <CodeLab lessonId={lesson.id} initialCode={codeSample} />
          <TutorPanel lessonId={lesson.id} />
        </div>
      </div>
    </>
  );
}
