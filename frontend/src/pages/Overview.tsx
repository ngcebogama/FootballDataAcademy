import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { DashboardSummary, ProgrammeDetail, ProgrammeSummary } from "../api/types";

export default function Overview() {
  const [dashboard, setDashboard] = useState<DashboardSummary | null>(null);
  const [programme, setProgramme] = useState<ProgrammeDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [dash, programmes] = await Promise.all([
        api.get<DashboardSummary>("/learning/dashboard"),
        api.get<ProgrammeSummary[]>("/curriculum/programmes"),
      ]);
      setDashboard(dash);
      if (programmes.length > 0) {
        setProgramme(await api.get<ProgrammeDetail>(`/curriculum/programmes/${programmes[0].slug}`));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load your programme.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const enroll = async () => {
    if (!programme) return;
    setBusy(true);
    setError(null);
    try {
      await api.post("/learning/enroll", { programme_slug: programme.slug });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Enrolment failed.");
    } finally {
      setBusy(false);
    }
  };

  const enrollment = dashboard?.enrollments.find((row) => row.programme_id === programme?.id);
  const allLessons = programme?.modules.flatMap((module) => module.lessons) ?? [];

  return (
    <>
      <section className="hero">
        <div className="eyebrow">From football understanding to data capability</div>
        <h2>
          {programme?.title ?? "SFD Football Data Academy"}
        </h2>
        <p>{programme?.description ?? "Loading your learning pathway…"}</p>
        <div className="hero-meta">
          <span className="tag">Beginner-friendly</span>
          <span className="tag">Project-led</span>
          <span className="tag">Football-specific</span>
          {programme && <span className="tag">{programme.lesson_count} lessons</span>}
        </div>
        {programme && !enrollment && (
          <div className="actions">
            <button className="btn primary" onClick={enroll} disabled={busy}>
              {busy ? "Enrolling…" : "Enrol in this programme"}
            </button>
          </div>
        )}
      </section>

      {error && <p className="error">{error}</p>}

      <div className="stats">
        <div className="stat">
          <strong>
            {dashboard ? `${dashboard.lessons_completed}/${dashboard.lessons_total}` : "—"}
          </strong>
          <span>Lessons completed</span>
        </div>
        <div className="stat">
          <strong>{dashboard ? `${dashboard.progress_percent}%` : "—"}</strong>
          <span>Programme progress</span>
        </div>
        <div className="stat">
          <strong>{programme?.modules.length ?? "—"}</strong>
          <span>Weeks / modules</span>
        </div>
        <div className="stat">
          <strong>
            {dashboard?.latest_quiz_score != null ? `${dashboard.latest_quiz_score}%` : "—"}
          </strong>
          <span>Latest quiz score</span>
        </div>
      </div>

      <div className="section-head">
        <div>
          <h2>Your learning pathway</h2>
          <p>Four weeks. Seventeen focused lessons. One applied capstone.</p>
        </div>
        {enrollment && (
          <div style={{ minWidth: 220 }}>
            <div className="progress">
              <i style={{ width: `${enrollment.progress_percent}%` }} />
            </div>
            <p className="muted" style={{ fontSize: 11, marginTop: 6 }}>
              {enrollment.lessons_completed} of {enrollment.lessons_total} lessons complete
            </p>
          </div>
        )}
      </div>

      <div className="grid">
        {programme?.modules.map((module) => (
          <div className="card" key={module.id}>
            <div className="week">Week {module.position}</div>
            <h3 style={{ margin: "7px 0" }}>{module.title}</h3>
            <p className="muted" style={{ fontSize: 12 }}>{module.description}</p>
            <ul style={{ paddingLeft: 18, margin: "10px 0 0", fontSize: 12 }}>
              {module.lessons.map((lesson) => (
                <li key={lesson.id} style={{ marginBottom: 6 }}>
                  <Link to={`/lessons/${lesson.id}`}>{lesson.title}</Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>

      {dashboard && dashboard.competencies.length > 0 && (
        <>
          <div className="section-head" style={{ marginTop: 24 }}>
            <div>
              <h2>Competency evidence</h2>
              <p>Built from graded assessment evidence only.</p>
            </div>
          </div>
          <div className="panel">
            <table>
              <thead>
                <tr>
                  <th>Competency</th>
                  <th>Domain</th>
                  <th>Score</th>
                  <th>Level</th>
                  <th>Evidence</th>
                </tr>
              </thead>
              <tbody>
                {dashboard.competencies.map((row) => (
                  <tr key={row.code}>
                    <td>{row.name}</td>
                    <td>{row.domain}</td>
                    <td>{row.score.toFixed(0)}%</td>
                    <td>{row.level}/4</td>
                    <td>{row.evidence_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {allLessons.length === 0 && <div className="panel empty">No lessons published yet.</div>}
    </>
  );
}
