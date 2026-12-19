let onSignedOut = () => {};
export const setSignedOutHandler = (handler) => {
  onSignedOut = handler;
};

export function csrfToken() {
  return document.cookie.split("; ").find((c) => c.startsWith("vpscp_csrf="))?.split("=")[1] ?? "";
}

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function send(url, { method = "GET", body } = {}) {
  const binary = body instanceof Blob;
  return fetch(url, {
    method,
    credentials: "same-origin",
    headers: {
      ...(method !== "GET" && { "X-CSRF-Token": csrfToken() }),
      ...(body !== undefined && { "Content-Type": binary ? "application/octet-stream" : "application/json" }),
    },
    body: body === undefined || binary ? body : JSON.stringify(body),
  });
}

let pendingRefresh = null;

async function doRefresh() {
  // Another tab may have rotated while we waited for the lock; replaying would end the session.
  if ((await send("/api/auth/me")).ok) return true;
  return (await send("/api/auth/refresh", { method: "POST" })).ok;
}

export function refreshSession() {
  pendingRefresh ??= (
    navigator.locks ? navigator.locks.request("vpscp-refresh", doRefresh) : doRefresh()
  ).finally(() => {
    pendingRefresh = null;
  });
  return pendingRefresh;
}

async function request(url, options = {}) {
  let response = await send(url, options);
  const isCredentialCall = url === "/api/auth/login" || url === "/api/auth/refresh";
  if (response.status === 401 && !isCredentialCall) {
    if (await refreshSession()) response = await send(url, options);
    if (response.status === 401) onSignedOut();
  }
  const type = response.headers.get("Content-Type") ?? "";
  const isFile = response.ok && response.headers.has("Content-Disposition");
  const payload = !isFile && type.includes("application/json") ? await response.json() : await response.blob();
  if (!response.ok) {
    const failure = new ApiError(response.status, payload?.error?.code, payload?.error?.message ?? `Request failed (${response.status}).`);
    failure.detail = payload?.error?.detail; // tool output, such as nginx -t
    throw failure;
  }
  return payload;
}

export const api = {
  get: (url) => request(url),
  post: (url, body) => request(url, { method: "POST", body }),
  patch: (url, body) => request(url, { method: "PATCH", body }),
  put: (url, body) => request(url, { method: "PUT", body }),
  delete: (url) => request(url, { method: "DELETE" }),
};
