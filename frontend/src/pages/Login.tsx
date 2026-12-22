import { useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";

export default function Login() {
  const { login, register } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "login") {
        await login(email, password);
      } else {
        await register(email, password, fullName);
      }
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="shell">
      <div className="brand" style={{ justifyContent: "center", marginBottom: 18 }}>
        <div className="logo">SFD</div>
        <div>
          <div className="eyebrow">Football Intelligence &amp; Development</div>
          <h1>FOOTBALL DATA ACADEMY</h1>
        </div>
      </div>
      <form className="panel auth" onSubmit={submit}>
        <div className="eyebrow">{mode === "login" ? "Sign in" : "Create learner account"}</div>
        <h2 style={{ marginTop: 6 }}>
          {mode === "login" ? "Welcome back" : "Start your programme"}
        </h2>
        <p className="muted">
          {mode === "login"
            ? "Use your academy account to resume your programme, assessments and coding lab."
            : "Learner accounts are created with the learner role. Instructor and admin accounts are provisioned by an administrator."}
        </p>

        {mode === "register" && (
          <>
            <label htmlFor="fullName">Full name</label>
            <input
              id="fullName"
              type="text"
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              autoComplete="name"
            />
          </>
        )}
        <label htmlFor="email">Email</label>
        <input
          id="email"
          type="email"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          autoComplete="email"
        />
        <label htmlFor="password">Password</label>
        <input
          id="password"
          type="password"
          required
          minLength={mode === "register" ? 10 : 1}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          autoComplete={mode === "login" ? "current-password" : "new-password"}
        />
        {mode === "register" && (
          <p className="muted" style={{ fontSize: 12 }}>
            At least 10 characters with a letter and a number.
          </p>
        )}
        {error && <p className="error">{error}</p>}
        <div className="actions">
          <button className="btn primary" type="submit" disabled={busy}>
            {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
          </button>
          <button
            className="btn"
            type="button"
            onClick={() => {
              setMode(mode === "login" ? "register" : "login");
              setError(null);
            }}
          >
            {mode === "login" ? "Need an account?" : "I already have an account"}
          </button>
        </div>
      </form>
    </div>
  );
}
