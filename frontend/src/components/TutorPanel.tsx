import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { ChatResponse, ConversationDetail, MessageOut, TutorInfo } from "../api/types";

interface Props {
  lessonId?: string;
}

export default function TutorPanel({ lessonId }: Props) {
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageOut[]>([]);
  const [input, setInput] = useState("");
  const [info, setInfo] = useState<TutorInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    api
      .get<TutorInfo>("/tutor/info")
      .then(setInfo)
      .catch(() => setInfo(null));
  }, []);

  useEffect(() => {
    setConversationId(null);
    setMessages([]);
    setError(null);
  }, [lessonId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "nearest" });
  }, [messages]);

  const send = async () => {
    const text = input.trim();
    if (!text) return;
    setBusy(true);
    setError(null);
    setMessages((prev) => [
      ...prev,
      {
        id: `local-${Date.now()}`,
        role: "user",
        content: text,
        model: null,
        created_at: new Date().toISOString(),
        latency_ms: 0,
      },
    ]);
    setInput("");
    try {
      let id = conversationId;
      if (!id) {
        const created = await api.post<ConversationDetail>("/tutor/conversations", {
          lesson_id: lessonId ?? null,
          mode: "tutor",
        });
        id = created.id;
        setConversationId(id);
      }
      const reply = await api.post<ChatResponse>(`/tutor/conversations/${id}/messages`, {
        message: text,
      });
      setMessages((prev) => [...prev, reply.message]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The tutor could not answer.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="panel stack">
      <div className="section-head" style={{ margin: 0 }}>
        <div>
          <h2 style={{ fontSize: 18 }}>AI tutor</h2>
          <p>One concept at a time, first principles, football examples.</p>
        </div>
        {info && (
          <span className={`badge ${info.online ? "ok" : "warn"}`} title={`${info.provider} / ${info.model}`}>
            {info.online ? "LLM connected" : "offline mode"}
          </span>
        )}
      </div>
      <div className="chat">
        {messages.length === 0 && (
          <p className="muted" style={{ fontSize: 12 }}>
            Ask about the concept in this lesson, paste an error message, or request an exercise.
          </p>
        )}
        {messages.map((message) => (
          <div key={message.id} className={`bubble ${message.role === "user" ? "user" : "assistant"}`}>
            {message.content}
          </div>
        ))}
        <div ref={endRef} />
      </div>
      {error && <p className="error">{error}</p>}
      <div className="actions" style={{ marginTop: 4 }}>
        <input
          type="text"
          value={input}
          placeholder="Explain per-90 normalisation with a striker example…"
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              void send();
            }
          }}
        />
        <button className="btn primary" onClick={send} disabled={busy || !input.trim()}>
          {busy ? "Thinking…" : "Send"}
        </button>
      </div>
      {info && (
        <p className="muted" style={{ fontSize: 11, margin: 0 }}>
          {info.provider} · {info.model} · spend this month ${info.monthly_spend_usd.toFixed(4)} of $
          {info.monthly_budget_usd.toFixed(2)}
        </p>
      )}
    </div>
  );
}
