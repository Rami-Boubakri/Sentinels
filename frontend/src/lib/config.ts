export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
export const API_BASE = `${API_URL}/api/v1`;
/** Idle timeout after which the console signs the user out (ms). */
export const IDLE_TIMEOUT_MS = 15 * 60 * 1000;
