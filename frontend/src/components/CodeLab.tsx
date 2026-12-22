import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { CodeRunOut } from "../api/types";

interface Props {
  lessonId: string;
  initialCode: string;
}

const STATUS_CLASS: Record<string, string> = {
  succeeded: "ok",
  syntax_error: "bad",
  runtime_error: "bad",
  timeout: "warn",
  rejected: "warn",
  error: "bad",
};

export default function CodeLab({ lessonId, initialCode }: Props) {
  const [code, setCode] = useState(initialCode);
  const [stdin, setStdin] = useState("");
  const [result, setResult] = useState<CodeRunOut | null>(null);
  const [review, setReview] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setCode(initialCode);
    setResult(null);
    setReview(null);
    setError(null);
  }, [initialCode, lessonId]);

  const runCode = async () => {
    setBusy(true);
    setError(null);
    setReview(null);
    try {
      const response = await api.post<CodeRunOut>("/labs/runs", {
        code,
        lesson_id: lessonId,
        stdin,
      });
      setResult(response);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The code could not be executed.");
    } finally {
      setBusy(false);
    }
  };

  const requestReview = async () => {
    if (!result) return;
    setReviewing(true);
    setError(null);
    try {
      const response = await api.post<{ review: string }>(`/labs/runs/${result.id}/review`);
      setReview(response.review);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The AI review failed.");
    } finally {
      setReviewing(false);
    }
  };

  return (
    <div className="panel stack">
      <div className="section-head" style={{ margin: 0 }}>
        <div>
          <h2 style={{ fontSize: 18 }}>Coding laboratory</h2>
          <p>Runs in an isolated sandbox process — never inside the API server.</p>
        </div>
        {result && (
          <span className={`badge ${STATUS_CLASS[result.status] ?? ""}`}>{result.status}</span>
        )}
      </div>
      <textarea
        value={code}
        spellCheck={false}
        onChange={(event) => setCode(event.target.value)}
        style={{ minHeight: 220 }}
        aria-label="Python code"
      />
      <details>
        <summary className="muted" style={{ fontSize: 12, cursor: "pointer" }}>
          Standard input (optional)
        </summary>
        <textarea value={stdin} onChange={(event) => setStdin(event.target.value)} style={{ minHeight: 60 }} />
      </details>
      <div className="actions" style={{ marginTop: 4 }}>
        <button className="btn primary" onClick={runCode} disabled={busy || !code.trim()}>
          {busy ? "Running…" : "Run code"}
        </button>
        <button className="btn" onClick={requestReview} disabled={!result || reviewing}>
          {reviewing ? "Reviewing…" : "AI code review"}
        </button>
        {result && (
          <span className="muted" style={{ fontSize: 12 }}>
            exit {result.exit_code ?? "—"} · {result.duration_ms} ms
          </span>
        )}
      </div>
      {error && <p className="error">{error}</p>}
      {result && (
        <div className="stack" style={{ gap: 8 }}>
          {result.stdout && <pre className="code">{result.stdout}</pre>}
          {result.stderr && (
            <pre className="code" style={{ color: "var(--red)" }}>
              {result.stderr}
            </pre>
          )}
          {!result.stdout && !result.stderr && (
            <p className="muted" style={{ fontSize: 12 }}>
              Program produced no output.
            </p>
          )}
        </div>
      )}
      {review && (
        <div className="callout" style={{ whiteSpace: "pre-wrap" }}>
          <strong>AI code review</strong>
          {"\n"}
          {review}
        </div>
      )}
    </div>
  );
}
