import type { InputHTMLAttributes, KeyboardEvent, MouseEvent } from "react";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useLanguage } from "@/i18n/index.jsx";
import { cn } from "@/lib/utils";
import type { SelectOption } from "@/types/domain";
import { IconCheck, IconChevron, IconClose, IconPlus } from "./Icons";

const BASE_INPUT =
  "block w-full shrink-0 rounded-control border border-control bg-surface text-ink text-start placeholder:text-faint transition-colors focus:outline-none focus:border-brand focus-visible:ring-2 focus-visible:ring-brand/25 disabled:opacity-50 disabled:cursor-not-allowed";
const ROW = "flex w-full shrink-0 cursor-pointer items-center gap-2 text-start transition-colors";
const LIST =
  "absolute z-40 start-0 end-0 mt-1 max-h-60 overflow-y-auto scroll-contain rounded-control border border-border bg-elevated py-1 shadow-float";
const prevent = (e: MouseEvent) => e.preventDefault();

interface NormalizedOpt {
  value: string;
  label: string;
  secondary: string;
  keywords: string[];
  badge: string;
  raw: SelectOption;
}

function normalize(opt: string | SelectOption): NormalizedOpt {
  const item =
    typeof opt === "string" ? { value: opt, label: opt } : opt || { value: "", label: "" };
  const value = String(item.value ?? "");
  const label = String(item.label ?? value);
  return {
    value,
    label,
    secondary: item.secondary ? String(item.secondary) : "",
    keywords: Array.isArray(item.keywords) ? item.keywords.map(String) : [],
    badge: item.badge ? String(item.badge) : "",
    raw: { ...item, value, label },
  };
}

function filterState(options: Array<string | SelectOption>, text: string, dirty: boolean) {
  const trimmed = text.trim();
  const q0 = trimmed.toLowerCase();
  const all = options.map(normalize);
  const exact =
    Boolean(q0) && all.some((o) => o.value.toLowerCase() === q0 || o.label.toLowerCase() === q0);
  const q = dirty || !exact ? q0 : "";
  const match = (o: NormalizedOpt) =>
    [o.value, o.label, o.secondary, ...o.keywords].some((s) => s.toLowerCase().includes(q));
  return { trimmed, exact, filtered: q ? all.filter(match) : all };
}

const step = (prev: number, d: number, n: number) =>
  n <= 0 ? -1 : prev < 0 ? (d > 0 ? 0 : n - 1) : (prev + d + n) % n;

export interface ComboboxProps {
  value?: string | null;
  onChange?: (val: string, opt: SelectOption | null) => void;
  options?: Array<string | SelectOption>;
  placeholder?: string;
  compact?: boolean;
  allowCreate?: boolean;
  createLabel?: (val: string) => string;
  disabled?: boolean;
  className?: string;
  inputProps?: InputHTMLAttributes<HTMLInputElement>;
  emptyText?: string;
  clearable?: boolean;
}

export function Combobox(props: ComboboxProps) {
  const { value = "", onChange, options = [], placeholder = "", compact = false } = props;
  const {
    allowCreate = true,
    createLabel = (v: string) => v,
    disabled = false,
    className = "",
  } = props;
  const { inputProps = {}, emptyText = "", clearable = false } = props;
  const { t } = useLanguage();
  const listId = useId();
  const boxRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [active, setActive] = useState(-1);

  const text = value == null ? "" : String(value);
  const { trimmed, exact, filtered } = useMemo(
    () => filterState(options, text, dirty),
    [options, text, dirty],
  );
  const showCreate = allowCreate && trimmed.length > 0 && !exact;
  const total = filtered.length + (showCreate ? 1 : 0);
  const isOpen = open && !disabled && (total > 0 || Boolean(emptyText));
  const activeId = isOpen && active >= 0 && active < total ? `${listId}-${active}` : "";
  const close = useCallback(() => {
    setOpen(false);
    setDirty(false);
    setActive(-1);
  }, []);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: globalThis.MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) close();
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open, close]);
  useEffect(() => {
    if (activeId) document.getElementById(activeId)?.scrollIntoView?.({ block: "nearest" });
  }, [activeId]);

  const pick = (v: string, opt: SelectOption | null) => {
    onChange?.(v, opt);
    close();
  };
  const update = (v: string) => {
    onChange?.(v, null);
    setDirty(true);
    setActive(-1);
    if (!disabled) setOpen(true);
  };
  const { className: inputCls, onFocus, onKeyDown, autoComplete = "off", ...rest } = inputProps;
  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    onKeyDown?.(e);
    if (e.defaultPrevented || disabled) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) setOpen(true);
      setActive((p) => step(open ? p : -1, e.key === "ArrowDown" ? 1 : -1, total));
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      e.stopPropagation();
      close();
    } else if (e.key === "Tab" && open) {
      close();
    } else if (e.key === "Enter" && isOpen) {
      const opt = active >= 0 ? filtered[active] : null;
      if (opt) pick(opt.value, opt.raw);
      else if (showCreate && active === filtered.length) pick(trimmed, null);
      else if (allowCreate) close();
      else return;
      e.preventDefault();
    }
  };
  const rowSz = compact ? "min-h-8 px-2.5 py-1.5 text-[13px]" : "min-h-10 px-3 py-1.5 text-sm";
  const inSz = compact
    ? "min-h-8 py-1.5 ps-2.5 pe-7 text-[13px] leading-tight"
    : "min-h-10 py-1.5 ps-3 pe-8 text-sm leading-normal";
  const createOn = active === filtered.length;
  const pickTone = (on: boolean, sel: boolean) => {
    const tCls = on ? "bg-active text-ink" : sel ? "bg-raised text-ink" : "hover:bg-raised";
    return cn(ROW, "justify-between text-ink rounded-[6px]", rowSz, tCls);
  };
  const cTone = createOn ? "bg-active text-ink" : "text-muted hover:bg-raised hover:text-ink";
  const createCls = cn(ROW, filtered.length > 0 && "mt-1 border-t border-border", rowSz, cTone);
  const chevCls = cn("w-3.5 h-3.5 transition-transform", isOpen ? "rotate-90" : "-rotate-90");
  const clearBtnCls =
    "absolute inset-y-0 end-1 my-auto flex h-7 w-7 items-center justify-center rounded-control text-faint hover:bg-raised hover:text-ink transition-colors";
  const badgeCls =
    "inline-flex items-center rounded-full border border-border bg-raised px-1.5 py-0.5 text-xs leading-tight text-muted";

  return (
    <div ref={boxRef} className={cn("relative w-full min-w-0", className)}>
      <input
        {...rest}
        type="text"
        role="combobox"
        aria-expanded={isOpen}
        aria-autocomplete="list"
        aria-controls={listId}
        aria-activedescendant={activeId || undefined}
        autoComplete={autoComplete}
        value={text}
        disabled={disabled}
        placeholder={placeholder}
        onFocus={(e) => {
          onFocus?.(e);
          if (!disabled) setOpen(true);
        }}
        onChange={(e) => update(e.target.value)}
        onKeyDown={handleKeyDown}
        className={cn(BASE_INPUT, inSz, inputCls)}
      />
      {clearable && !disabled && text.length > 0 ? (
        <button
          type="button"
          aria-label={t.merchants?.clearSelection || t.close}
          onMouseDown={prevent}
          onClick={() => update("")}
          className={clearBtnCls}
        >
          <IconClose className="w-3.5 h-3.5" />
        </button>
      ) : (
        <span className="pointer-events-none absolute inset-y-0 end-2 flex items-center text-faint">
          <IconChevron className={chevCls} />
        </span>
      )}
      {isOpen && (
        <div id={listId} role="listbox" className={cn(LIST, "px-1")}>
          {filtered.map((opt, idx) => {
            const sel = text === opt.value;
            return (
              <div
                key={`${opt.value}-${idx}`}
                id={`${listId}-${idx}`}
                role="option"
                tabIndex={-1}
                aria-selected={idx === active || sel}
                onMouseDown={prevent}
                onMouseEnter={() => setActive(idx)}
                onClick={() => pick(opt.value, opt.raw)}
                className={pickTone(idx === active, sel)}
              >
                <span className="flex min-w-0 flex-1 items-baseline gap-2">
                  <bdi className="truncate font-medium">{opt.label}</bdi>
                  {opt.secondary && opt.secondary !== opt.label && (
                    <bdi className="truncate text-xs text-muted">{opt.secondary}</bdi>
                  )}
                </span>
                <span className="flex shrink-0 items-center gap-1.5">
                  {opt.badge && <bdi className={badgeCls}>{opt.badge}</bdi>}
                  {sel && <IconCheck className="w-3.5 h-3.5 text-brand" />}
                </span>
              </div>
            );
          })}
          {total === 0 && emptyText && (
            <div className={cn("text-start text-xs text-faint", rowSz)}>
              <bdi>{emptyText}</bdi>
            </div>
          )}
          {showCreate && (
            <div
              id={`${listId}-${filtered.length}`}
              role="option"
              tabIndex={-1}
              aria-selected={createOn}
              onMouseDown={prevent}
              onMouseEnter={() => setActive(filtered.length)}
              onClick={() => pick(trimmed, null)}
              className={createCls}
            >
              <IconPlus className="w-3.5 h-3.5 shrink-0 text-brand" />
              <bdi className="truncate">{createLabel(trimmed)}</bdi>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
