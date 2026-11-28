import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { readFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";

// In local development this can keep existing login and in-memory chat sessions on
// their current service while the rest of the workspace moves to an updated backend.
const sessionProxy = process.env.ATTENDX_SESSION_PROXY;

function localMRIPreview() {
  return {
    name: "attendx-local-mri-preview",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use("/__attendx/mri-preview", async (request, response) => {
        const local = ["127.0.0.1", "::1", "::ffff:127.0.0.1"].includes(request.socket.remoteAddress);
        if (!local || request.method !== "GET" || request.headers["sec-fetch-site"] === "cross-site") {
          response.statusCode = 404;
          response.end();
          return;
        }
        try {
          const path = join(process.env.XDG_STATE_HOME || join(homedir(), ".local", "state"), "attendx", "mri-development-preview.json");
          const fixture = await readFile(path);
          response.setHeader("Content-Type", "application/json");
          response.setHeader("Cache-Control", "no-store");
          response.end(fixture);
        } catch {
          response.statusCode = 404;
          response.end();
        }
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), localMRIPreview()],
  server: {
    port: 5173,
    fs: { deny: [".env", ".env.*", "*.{crt,pem}", "**/.git/**", "**/AttenDx_Model3_*/**", "**/AttenDx_Model3_*.zip", "**/AttenDx_Codex_Final_Handoff.md", "**/backend/**", "**/*.joblib"] },
    proxy: {
      ...(sessionProxy && { "^/api/(auth|account|amoeba)([/?]|$)": sessionProxy }),
      "/api": process.env.ATTENDX_API_PROXY || "http://127.0.0.1:8002",
    }
  }
});
