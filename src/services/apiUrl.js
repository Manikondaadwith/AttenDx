export const usesVercelGateway = import.meta.env?.VITE_ATTENDX_VERCEL_GATEWAY === "1";

export function resolveApiUrl(
  path,
  base = import.meta.env?.VITE_API_URL || ""
) {
  if (!path.startsWith("/api/")) {
    throw new Error("Invalid AttenDx API path");
  }
  const origin = base.trim().replace(/\/+$/, "");
  if (origin && !/^https?:\/\/[^/]+$/.test(origin)) {
    throw new Error("VITE_API_URL must be a backend origin, without /api");
  }
  return `${origin}${path}`;
}
