let tokenGetter = null;

export function setAuthTokenGetter(fn) {
  tokenGetter = typeof fn === "function" ? fn : null;
}

export async function getAuthHeaders() {
  if (!tokenGetter) return {};
  try {
    const token = await tokenGetter();
    return token ? { Authorization: `Bearer ${token}` } : {};
  } catch {
    return {};
  }
}

export function notifyUnauthorized(status) {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("falousi:unauthorized", { detail: { status } }));
  }
}
