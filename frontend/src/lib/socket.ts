import { io } from "socket.io-client";

// No URL: connect to the page's own origin (Vite proxies /socket.io in development).
// useLobby connects after its listeners are registered, so the welcome event isn't missed.
export const socket = io({ autoConnect: false });
