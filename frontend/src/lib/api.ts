/** A typed fetch wrapper - not a heavier HTTP library, since all we need
 * is: send cookies, parse FastAPI's {"detail": ...} error shape into a
 * plain message, and retry once through /auth/refresh on a 401. Every
 * business-data type/call (Dashboard, Runs, ...) gets added here in Phase 6
 * when those pages are built - this phase only needs the auth surface.
 */
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

// Calling /auth/refresh again after IT 401s would loop forever; login/
// register failing with 401 just means wrong credentials, not an expired
// session, so neither should trigger a refresh attempt either.
const NO_REFRESH_PATHS = new Set(["/auth/refresh", "/auth/login", "/auth/register"]);

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

let unauthenticatedHandler: (() => void) | null = null;

/** Registered once by AuthContext, so the API client (plain functions, not
 * a hook) can tell React auth state "the session is dead" without either
 * layer needing to know about the other's internals. */
export function setUnauthenticatedHandler(handler: () => void) {
  unauthenticatedHandler = handler;
}

async function tryRefresh(): Promise<boolean> {
  try {
    const response = await fetch(`${API_BASE_URL}/auth/refresh`, {
      method: "POST",
      credentials: "include",
    });
    return response.ok;
  } catch {
    return false;
  }
}

async function request<T>(path: string, options: RequestInit = {}, isRetry = false): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      credentials: "include",
      headers: { "Content-Type": "application/json", ...options.headers },
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.");
  }

  if (response.status === 401 && !isRetry && !NO_REFRESH_PATHS.has(path)) {
    const refreshed = await tryRefresh();
    if (refreshed) {
      return request<T>(path, options, true);
    }
    unauthenticatedHandler?.();
    throw new ApiError(401, "Your session has expired. Please log in again.");
  }

  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body?.detail;
    const message = typeof detail === "string" ? detail : "Something went wrong. Please try again.";
    throw new ApiError(response.status, message);
  }
  return body as T;
}

// --- Auth types + calls (mirrors backend/app/api/auth.py) ------------------

export interface UserOut {
  id: number;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
}

export interface BusinessMembership {
  business_id: number;
  business_name: string;
  role: "owner" | "analyst" | "viewer";
}

export interface MeResponse {
  user: UserOut;
  businesses: BusinessMembership[];
}

export interface RegisterPayload {
  email: string;
  password: string;
  full_name: string;
  business_name: string;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export const authApi = {
  register: (payload: RegisterPayload) =>
    request<UserOut>("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload: LoginPayload) =>
    request<UserOut>("/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  logout: () => request<{ detail: string }>("/auth/logout", { method: "POST" }),
  me: () => request<MeResponse>("/auth/me", { method: "GET" }),
};
