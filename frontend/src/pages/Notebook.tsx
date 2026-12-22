import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { NoteOut } from "../api/types";

function NoteEditor({ note, onSaved, onDeleted }: { note: NoteOut; onSaved: () => void; onDeleted: () => void }) {
  const [content, setContent] = useState(note.content);
  const [title, setTitle] = useState(note.title);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.patch(`/learning/notes/${note.id}`, { title, content });
      setSaved(true);
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the note.");
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    await api.delete(`/learning/notes/${note.id}`);
    onDeleted();
  };

  return (
    <div className="panel stack">
      <input
        type="text"
        value={title}
        placeholder="Note title"
        onChange={(event) => {
          setTitle(event.target.value);
          setSaved(false);
        }}
      />
      <textarea
        value={content}
        onChange={(event) => {
          setContent(event.target.value);
          setSaved(false);
        }}
      />
      {error && <p className="error">{error}</p>}
      <div className="actions" style={{ marginTop: 4 }}>
        <button className="btn primary" onClick={save} disabled={busy}>
          {busy ? "Saving…" : "Save note"}
        </button>
        <button className="btn danger" onClick={remove}>
          Delete
        </button>
        {saved && <span className="muted" style={{ fontSize: 12 }}>Saved to your account.</span>}
      </div>
    </div>
  );
}

export default function Notebook() {
  const [notes, setNotes] = useState<NoteOut[]>([]);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setNotes(await api.get<NoteOut[]>("/learning/notes"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load your notes.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post("/learning/notes", { title, content });
      setTitle("");
      setContent("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the note.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="section-head">
        <div>
          <h2>Learning notebook</h2>
          <p>Notes are stored against your account in PostgreSQL — not in this browser.</p>
        </div>
      </div>
      {error && <p className="error">{error}</p>}

      <div className="panel stack" style={{ marginBottom: 16 }}>
        <h3 style={{ margin: 0 }}>New note</h3>
        <input
          type="text"
          placeholder="Today I learned…"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
        />
        <textarea
          placeholder="Record definitions, code you wrote, errors you solved and questions to revisit."
          value={content}
          onChange={(event) => setContent(event.target.value)}
        />
        <div className="actions" style={{ marginTop: 4 }}>
          <button className="btn primary" onClick={create} disabled={busy || (!title && !content)}>
            {busy ? "Saving…" : "Add note"}
          </button>
        </div>
      </div>

      {notes.map((note) => (
        <NoteEditor key={note.id} note={note} onSaved={load} onDeleted={load} />
      ))}
      {notes.length === 0 && <div className="panel muted">No notes yet.</div>}
    </>
  );
}
