import { API_URL } from "./config.js";

const TIMEOUT_MS = 30_000;

// Pass a signal to cancel a request whose answer is no longer needed
export const getJson = async (path, signal) => {
    const timeout = AbortSignal.timeout(TIMEOUT_MS);
    const response = await fetch(`${API_URL}${path}`, { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
    if (!response.ok) {
        throw new Error(`${path} responded with ${response.status}`);
    }
    return response.json();
};
