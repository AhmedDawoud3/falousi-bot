import { clearApiCache } from "./cache";

export type DataMode = "demo" | "worst" | "empty";

export function getDataMode(): DataMode | null {
  if (typeof window === "undefined") return null;
  const param = new URLSearchParams(window.location.search).get("data");
  if (param === "live") return null;
  if (param === "demo" || param === "worst" || param === "empty") return param;
  const saved = sessionStorage.getItem("falousi.dataMode");
  if (saved === "demo" || saved === "worst" || saved === "empty") return saved;
  return null;
}

export function setDataMode(mode?: DataMode | "live" | null): void {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (!mode || mode === "live") {
    url.searchParams.delete("data");
    sessionStorage.removeItem("falousi.dataMode");
  } else {
    url.searchParams.set("data", mode);
    sessionStorage.setItem("falousi.dataMode", mode);
  }
  window.history.replaceState({}, "", url.toString());
  clearApiCache();
  window.dispatchEvent(new CustomEvent("falousi:data-changed"));
}
