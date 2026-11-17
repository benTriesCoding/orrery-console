// Entry point: Vite loads this file from index.html and React draws <App /> into <div id="root">.
import "antd/dist/reset.css"; // Ant Design's base styles (consistent margins and fonts)
import "./theme/overrides.css"; // a few contrast fixes Ant Design has no token for (D-182)
import "./i18n"; // sets up translations before anything renders

import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { createQueryClient } from "./api/queryClient";
import { App } from "./App";

const container = document.getElementById("root");
if (!container) {
  throw new Error("index.html is missing <div id='root'>");
}

const queryClient = createQueryClient();

createRoot(container).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
