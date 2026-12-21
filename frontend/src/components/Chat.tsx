import { Fragment, useEffect, useRef, useState, type FormEvent } from "react";
import type { ConnectionStatus as Status, Message, Notice, SendResult } from "../hooks/useLobby";

const MAX_BODY_CHARS = 500;

const STATUS_LABELS: Record<Status, string> = {
  connecting: "Connecting…",
  connected: "Connected",
  disconnected: "Disconnected, reconnecting…",
};

function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function ConnectionStatus({ status, name }: { status: Status; name: string | null }) {
  return (
    <p className={`lobby-status lobby-status-${status}`} role="status">
      {STATUS_LABELS[status]}
      {name && (
        <>
          {" · You are "}
          <strong>{name}</strong>
        </>
      )}
    </p>
  );
}

function NoticeItem({ notice }: { notice: Notice }) {
  const isWebLink = /^https?:\/\//i.test(notice.url);
  return (
    <li className="lobby-notice">
      <span className="lobby-author">Server</span>
      <p>
        {notice.text}{" "}
        {isWebLink ? (
          <a href={notice.url} target="_blank" rel="noopener noreferrer">
            Open the Jira board
          </a>
        ) : (
          notice.url
        )}
      </p>
    </li>
  );
}

export function MessageList({
  messages,
  ownName,
  notice,
}: {
  messages: Message[];
  ownName: string | null;
  notice: Notice | null;
}) {
  const listRef = useRef<HTMLOListElement>(null);

  useEffect(() => {
    const list = listRef.current;
    if (list) {
      list.scrollTop = list.scrollHeight;
    }
  }, [messages, notice]);

  return (
    <ol className="lobby-messages" ref={listRef} aria-live="polite" aria-label="Messages">
      {notice && notice.afterId === null && <NoticeItem notice={notice} />}
      {messages.length === 0 && <li className="lobby-empty">No messages yet. Say hello!</li>}
      {messages.map((message) => (
        <Fragment key={message.id}>
          <li className={message.author === ownName ? "own" : undefined}>
            <span className="lobby-author">{message.author}</span>
            <time dateTime={message.created_at}>{formatTime(message.created_at)}</time>
            <p>{message.body}</p>
          </li>
          {notice && notice.afterId === message.id && <NoticeItem notice={notice} />}
        </Fragment>
      ))}
    </ol>
  );
}

export function MessageForm({
  connected,
  send,
}: {
  connected: boolean;
  send: (body: string) => Promise<SendResult>;
}) {
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft.trim() || sending) {
      return;
    }
    setSending(true);
    setError(null);
    const result = await send(draft);
    setSending(false);
    if (result.ok) {
      setDraft("");
    } else {
      setError(result.error);
    }
  }

  return (
    <>
      <form className="lobby-form" onSubmit={onSubmit}>
        <label htmlFor="lobby-input" className="visually-hidden">
          Message
        </label>
        <input
          id="lobby-input"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          maxLength={MAX_BODY_CHARS}
          placeholder="Type a message"
          autoComplete="off"
          disabled={!connected}
        />
        <button type="submit" disabled={!connected || sending || !draft.trim()}>
          Send
        </button>
      </form>
      {error && (
        <p className="lobby-error" role="alert">
          {error}
        </p>
      )}
    </>
  );
}
