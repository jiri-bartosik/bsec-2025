// In production FastAPI serves the built app, so the API has the same origin
const DEFAULT_API_URL = import.meta.env.DEV ? "http://localhost:8000" : "";

export const API_URL = (import.meta.env.VITE_API_URL || DEFAULT_API_URL).replace(/\/$/, "");
export const MAPY_API_KEY = import.meta.env.VITE_MAPY_API_KEY || "";
