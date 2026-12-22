import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { api, notifyDataChanged, uploadImport } from "@/api/api";
import { useLanguage } from "@/i18n";
import { egp, randomHex12 } from "@/ui/money";
import {
  Badge,
  Button,
  EmptyState,
  Field,
  PageHeader,
  Panel,
  PanelHeader,
  Select,
  Textarea,
  UnderlineTabs,
} from "@/ui/ui";

const BATCH_SIZE = 100;
const MAPPING_FIELDS = ["date", "amount", "debit", "credit", "note", "account", "type"] as const;
type MappingFieldKey = (typeof MAPPING_FIELDS)[number];

interface ImportMapping {
  date?: number | null;
  amount?: number | null;
  debit?: number | null;
  credit?: number | null;
  note?: number | null;
  account?: number | null;
  type?: number | null;
  date_order?: string;
}

interface ImportRow {
  note?: string;
  kind: string;
  duplicate?: boolean;
  date?: string;
  category?: string;
  amount_pt: number;
  [key: string]: unknown;
}

interface SkippedRow {
  line: number;
  reason: string;
}

interface FileImportResponse {
  columns?: string[];
  guessed?: boolean;
  mapping?: ImportMapping | null;
  rows?: ImportRow[];
  skipped?: SkippedRow[];
}

interface SmsImportResponse {
  rows?: ImportRow[];
  skipped?: SkippedRow[];
  repeats?: number;
  cut?: number;
  unread?: number;
  total?: number;
  next?: number;
}

interface SmsMeta {
  repeats: number;
  cut: number;
  unread: number;
  total: number;
}

interface ImportHistoryItem {
  id: string;
  source: string;
  created_utc?: string;
  live: number;
  count: number;
}

export function ImportScreen() {
  const { t, tr } = useLanguage();
  const ui = t.importUi;
  const [tab, setTab] = useState<"file" | "sms">("file");
  const [history, setHistory] = useState<ImportHistoryItem[]>([]);
  const [busy, setBusy] = useState(false);

  // File import state
  const [file, setFile] = useState<File | null>(null);
  const [fileRes, setFileRes] = useState<FileImportResponse | null>(null);
  const [mapping, setMapping] = useState<ImportMapping | null>(null);

  // SMS import state
  const [smsText, setSmsText] = useState("");
  const [smsProgress, setSmsProgress] = useState<{ done: number; total: number } | null>(null);
  const [smsRes, setSmsRes] = useState<SmsMeta | null>(null);

  // Shared preview selection + save state
  const [rows, setRows] = useState<ImportRow[]>([]);
  const [checkedMap, setCheckedMap] = useState<Record<number, boolean>>({});
  const [skipped, setSkipped] = useState<SkippedRow[]>([]);
  const [importSource, setImportSource] = useState<"file" | "sms">("file");
  const [activeImportId, setActiveImportId] = useState("");
  const [saveError, setSaveError] = useState("");

  const loadHistory = useCallback(async () => {
    try {
      const res = await api<{ imports?: ImportHistoryItem[] }>("imports");
      setHistory(res?.imports || []);
    } catch {
      // ignore in fixture/offline
    }
  }, []);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  function initPreview(
    result: { rows?: ImportRow[]; skipped?: SkippedRow[] } | null | undefined,
    sourceName: "file" | "sms",
  ) {
    const incoming = result?.rows || [];
    const checks: Record<number, boolean> = {};
    incoming.forEach((r, idx) => {
      checks[idx] = !r.duplicate;
    });
    setRows(incoming);
    setCheckedMap(checks);
    setSkipped(result?.skipped || []);
    setImportSource(sourceName);
    setActiveImportId(randomHex12());
    setSaveError("");
  }

  async function onPickFile(pickedFile?: File) {
    if (!pickedFile) return;
    setFile(pickedFile);
    setBusy(true);
    try {
      const res = (await uploadImport(pickedFile)) as FileImportResponse;
      setFileRes(res);
      setMapping(res.mapping || null);
      initPreview(res, "file");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "";
      toast.error(ui.errors[msg] || ui.errors.failed);
    } finally {
      setBusy(false);
    }
  }

  async function applyFileMapping() {
    if (!file || !mapping) return;
    setBusy(true);
    try {
      const res = (await uploadImport(file, mapping)) as FileImportResponse;
      setFileRes(res);
      setMapping(res.mapping || mapping);
      initPreview(res, "file");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "";
      toast.error(ui.errors[msg] || ui.errors.failed);
    } finally {
      setBusy(false);
    }
  }

  async function readSmsMessages() {
    if (!smsText.trim()) return;
    setBusy(true);
    setSmsRes(null);
    let start = 0;
    let combinedRows: ImportRow[] = [];
    let combinedSkipped: SkippedRow[] = [];
    let meta: SmsMeta = { repeats: 0, cut: 0, unread: 0, total: 0 };

    try {
      while (true) {
        const res = await api<SmsImportResponse>("import/sms", {
          method: "POST",
          body: { text: smsText, start },
        });
        combinedRows = combinedRows.concat(res.rows || []);
        combinedSkipped = combinedSkipped.concat(res.skipped || []);
        meta = {
          repeats: (meta.repeats || 0) + (res.repeats || 0),
          cut: Math.max(meta.cut || 0, res.cut || 0),
          unread: (meta.unread || 0) + (res.unread || 0),
          total: res.total || combinedRows.length,
        };
        setSmsProgress({
          done: Math.min(res.next || res.total || 0, res.total || 0),
          total: res.total || 0,
        });
        if (!res.next || res.next >= (res.total || 0)) break;
        start = res.next;
      }
      setSmsRes(meta);
      initPreview({ rows: combinedRows, skipped: combinedSkipped }, "sms");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "";
      toast.error(ui.errors[msg] || ui.errors.failed);
    } finally {
      setBusy(false);
      setSmsProgress(null);
    }
  }

  async function commitSelected() {
    const selected = rows.filter((_, idx) => checkedMap[idx]);
    if (!selected.length || busy) return;
    setBusy(true);
    setSaveError("");
    const idToSend = activeImportId || randomHex12();
    setActiveImportId(idToSend);
    let totalSaved = 0;

    try {
      for (let i = 0; i < selected.length; i += BATCH_SIZE) {
        const chunk = selected.slice(i, i + BATCH_SIZE);
        const res = await api<{ saved?: number }>("import", {
          method: "POST",
          body: { source: importSource, rows: chunk, import_id: idToSend },
        });
        totalSaved += res?.saved ?? chunk.length;
      }
      toast.success(ui.imported(totalSaved));
      notifyDataChanged();
      setRows([]);
      setFileRes(null);
      setSmsText("");
      await loadHistory();
    } catch {
      setSaveError(ui.saveFailed);
      toast.error(ui.saveFailed);
    } finally {
      setBusy(false);
    }
  }

  async function undoHistory(id: string) {
    try {
      const res = await api<{ removed?: number }>(`imports/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
      toast.success(ui.undone(res?.removed ?? 0));
      notifyDataChanged();
      loadHistory();
    } catch {
      toast.error(ui.errors.failed);
    }
  }

  const selectedCount = rows.filter((_, i) => checkedMap[i]).length;

  return (
    <div className="space-y-5">
      <PageHeader title={t.nav.import} subtitle={t.navDesc.import} />

      <Panel>
        <UnderlineTabs
          value={tab}
          onChange={(v) => {
            setTab(v);
            setRows([]);
            setSaveError("");
          }}
          items={[
            { value: "file", label: ui.tabs.file },
            { value: "sms", label: ui.tabs.sms },
          ]}
          className="mb-4"
        />

        {tab === "file" ? (
          <div className="space-y-4">
            <p className="text-sm text-muted">{ui.fileHint}</p>
            <div className="flex flex-wrap items-center gap-3">
              <label className="h-9 px-4 rounded-control bg-primary text-on-primary text-xs font-medium inline-flex items-center cursor-pointer pressable">
                <input
                  type="file"
                  accept=".csv,.xlsx,.txt"
                  className="hidden"
                  onChange={(e) => onPickFile(e.target.files?.[0])}
                />
                <span>{ui.chooseFile}</span>
              </label>
              {file && <span className="text-xs text-ink font-mono">{file.name}</span>}
            </div>

            {mapping && fileRes?.columns && (
              <div className="pt-4 border-t border-rule space-y-3">
                <div className="text-sm font-medium text-ink">
                  {fileRes.guessed ? ui.mappingGuessed : ui.mappingPick}
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  {MAPPING_FIELDS.map((fieldKey: MappingFieldKey) => (
                    <Field key={fieldKey} label={ui.fields[fieldKey]}>
                      <Select
                        compact
                        value={mapping[fieldKey] ?? ""}
                        onChange={(e) =>
                          setMapping((m) => ({
                            ...m,
                            [fieldKey]: e.target.value === "" ? null : Number(e.target.value),
                          }))
                        }
                      >
                        <option value="">{ui.none}</option>
                        {fileRes.columns?.map((col, idx) => (
                          <option key={idx} value={idx}>
                            {col || ui.columnN(idx + 1)}
                          </option>
                        ))}
                      </Select>
                    </Field>
                  ))}

                  <Field label={ui.fields.date_order}>
                    <Select
                      compact
                      value={mapping.date_order || "dmy"}
                      onChange={(e) => setMapping((m) => ({ ...m, date_order: e.target.value }))}
                    >
                      <option value="dmy">{ui.orders.dmy}</option>
                      <option value="mdy">{ui.orders.mdy}</option>
                      <option value="ymd">{ui.orders.ymd}</option>
                    </Select>
                  </Field>
                </div>

                <div className="flex justify-end">
                  <Button size="sm" variant="secondary" disabled={busy} onClick={applyFileMapping}>
                    {ui.applyMapping}
                  </Button>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            <p className="text-sm text-muted">{ui.smsHint}</p>
            <Textarea
              rows={6}
              value={smsText}
              onChange={(e) => setSmsText(e.target.value)}
              placeholder={ui.smsPlaceholder}
            />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="text-xs text-muted">
                {smsProgress && ui.progress(smsProgress.done, smsProgress.total)}
                {smsRes && (
                  <span className="flex flex-wrap gap-3">
                    {smsRes.repeats > 0 && <span>{ui.repeats(smsRes.repeats)}</span>}
                    {smsRes.cut > 0 && <span>{ui.cut(smsRes.cut)}</span>}
                    {smsRes.unread > 0 && <span>{ui.overCap(smsRes.unread)}</span>}
                  </span>
                )}
              </div>
              <Button
                size="sm"
                variant="primary"
                disabled={busy || !smsText.trim()}
                onClick={readSmsMessages}
              >
                {busy ? ui.reading : ui.readMessages}
              </Button>
            </div>
          </div>
        )}
      </Panel>

      {/* Preview Rows */}
      {(rows.length > 0 || skipped.length > 0) && (
        <Panel>
          <PanelHeader
            title={ui.previewTitle}
            subtitle={ui.selectedOf(selectedCount, rows.length)}
            action={
              <Button
                size="sm"
                variant="primary"
                disabled={busy || selectedCount === 0}
                onClick={commitSelected}
              >
                {ui.importN(selectedCount)}
              </Button>
            }
          />
          {saveError && <p className="text-xs text-negative mb-3">{saveError}</p>}
          {rows.length === 0 ? (
            <EmptyState message={ui.nothingFound} />
          ) : (
            <div className="divide-y divide-rule text-sm max-h-[420px] overflow-y-auto scroll-contain">
              {rows.map((r, idx) => (
                <label
                  key={idx}
                  className="py-2.5 flex items-center justify-between gap-3 cursor-pointer hover:bg-raised/40 px-1 rounded-control"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <input
                      type="checkbox"
                      checked={Boolean(checkedMap[idx])}
                      onChange={(e) => setCheckedMap((m) => ({ ...m, [idx]: e.target.checked }))}
                      className="w-4 h-4 accent-brand shrink-0"
                    />
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-ink truncate">
                          {tr(r.note || ui.noNote)}
                        </span>
                        <Badge tone={r.kind === "income" ? "positive" : "neutral"}>
                          {ui.kinds[r.kind] || r.kind}
                        </Badge>
                        {r.duplicate && <Badge tone="warning">{ui.duplicate}</Badge>}
                      </div>
                      <div className="text-xs text-faint num mt-0.5" dir="ltr">
                        {r.date} {r.category ? `· ${r.category}` : ""}
                      </div>
                    </div>
                  </div>
                  <span className="num font-semibold text-ink shrink-0" dir="ltr">
                    {egp(r.amount_pt)} {t.egp}
                  </span>
                </label>
              ))}
            </div>
          )}

          {skipped.length > 0 && (
            <details className="mt-4 pt-3 border-t border-rule text-xs text-muted">
              <summary className="cursor-pointer select-none">
                {ui.skippedN(skipped.length)}
              </summary>
              <div className="mt-2 space-y-1">
                {skipped.slice(0, 50).map((s, idx) => (
                  <div key={idx} className="flex justify-between gap-2">
                    <span>{ui.line(s.line)}</span>
                    <span>{ui.reasons[s.reason] || s.reason}</span>
                  </div>
                ))}
              </div>
            </details>
          )}
        </Panel>
      )}

      {/* Past Imports History */}
      <Panel>
        <PanelHeader title={ui.historyTitle} />
        {history.length > 0 ? (
          <div className="divide-y divide-rule text-sm">
            {history.map((item) => (
              <div
                key={item.id}
                className="py-2.5 flex flex-wrap items-center justify-between gap-3"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <Badge tone="neutral">{ui.sources[item.source] || item.source}</Badge>
                    <span className="num text-xs text-faint">{item.created_utc?.slice(0, 10)}</span>
                  </div>
                  <div className="text-xs text-muted mt-0.5">
                    {item.live > 0 ? ui.liveOf(item.live, item.count) : ui.wasUndone(item.count)}
                  </div>
                </div>
                {item.live > 0 && (
                  <Button size="xs" variant="secondary" onClick={() => undoHistory(item.id)}>
                    {ui.undo}
                  </Button>
                )}
              </div>
            ))}
          </div>
        ) : (
          <EmptyState message={ui.noHistory} />
        )}
      </Panel>
    </div>
  );
}
