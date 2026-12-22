import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import type { ProjectOut, SubmissionOut } from "../api/types";

function ReviewForm({ submission, onReviewed }: { submission: SubmissionOut; onReviewed: () => void }) {
  const [score, setScore] = useState(submission.score || 0);
  const [feedback, setFeedback] = useState(submission.feedback);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submitReview = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/projects/submissions/${submission.id}/review`, {
        status: "graded",
        score: Number(score),
        max_score: 100,
        feedback,
      });
      onReviewed();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Review failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ marginTop: 10 }}>
      <label>Score (out of 100)</label>
      <input type="text" value={score} onChange={(event) => setScore(Number(event.target.value) || 0)} />
      <label>Feedback</label>
      <textarea value={feedback} onChange={(event) => setFeedback(event.target.value)} style={{ minHeight: 70 }} />
      {error && <p className="error">{error}</p>}
      <div className="actions" style={{ marginTop: 8 }}>
        <button className="btn primary" onClick={submitReview} disabled={busy}>
          {busy ? "Saving…" : "Commit grade"}
        </button>
      </div>
    </div>
  );
}

export default function Projects() {
  const { hasPermission } = useAuth();
  const reviewer = hasPermission("projects:review");
  const [projects, setProjects] = useState<ProjectOut[]>([]);
  const [submissions, setSubmissions] = useState<SubmissionOut[]>([]);
  const [selectedProject, setSelectedProject] = useState("");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [showAll, setShowAll] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [projectList, submissionList] = await Promise.all([
        api.get<ProjectOut[]>("/projects"),
        api.get<SubmissionOut[]>(
          `/projects/submissions${showAll && reviewer ? "?all_learners=true" : ""}`,
        ),
      ]);
      setProjects(projectList);
      setSubmissions(submissionList);
      if (!selectedProject && projectList.length > 0) setSelectedProject(projectList[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load projects.");
    }
  }, [reviewer, selectedProject, showAll]);

  useEffect(() => {
    void load();
  }, [load]);

  const createSubmission = async (submit: boolean) => {
    setBusy(true);
    setError(null);
    try {
      await api.post("/projects/submissions", { project_id: selectedProject, title, content, submit });
      setTitle("");
      setContent("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the submission.");
    } finally {
      setBusy(false);
    }
  };

  const submitDraft = async (submission: SubmissionOut) => {
    await api.patch(`/projects/submissions/${submission.id}`, { submit: true });
    await load();
  };

  return (
    <>
      <div className="section-head">
        <div>
          <h2>Practical project studio</h2>
          <p>Turn each week's learning into a reusable SFD capability.</p>
        </div>
        {reviewer && (
          <label style={{ display: "flex", gap: 8, alignItems: "center", margin: 0 }}>
            <input
              type="checkbox"
              checked={showAll}
              onChange={(event) => setShowAll(event.target.checked)}
              style={{ width: "auto" }}
            />
            Show all learners' submissions
          </label>
        )}
      </div>

      {error && <p className="error">{error}</p>}

      <div className="grid">
        {projects.map((project) => (
          <div className="card" key={project.id}>
            <div className="week">Project {project.position}</div>
            <h3 style={{ margin: "7px 0" }}>{project.title}</h3>
            <p className="muted" style={{ fontSize: 12 }}>{project.description}</p>
            <ul style={{ fontSize: 12, paddingLeft: 18 }}>
              {project.checklist.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        ))}
      </div>

      <div className="panel stack" style={{ marginTop: 16 }}>
        <h3 style={{ margin: 0 }}>New submission</h3>
        <div>
          <label>Project</label>
          <select value={selectedProject} onChange={(event) => setSelectedProject(event.target.value)}>
            {projects.map((project) => (
              <option key={project.id} value={project.id}>
                {project.title}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label>Title</label>
          <input type="text" value={title} onChange={(event) => setTitle(event.target.value)} />
        </div>
        <div>
          <label>Work (notes, findings, code references)</label>
          <textarea value={content} onChange={(event) => setContent(event.target.value)} />
        </div>
        <div className="actions" style={{ marginTop: 4 }}>
          <button className="btn" onClick={() => createSubmission(false)} disabled={busy || !selectedProject}>
            Save draft
          </button>
          <button className="btn primary" onClick={() => createSubmission(true)} disabled={busy || !selectedProject}>
            Submit for review
          </button>
        </div>
      </div>

      <div className="section-head" style={{ marginTop: 24 }}>
        <div>
          <h2 style={{ fontSize: 19 }}>Submissions</h2>
          <p>Instructor review is the only path to a grade.</p>
        </div>
      </div>
      {submissions.length === 0 && <div className="panel muted">No submissions yet.</div>}
      {submissions.map((submission) => (
        <div className="panel" key={submission.id} style={{ marginBottom: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <strong>{submission.title || "Untitled submission"}</strong>
            <span
              className={`badge ${
                submission.status === "graded" ? "ok" : submission.status === "submitted" ? "warn" : ""
              }`}
            >
              {submission.status}
            </span>
          </div>
          <p className="muted" style={{ fontSize: 12, whiteSpace: "pre-wrap" }}>
            {submission.content}
          </p>
          {submission.status === "graded" && (
            <p style={{ fontSize: 12 }}>
              Score: {submission.score}/{submission.max_score} — {submission.feedback}
            </p>
          )}
          {(submission.status === "draft" || submission.status === "changes_requested") && (
            <div className="actions" style={{ marginTop: 8 }}>
              <button className="btn" onClick={() => submitDraft(submission)}>
                Submit this draft
              </button>
            </div>
          )}
          {reviewer && submission.status !== "draft" && (
            <ReviewForm submission={submission} onReviewed={load} />
          )}
        </div>
      ))}
    </>
  );
}

