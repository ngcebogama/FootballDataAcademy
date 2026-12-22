import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import type { AuditLogOut, ProgrammeSummary, UsageSummary, UserDetail } from "../api/types";

interface LearnerRow {
  user_id: string;
  email: string;
  full_name: string;
  enrollment_status: string;
  lessons_completed: number;
  lessons_total: number;
  progress_percent: number;
}

export default function Admin() {
  const { hasPermission } = useAuth();
  const canUsers = hasPermission("users:manage");
  const canAudit = hasPermission("audit:read");
  const canAi = hasPermission("ai:admin");
  const canCurriculum = hasPermission("curriculum:write");
  const canProgress = hasPermission("progress:read_all");

  const [users, setUsers] = useState<UserDetail[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogOut[]>([]);
  const [usage, setUsage] = useState<UsageSummary | null>(null);
  const [learners, setLearners] = useState<LearnerRow[]>([]);
  const [programme, setProgramme] = useState<ProgrammeSummary | null>(null);
  const [outline, setOutline] = useState("");
  const [importResult, setImportResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      if (canUsers) setUsers(await api.get<UserDetail[]>("/admin/users"));
      if (canAudit) setAuditLogs(await api.get<AuditLogOut[]>("/admin/audit-logs?limit=30"));
      if (canAi) setUsage(await api.get<UsageSummary>("/tutor/usage"));
      if (canProgress) {
        const programmes = await api.get<ProgrammeSummary[]>("/curriculum/programmes");
        if (programmes.length > 0) {
          setProgramme(programmes[0]);
          setLearners(await api.get<LearnerRow[]>(`/admin/programmes/${programmes[0].id}/learners`));
        }
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load administration data.");
    }
  }, [canUsers, canAudit, canAi, canProgress]);

  useEffect(() => {
    void load();
  }, [load]);

  const exportOutline = async () => {
    if (!programme) return;
    setBusy(true);
    setError(null);
    try {
      const document = await api.get<Record<string, unknown>>(`/curriculum/export/${programme.slug}`);
      setOutline(JSON.stringify(document, null, 2));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Export failed.");
    } finally {
      setBusy(false);
    }
  };

  const importOutline = async () => {
    setBusy(true);
    setError(null);
    setImportResult(null);
    try {
      const payload = JSON.parse(outline) as Record<string, unknown>;
      const result = await api.post<Record<string, unknown>>("/curriculum/import", {
        payload,
        replace_existing: true,
      });
      setImportResult(JSON.stringify(result));
      await load();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Import failed — the text area must contain a valid outline JSON document.",
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="section-head">
        <div>
          <h2>Administration</h2>
          <p>Curriculum authoring, learner oversight, audit trail and AI cost control.</p>
        </div>
      </div>
      {error && <p className="error">{error}</p>}

      {canCurriculum && (
        <div className="panel stack" style={{ marginBottom: 16 }}>
          <h3 style={{ margin: 0 }}>Curriculum plug-and-play (JSON outline)</h3>
          <p className="muted" style={{ fontSize: 12 }}>
            Export the active programme, edit it (modules, lessons, blocks, quizzes, projects) and
            import it back. Imports are idempotent and bump the programme version.
          </p>
          <div className="actions" style={{ marginTop: 0 }}>
            <button className="btn" onClick={exportOutline} disabled={busy || !programme}>
              Load current outline
            </button>
            <button className="btn primary" onClick={importOutline} disabled={busy || !outline.trim()}>
              Validate &amp; import
            </button>
            {importResult && (
              <span className="muted" style={{ fontSize: 12 }}>Imported: {importResult}</span>
            )}
          </div>
          <textarea
            value={outline}
            onChange={(event) => setOutline(event.target.value)}
            placeholder='{"programme": {"slug": "...", "title": "..."}, "modules": [...], "quizzes": [...], "projects": [...]}'
            style={{ minHeight: 200 }}
          />
        </div>
      )}

      {usage && (
        <div className="panel" style={{ marginBottom: 16 }}>
          <h3 style={{ marginTop: 0 }}>AI usage &amp; cost ({usage.month})</h3>
          <div className="stats" style={{ marginBottom: 0 }}>
            <div className="stat">
              <strong>{usage.requests}</strong>
              <span>Requests</span>
            </div>
            <div className="stat">
              <strong>{usage.total_tokens}</strong>
              <span>Tokens</span>
            </div>
            <div className="stat">
              <strong>${usage.cost_usd.toFixed(4)}</strong>
              <span>Spend</span>
            </div>
            <div className="stat">
              <strong>${usage.budget_remaining_usd.toFixed(2)}</strong>
              <span>Budget left</span>
            </div>
          </div>
        </div>
      )}

      {canProgress && (
        <div className="panel" style={{ marginBottom: 16 }}>
          <h3 style={{ marginTop: 0 }}>Learner progress — {programme?.title ?? "programme"}</h3>
          <table>
            <thead>
              <tr>
                <th>Learner</th>
                <th>Status</th>
                <th>Lessons</th>
                <th>Progress</th>
              </tr>
            </thead>
            <tbody>
              {learners.map((row) => (
                <tr key={row.user_id}>
                  <td>{row.full_name || row.email}</td>
                  <td>{row.enrollment_status}</td>
                  <td>
                    {row.lessons_completed}/{row.lessons_total}
                  </td>
                  <td>{row.progress_percent}%</td>
                </tr>
              ))}
              {learners.length === 0 && (
                <tr>
                  <td colSpan={4} className="muted">No learners enrolled yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {canUsers && (
        <div className="panel" style={{ marginBottom: 16 }}>
          <h3 style={{ marginTop: 0 }}>Users</h3>
          <table>
            <thead>
              <tr>
                <th>Email</th>
                <th>Name</th>
                <th>Roles</th>
                <th>Active</th>
              </tr>
            </thead>
            <tbody>
              {users.map((user) => (
                <tr key={user.id}>
                  <td>{user.email}</td>
                  <td>{user.full_name}</td>
                  <td>{user.roles.join(", ")}</td>
                  <td>{user.is_active ? "yes" : "no"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {canAudit && (
        <div className="panel">
          <h3 style={{ marginTop: 0 }}>Audit trail (latest 30)</h3>
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Action</th>
                <th>Resource</th>
              </tr>
            </thead>
            <tbody>
              {auditLogs.map((entry) => (
                <tr key={entry.id}>
                  <td>{new Date(entry.created_at).toLocaleString()}</td>
                  <td>{entry.action}</td>
                  <td>
                    {entry.resource_type} {entry.resource_id.slice(0, 8)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

