// Thin fetch wrapper. Cookies carry the session; the custom header is the CSRF
// guard the backend checks on every state-changing request.

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

type Opts = { method?: string; body?: unknown; form?: FormData; signal?: AbortSignal; raw?: boolean };

async function request<T>(path: string, opts: Opts = {}): Promise<T> {
  const headers: Record<string, string> = { "X-Requested-With": "venator" };
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, { method: opts.method || (body ? "POST" : "GET"), headers, body, credentials: "same-origin", signal: opts.signal });
  if (res.status === 401 && !path.startsWith("/api/auth/")) {
    const here = location.pathname + location.search;
    if (location.pathname.startsWith("/app")) location.assign(`/login?next=${encodeURIComponent(here)}`);
    throw new ApiError(401, "Please sign in");
  }
  if (!res.ok) {
    let msg = res.statusText || "Request failed";
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* not json */
    }
    throw new ApiError(res.status, msg);
  }
  if (opts.raw) return res as unknown as T;
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export const api = {
  get: <T = any>(p: string, signal?: AbortSignal) => request<T>(p, { signal }),
  post: <T = any>(p: string, body?: unknown) => request<T>(p, { method: "POST", body: body ?? {} }),
  put: <T = any>(p: string, body?: unknown) => request<T>(p, { method: "PUT", body: body ?? {} }),
  patch: <T = any>(p: string, body?: unknown) => request<T>(p, { method: "PATCH", body: body ?? {} }),
  del: <T = any>(p: string) => request<T>(p, { method: "DELETE" }),
  upload: <T = any>(p: string, form: FormData) => request<T>(p, { method: "POST", form }),
  blob: async (p: string, body?: unknown) => {
    const res = await request<Response>(p, body === undefined ? { raw: true } : { method: "POST", body, raw: true });
    return res.blob();
  },
};

export function qs(params: Record<string, unknown>): string {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "" || v === false) continue;
    s.set(k, String(v));
  }
  const str = s.toString();
  return str ? `?${str}` : "";
}

/** Notification / backend links are app-relative ("/tracker?job=1"); map them into the SPA. */
export function appLink(link?: string | null): string {
  if (!link) return "/app";
  if (link.startsWith("http")) return link;
  if (link.startsWith("/app")) return link;
  return "/app" + (link.startsWith("/") ? link : "/" + link);
}
