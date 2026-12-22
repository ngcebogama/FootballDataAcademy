import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { AttemptOut, AttemptStartResponse, QuestionPublic, QuizSummary } from "../api/types";

type AnswerMap = Record<string, { selected_index?: number; text?: string }>;

export default function Assessments() {
  const [quizzes, setQuizzes] = useState<QuizSummary[]>([]);
  const [attempt, setAttempt] = useState<AttemptStartResponse | null>(null);
  const [answers, setAnswers] = useState<AnswerMap>({});
  const [result, setResult] = useState<AttemptOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .get<QuizSummary[]>("/assessments/quizzes")
      .then(setQuizzes)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Could not load quizzes."));
  }, []);

  const start = async (quiz: QuizSummary) => {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const response = await api.post<AttemptStartResponse>(`/assessments/quizzes/${quiz.id}/attempts`);
      setAttempt(response);
      setAnswers({});
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start the assessment.");
    } finally {
      setBusy(false);
    }
  };

  const submit = async () => {
    if (!attempt) return;
    setBusy(true);
    setError(null);
    try {
      const payload = {
        answers: attempt.quiz.questions.map((question) => ({
          question_id: question.id,
          response: answers[question.id] ?? {},
        })),
      };
      const response = await api.post<AttemptOut>(
        `/assessments/attempts/${attempt.attempt_id}/submit`,
        payload,
      );
      setResult(response);
      setAttempt(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not submit the assessment.");
    } finally {
      setBusy(false);
    }
  };

  const selectOption = (question: QuestionPublic, optionIndex: number) => {
    setAnswers((prev) => ({ ...prev, [question.id]: { selected_index: optionIndex } }));
  };

  if (attempt) {
    return (
      <>
        <div className="section-head">
          <div>
            <h2>{attempt.quiz.title}</h2>
            <p>
              Pass mark {attempt.quiz.passing_percentage}% · attempt {attempt.attempts_used} of{" "}
              {attempt.attempts_used + attempt.attempts_remaining}
            </p>
          </div>
        </div>
        {error && <p className="error">{error}</p>}
        <div className="panel stack">
          {attempt.quiz.questions.map((question, index) => (
            <div key={question.id}>
              <div className="eyebrow">
                Question {index + 1} of {attempt.quiz.questions.length} · {question.points} point(s)
              </div>
              <h3 style={{ margin: "6px 0 10px" }}>{question.prompt}</h3>
              {question.kind === "multiple_choice" &&
                question.options.map((option, optionIndex) => {
                  const selected = answers[question.id]?.selected_index === optionIndex;
                  return (
                    <button
                      key={optionIndex}
                      className={`option${selected ? " selected" : ""}`}
                      onClick={() => selectOption(question, optionIndex)}
                    >
                      {String.fromCharCode(65 + optionIndex)}. {option}
                    </button>
                  );
                })}
              {question.kind !== "multiple_choice" && (
                <textarea
                  placeholder="Write your answer…"
                  value={answers[question.id]?.text ?? ""}
                  onChange={(event) =>
                    setAnswers((prev) => ({ ...prev, [question.id]: { text: event.target.value } }))
                  }
                  style={{ minHeight: 90 }}
                />
              )}
            </div>
          ))}
          <div className="actions">
            <button className="btn primary" onClick={submit} disabled={busy}>
              {busy ? "Submitting…" : "Submit assessment"}
            </button>
            <button className="btn" onClick={() => setAttempt(null)} disabled={busy}>
              Cancel attempt
            </button>
          </div>
          <p className="muted" style={{ fontSize: 11 }}>
            Grading happens on the server. Correct answers are only revealed after you submit.
          </p>
        </div>
      </>
    );
  }

  return (
    <>
      <div className="section-head">
        <div>
          <h2>Knowledge checks</h2>
          <p>Short formative assessments. Explanations are shown after submission.</p>
        </div>
      </div>
      {error && <p className="error">{error}</p>}

      {result && (
        <div className="panel stack" style={{ marginBottom: 16 }}>
          <div className="callout" style={{ margin: 0 }}>
            <strong>
              {result.quiz_title}: {result.score}/{result.max_score} ({result.percentage}%)
            </strong>{" "}
            — {result.passed ? "passed" : "not yet passed"}
            {result.pending_review > 0 &&
              ` · ${result.pending_review} answer(s) awaiting instructor review`}
          </div>
          {result.answers.map((answer, index) => (
            <div key={answer.question_id}>
              <div className="eyebrow">Question {index + 1}</div>
              <p style={{ margin: "4px 0" }}>{answer.prompt}</p>
              <p className="muted" style={{ fontSize: 12 }}>
                {answer.is_correct === null
                  ? "Awaiting instructor review."
                  : answer.is_correct
                    ? "Correct."
                    : "Not quite."}{" "}
                {answer.feedback}
              </p>
              {answer.correct_index != null && answer.options.length > 0 && (
                <p style={{ fontSize: 12 }}>
                  Correct answer: {String.fromCharCode(65 + answer.correct_index)}.{" "}
                  {answer.options[answer.correct_index]}
                </p>
              )}
            </div>
          ))}
        </div>
      )}

      <div className="grid">
        {quizzes.map((quiz) => (
          <div className="card" key={quiz.id}>
            <div className="week">{quiz.kind.replace("_", " ")}</div>
            <h3 style={{ margin: "7px 0" }}>{quiz.title}</h3>
            <p className="muted" style={{ fontSize: 12 }}>{quiz.description}</p>
            <p className="muted" style={{ fontSize: 12 }}>
              {quiz.question_count} questions · pass {quiz.passing_percentage}% · {quiz.max_attempts}{" "}
              attempts
            </p>
            <div className="actions" style={{ marginTop: 8 }}>
              <button className="btn primary" onClick={() => start(quiz)} disabled={busy}>
                {busy ? "Starting…" : "Start assessment"}
              </button>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}

