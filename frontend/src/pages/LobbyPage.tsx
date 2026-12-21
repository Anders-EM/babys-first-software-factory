import { ConnectionStatus, MessageForm, MessageList } from "../components/Chat";
import { useLobby } from "../hooks/useLobby";

export function LobbyPage() {
  const { status, name, messages, notice, send } = useLobby();

  return (
    <main className="lobby">
      <header className="lobby-header">
        <h1>Software Factory Lobby</h1>
        <ConnectionStatus status={status} name={name} />
      </header>

      <MessageList messages={messages} ownName={name} notice={notice} />
      <MessageForm connected={status === "connected"} send={send} />

      <footer className="lobby-footer">
        <a href="/api/health">API health</a> · <a href="/docs">API docs</a>
      </footer>
    </main>
  );
}
