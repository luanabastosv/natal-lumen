import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App.jsx";

// Ambiente local: `?cesta100` simula a cesta 100% apadrinhada no painel
// (ver Painel.jsx). Lido aqui, na carga, porque a rota "/" redireciona para
// "/painel" e o login tambem, e os dois perdem a URL. `?cesta100=0` desliga.
if (import.meta.env.DEV) {
  try {
    const param = new URLSearchParams(window.location.search).get("cesta100");
    if (param !== null) sessionStorage.setItem("nl_cesta100", param === "0" ? "" : "1");
  } catch {
    // sem sessionStorage, sem simulacao
  }
}


createRoot(document.getElementById("root")).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
