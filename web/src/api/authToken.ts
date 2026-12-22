type TokenGetter = () => Promise<string | null | undefined>;

let tokenGetter: TokenGetter | null = null;

export function setAuthTokenGetter(fn: TokenGetter | null): void {
  tokenGetter = typeof fn === "function" ? fn : null;
}

export async function getAuthHeaders(): Promise<Record<string, string>> {
  if (!tokenGetter) return {};
  try {
    const token = await tokenGetter();
    return token ? { Authorization: `Bearer ${token}` } : {};
  } catch {
    return {};
  }
}

export function notifyUnauthorized(status: number): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("falousi:unauthorized", { detail: { status } }));
  }
}
