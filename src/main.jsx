import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./index.css";
import "./compact-layout.css";
import "./pages/evidence.css";

const root = createRoot(document.getElementById("root"));
if (import.meta.env.DEV && new URLSearchParams(location.search).get("report-preview") === "model3") {
  import("./pages/Model3Preview.jsx").then(({default:Preview})=>root.render(<Preview/>));
} else {
  root.render(<React.StrictMode><App /></React.StrictMode>);
}
