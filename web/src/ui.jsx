import { useLang } from "./i18n";
import { fmt } from "./lib";

export function Section({ title, action, children }) {
  return (
    <section className="grid gap-3 min-w-0">
      {(title || action) && (
        <div className="flex items-center justify-between gap-3">
          {title && <h2 className="text-lg font-bold">{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function Panel({ children, className = "" }) {
  return <div className={`bg-panel border border-line rounded-lg p-4 min-w-0 ${className}`}>{children}</div>;
}

export function Field({ label, children, hint }) {
  return (
    <label className="grid gap-1 text-sm min-w-0">
      <span className="text-muted">{label}</span>
      {children}
      {hint && <span className="text-xs text-muted">{hint}</span>}
    </label>
  );
}

export function Button({ kind = "plain", className = "", ...props }) {
  const styles = {
    main: "bg-brand text-on-brand font-semibold",
    plain: "border border-line text-ink",
    danger: "border border-stop text-stop",
  };
  return <button type="button" className={`rounded-lg px-3 py-2 text-sm disabled:opacity-50 ${styles[kind]} ${className}`} {...props} />;
}

export function Money({ pt, className = "" }) {
  const { t } = useLang();
  return (
    <span className={`whitespace-nowrap ${className}`}>
      <bdi dir="ltr">{fmt(pt)}</bdi> <span className="opacity-70">{t("egp")}</span>
    </span>
  );
}

export function Message({ text, tone = "muted" }) {
  if (!text) return null;
  const tones = { muted: "text-muted", stop: "text-stop", brand: "text-brand" };
  return <p className={`text-sm ${tones[tone]}`}>{text}</p>;
}

export function Loading({ state }) {
  const { t } = useLang();
  if (state.error && !state.data) return <Message text={t(state.error === "signed-out" ? "signedOut" : "failed")} tone="stop" />;
  return <Message text={t("loading")} />;
}

export function useErrorText() {
  const { t } = useLang();
  return (error) => (error.message === "failed" ? t("failed") : t("checkInput"));
}
