import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { LobbyPage } from "./pages/LobbyPage";
import "./styles/lobby.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <LobbyPage />
  </StrictMode>,
);
