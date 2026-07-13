/** A typed fetch wrapper - not a heavier HTTP library, since all we need
 * is: send cookies, parse FastAPI's {"detail": ...} error shape into a
 * plain message, and retry once through /auth/refresh on a 401.
 */
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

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

export interface ChangePasswordPayload {
  current_password: string;
  new_password: string;
}

export interface SessionOut {
  id: number;
  created_at: string;
  expires_at: string;
  is_current: boolean;
}

export const authApi = {
  register: (payload: RegisterPayload) =>
    request<UserOut>("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload: LoginPayload) =>
    request<UserOut>("/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  logout: () => request<{ detail: string }>("/auth/logout", { method: "POST" }),
  me: () => request<MeResponse>("/auth/me", { method: "GET" }),
  changePassword: (payload: ChangePasswordPayload) =>
    request<{ detail: string }>("/auth/change-password", { method: "POST", body: JSON.stringify(payload) }),
  listSessions: () => request<SessionOut[]>("/auth/sessions", { method: "GET" }),
  revokeSession: (id: number) => request<{ detail: string }>(`/auth/sessions/${id}`, { method: "DELETE" }),
};

// --- Business-data types + calls (mirrors backend/app/api/schemas.py) ------

export interface RiskLevelCount {
  level: string;
  count: number;
}

export interface CityRevenue {
  city: string;
  revenue: number;
}

export interface ScoreCount {
  score: number;
  count: number;
}

export interface DashboardOut {
  run_id: number;
  analysis_date: string;
  total_customers: number;
  risk_counts: Record<string, number>;
  revenue_at_risk: number;
  risk_distribution: RiskLevelCount[];
  revenue_by_city: CityRevenue[];
  score_histogram: ScoreCount[];
}

export interface RunOut {
  run_id: number;
  run_at: string;
  analysis_date: string;
  status: string;
  low: number;
  medium: number;
  high: number;
  revenue_at_risk: number;
}

export interface ScoreRowOut {
  customer_id: number;
  name: string;
  city: string;
  plan: string;
  risk_score: number;
  risk_level: string;
  recency_days: number | null;
  frequency_90d: number;
  total_spend: number;
  spend_trend: number;
  frequency_trend: number;
  refund_rate: number;
  suggested_action: string;
}

export interface PaginatedScoresOut {
  total: number;
  limit: number;
  offset: number;
  items: ScoreRowOut[];
}

export interface TransactionOut {
  order_date: string;
  amount: number | null;
  category: string;
  status: string;
  is_revenue: boolean;
}

export interface ScoreHistoryEntryOut {
  run_at: string;
  analysis_date: string;
  risk_score: number;
  risk_level: string;
}

export interface CustomerDetailOut {
  customer_id: number;
  name: string;
  city: string;
  plan: string;
  signup_date: string;
  tenure_days: number;
  risk_score: number | null;
  risk_level: string | null;
  suggested_action: string | null;
  why: string[];
  transactions: TransactionOut[];
  score_history: ScoreHistoryEntryOut[];
}

export interface RunScoresParams {
  riskLevel?: string;
  city?: string;
  search?: string;
  limit?: number;
  offset?: number;
}

export const businessApi = {
  getDashboard: () => request<DashboardOut>("/api/dashboard/latest"),
  listRuns: () => request<RunOut[]>("/api/runs"),
  createRun: (analysisDate?: string) =>
    request<RunOut>("/api/runs", {
      method: "POST",
      body: JSON.stringify({ analysis_date: analysisDate ?? null }),
    }),
  getRunScores: (runId: number, params: RunScoresParams = {}) => {
    const query = new URLSearchParams();
    if (params.riskLevel) query.set("risk_level", params.riskLevel);
    if (params.city) query.set("city", params.city);
    if (params.search) query.set("search", params.search);
    query.set("limit", String(params.limit ?? 20));
    query.set("offset", String(params.offset ?? 0));
    return request<PaginatedScoresOut>(`/api/runs/${runId}/scores?${query.toString()}`);
  },
  getCustomer: (customerId: number) => request<CustomerDetailOut>(`/api/customers/${customerId}`),
  getHistory: () => request<RunOut[]>("/api/history"),
  /** Not JSON - triggers a browser download instead of returning parsed
   * data, so this bypasses `request()` entirely rather than forcing a Blob
   * through a JSON-shaped code path. */
  downloadReport: async (): Promise<Blob> => {
    const response = await fetch(`${API_BASE_URL}/api/report/latest.xlsx`, { credentials: "include" });
    if (!response.ok) {
      throw new ApiError(response.status, "Couldn't download the report. Please try again.");
    }
    return response.blob();
  },
};

// --- Upload types + calls (mirrors backend/app/api/uploads.py) ------------

export type FileKind = "customers" | "transactions";

export interface MappingFieldGuess {
  source_column: string | null;
  confidence: "high" | "medium" | "low" | null;
}

export interface UploadOut {
  upload_id: number;
  file_kind: FileKind;
  headers: string[];
  sample_rows: Record<string, unknown>[];
  header_row_index: number;
  guessed_mapping: Record<string, MappingFieldGuess>;
  applied_saved_template: boolean;
}

export interface MappingFieldResult {
  status: "ok" | "warning" | "error";
  message: string;
}

export interface ConfirmMappingOut {
  upload_id: number;
  is_valid: boolean;
  results: Record<string, MappingFieldResult>;
}

export interface IngestResultOut {
  customers_in: number;
  customers_out: number;
  transactions_in: number;
  transactions_out: number;
  duplicate_transaction_rows: number;
  duplicate_customer_ids: number;
  orphan_transactions: number;
  missing_amount: number;
  negative_completed_amount: number;
  cleaning_log: string[];
  mapping_warnings: string[];
}

export const uploadsApi = {
  /** Not JSON in - bypasses request() in the opposite direction from
   * downloadReport: sends FormData, and must NOT set Content-Type (the
   * browser sets the multipart boundary itself, which request()'s
   * hardcoded "application/json" header would clobber). */
  createUpload: async (file: File, fileKind: FileKind): Promise<UploadOut> => {
    const form = new FormData();
    form.append("file", file);
    form.append("file_kind", fileKind);
    const response = await fetch(`${API_BASE_URL}/api/uploads`, {
      method: "POST",
      credentials: "include",
      body: form,
    });
    const body = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = body?.detail;
      const message = typeof detail === "string" ? detail : "Couldn't upload that file. Please try again.";
      throw new ApiError(response.status, message);
    }
    return body as UploadOut;
  },
  confirmMapping: (uploadId: number, mapping: Record<string, string | null>) =>
    request<ConfirmMappingOut>(`/api/uploads/${uploadId}/mapping`, {
      method: "POST",
      body: JSON.stringify({ mapping }),
    }),
  ingest: (uploadId: number) => request<IngestResultOut>(`/api/uploads/${uploadId}/ingest`, { method: "POST" }),
};

// --- Team types + calls (mirrors backend/app/api/team.py) ------------------

export type TeamRole = "owner" | "analyst" | "viewer";

export interface TeamMemberOut {
  business_user_id: number;
  email: string;
  full_name: string;
  role: TeamRole;
}

export interface InviteMemberPayload {
  email: string;
  full_name: string;
  role: TeamRole;
}

export interface InviteMemberOut {
  business_user_id: number;
  email: string;
  temporary_password: string | null;
}

export interface AuditLogEntryOut {
  id: number;
  action: string;
  detail: string;
  user_email: string | null;
  created_at: string;
}

export const teamApi = {
  listMembers: () => request<TeamMemberOut[]>("/api/team/members"),
  invite: (payload: InviteMemberPayload) =>
    request<InviteMemberOut>("/api/team/invite", { method: "POST", body: JSON.stringify(payload) }),
  changeRole: (businessUserId: number, role: TeamRole) =>
    request<TeamMemberOut>(`/api/team/members/${businessUserId}`, {
      method: "PATCH",
      body: JSON.stringify({ role }),
    }),
  removeMember: (businessUserId: number) =>
    request<{ detail: string }>(`/api/team/members/${businessUserId}`, { method: "DELETE" }),
  getAuditLog: () => request<AuditLogEntryOut[]>("/api/team/audit-log"),
};
