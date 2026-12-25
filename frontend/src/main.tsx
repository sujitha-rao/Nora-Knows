/** Puts the app on the page. */

import "@fontsource-variable/bricolage-grotesque";
import "@fontsource-variable/figtree";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Gate } from "./components/Gate";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Gate />
  </StrictMode>,
);
