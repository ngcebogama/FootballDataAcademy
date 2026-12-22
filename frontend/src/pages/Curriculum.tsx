import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { DashboardSummary, ProgrammeDetail, ProgrammeSummary } from "../api/types";

export default function Curriculum() {
  const [programmes, setProgrammes] = useState<ProgrammeSummary[]>([]);
  const [detail, setDetail] = useState<ProgrammeDetail | null>(null);
  const [dashboard, setDashboard] = useState<DashboardSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const list = await api.get<ProgrammeSummary[]>("/curriculum/programmes");
        setProgrammes(list);
        setDashboard(await api.get<DashboardSummary>("/learning/dashboard"));
        if (list.length > 0) {
          setDetail(await api.get<ProgrammeDetail>(`/curriculum/programmes/${list[0].slug}`));
        }
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Could not load the curriculum.");
      }
    })();
  }, []);

  return (
    <>
      <div className="section-head">
        <div>
          <h2>Curriculum</h2>
          <p>Select a lesson to open it in the Lesson Room with the coding lab and AI tutor.</p>
        </div>
        <select
          value={detail?.slug ?? ""}
          onChange={async (event) => {
            setDetail(await api.get<ProgrammeDetail>(`/curriculum/programmes/${event.target.value}`));
          }}
          style={{ maxWidth: 320 }}
        >
          {programmes.map((programme) => (
            <option key={programme.id} value={programme.slug}>
              {programme.title} (v{programme.version})
            </option>
          ))}
        </select>
      </div>

      {error && <p className="error">{error}</p>}

      {detail && (
        <div className="callout">
          <strong>{detail.title}</strong> — {detail.tagline}. {detail.module_count} modules,{" "}
          {detail.lesson_count} lessons, {detail.duration_weeks} weeks, level: {detail.level}.
        </div>
      )}

      {detail?.modules.map((module) => (
        <div key={module.id} style={{ marginBottom: 22 }}>
          <div className="section-head">
            <div>
              <h2 style={{ fontSize: 19 }}>{module.title}</h2>
              <p>{module.description}</p>
            </div>
            <span className="badge">{module.lessons.length} lessons</span>
          </div>
          <div className="grid">
            {module.lessons.map((lesson) => (
              <Link className="module" key={lesson.id} to={`/lessons/${lesson.id}`}>
                <div className="module-top" style={{ display: "flex", justifyContent: "space-between" }}>
                  <span className="week">
                    Lesson {lesson.position} · {lesson.estimated_minutes} min
                  </span>
                  <span className="badge">{lesson.competencies.map((c) => c.code).join(" · ") || "general"}</span>
                </div>
                <h3>{lesson.title}</h3>
                <p>{lesson.topic}</p>
                <p style={{ marginBottom: 0 }}>{lesson.objective}</p>
              </Link>
            ))}
          </div>
        </div>
      ))}

      {dashboard && dashboard.enrollments.length === 0 && detail && (
        <div className="panel">
          <p className="muted">
            You are not enrolled yet — completing any lesson or pressing “Enrol” on the overview
            page creates your enrolment and starts tracking progress.
          </p>
        </div>
      )}
    </>
  );
}
