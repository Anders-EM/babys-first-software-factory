import { useCallback, useEffect, useState } from "react";
import { socket } from "../lib/socket";

export type Message = {
  id: number;
  author: string;
  body: string;
  created_at: string;
};

export type ConnectionStatus = "connecting" | "connected" | "disconnected";

export type SendResult = { ok: true } | { ok: false; error: string };

// A greeting for this user only; shown after the last message that existed when they joined.
export type Notice = { text: string; url: string; afterId: number | null };

type Welcome = { name: string; history: Message[]; notice?: { text: string; url: string } };
type SendAck = { ok: true; message: Message } | { ok: false; error: string };

const MAX_MESSAGES = 500;
const SEND_TIMEOUT_MS = 5000;

// Merge by id so a message that arrives both live and in history appears once.
function mergeMessages(current: Message[], incoming: Message[]): Message[] {
  const byId = new Map(current.map((message) => [message.id, message]));
  for (const message of incoming) {
    byId.set(message.id, message);
  }
  return [...byId.values()].sort((a, b) => a.id - b.id).slice(-MAX_MESSAGES);
}

export function useLobby() {
  const [status, setStatus] = useState<ConnectionStatus>(
    socket.connected ? "connected" : "connecting",
  );
  const [name, setName] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [notice, setNotice] = useState<Notice | null>(null);

  useEffect(() => {
    function onWelcome(welcome: Welcome) {
      setName(welcome.name);
      setStatus("connected");
      setMessages((current) => mergeMessages(current, welcome.history));
      const lastId = welcome.history.at(-1)?.id ?? null;
      setNotice(welcome.notice ? { ...welcome.notice, afterId: lastId } : null);
    }
    function onMessage(message: Message) {
      setMessages((current) => mergeMessages(current, [message]));
    }
    function onDisconnect() {
      setStatus("disconnected");
      setName(null);
    }
    function onConnectError() {
      setStatus("disconnected");
    }

    socket.on("lobby:welcome", onWelcome);
    socket.on("chat:message", onMessage);
    socket.on("disconnect", onDisconnect);
    socket.on("connect_error", onConnectError);
    socket.connect();

    return () => {
      socket.off("lobby:welcome", onWelcome);
      socket.off("chat:message", onMessage);
      socket.off("disconnect", onDisconnect);
      socket.off("connect_error", onConnectError);
    };
  }, []);

  const send = useCallback(async (body: string): Promise<SendResult> => {
    // A disconnected socket buffers emits and sends them after reconnecting; don't let that happen.
    if (!socket.connected) {
      return { ok: false, error: "Not connected. Wait for the lobby to reconnect." };
    }
    try {
      const ack: SendAck = await socket.timeout(SEND_TIMEOUT_MS).emitWithAck("chat:send", { body });
      if (!ack.ok) {
        return ack;
      }
      setMessages((current) => mergeMessages(current, [ack.message]));
      return { ok: true };
    } catch {
      return {
        ok: false,
        error: "No reply from the server. Your message may not have been delivered.",
      };
    }
  }, []);

  return { status, name, messages, notice, send };
}
