import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import clsx from "clsx";
import { useLanguage } from "../i18n.jsx";
import { api, egp, uploadImport } from "../lib.js";
import { Badge, Button, CategoryPath, EmptyState, Field, Icon, Panel, Section, Select } from "../ui.jsx";

const SINGLE = ["date", "amount", "debit", "credit", "type", "note", "account"];

// Import history from other apps. The server reads files and messages and checks every row again on import;
// this screen only shows rows, lets the owner pick columns and untick rows, and adds up whole piasters for the summary.
export function Import() {
  const { t } = useLanguage();
  const ti = t.importUi;
  const [tab, setTab] = useState("file");
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null); // {source, rows, skipped, cut, ...}
  const [checked, setChecked] = useState({});
  const [busy, setBusy] = useState("");
  const [pile, setPile] = useState("");
  const [progress, setProgress] = useState(null);
  const [history, setHistory] = useState([]);
  const [accounts, setAccounts] = useState({});

  const loadHistory = useCallback(() => {
    api("imports").then((res) => setHistory(res.imports || [])).catch(() => setHistory([]));
  }, []);

  useEffect(() => {
    loadHistory();
    api("home")
      .then((res) => setAccounts(Object.fromEntries((res.accounts || []).map((a) => [a.id || a.key, a.name]))))
      .catch(() => {});
  }, [loadHistory]);

  function show(next) {
    // One id per preview: pressing Import again after a failure finishes the same batch on the server, never a copy.
    const bytes = crypto.getRandomValues(new Uint8Array(6));
    setPreview({ ...next, importId: Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("") });
    setChecked(Object.fromEntries(next.rows.map((row, i) => [i, !row.duplicate && !row.check])));
  }

  function failed(err) {
    toast.error(ti.errors[err?.message] || ti.errors.failed);
  }

  async function sendFile(chosen, mapping) {
    if (!chosen) return;
    setBusy("read");
    try {
      const res = await uploadImport(chosen, mapping);
      show({ ...res, source: "file" });
    } catch (err) {
      failed(err);
    } finally {
      setBusy("");
    }
  }

  async function readPile() {
    setBusy("read");
    let start = 0;
    const all = { rows: [], skipped: [], source: "sms", total: 0, cut: 0, repeats: 0, unread: 0 };
    try {
      for (;;) {
        const res = await api("import/sms", { method: "POST", body: { text: pile, start } });
        all.rows.push(...res.rows);
        all.skipped.push(...res.skipped);
        Object.assign(all, { total: res.total, cut: res.cut, repeats: res.repeats, unread: res.unread });
        setProgress({ done: res.next ?? res.total - res.unread, total: res.total });
        if (res.next == null) break;
        start = res.next;
      }
      show(all);
    } catch (err) {
      failed(err);
    } finally {
      setBusy("");
      setProgress(null);
    }
  }

  function loadTextFile(chosen) {
    if (!chosen) return;
    chosen.text().then(setPile).catch(() => {});
  }

  const selected = useMemo(
    () => (preview ? preview.rows.filter((_, i) => checked[i]) : []),
    [preview, checked]
  );
  const totals = useMemo(() => {
    const sums = {};
    for (const row of selected) sums[row.kind] = (sums[row.kind] || 0) + row.amount_pt;
    return sums;
  }, [selected]);

  async function save() {
    setBusy("save");
    try {
      const res = await api("import", { method: "POST", body: { source: preview.source, rows: selected, import_id: preview.importId } });
      toast.success(ti.imported(res.saved));
      setPreview(null);
      setFile(null);
      setPile("");
      loadHistory();
    } catch (err) {
      // Rows go in 100 at a time, so part may be saved: say so, and show the batch as it stands.
      toast.error(ti.errors[err?.message] || ti.saveFailed);
      loadHistory();
    } finally {
      setBusy("");
    }
  }

  async function undo(id) {
    try {
      const res = await api(`imports/${id}`, { method: "DELETE" });
      toast.success(ti.undone(res.removed));
      loadHistory();
    } catch (err) {
      failed(err);
    }
  }

  return (
    <div className="space-y-4">
      <Panel className="space-y-3">
        <div className="flex gap-1.5" role="tablist">
          {["file", "sms"].map((key) => (
            <Button
              key={key}
              size="sm"
              variant={tab === key ? "primary" : "secondary"}
              onClick={() => {
                setTab(key);
                setPreview(null);
              }}
            >
              {ti.tabs[key]}
            </Button>
          ))}
        </div>

        {tab === "file" ? (
          <div className="space-y-2">
            <p className="text-xs text-muted">{ti.fileHint}</p>
            <input
              type="file"
              accept=".csv,.xlsx,.txt,text/csv"
              aria-label={ti.chooseFile}
              className="block w-full text-[13px] text-ink file:me-3 file:h-9 file:px-3 file:rounded-md file:border file:border-control file:bg-surface file:text-ink"
              onChange={(e) => {
                const chosen = e.target.files?.[0] || null;
                setFile(chosen);
                sendFile(chosen, null);
              }}
            />
          </div>
        ) : (
          <div className="space-y-2">
            <p className="text-xs text-muted">{ti.smsHint}</p>
            <textarea
              value={pile}
              onChange={(e) => setPile(e.target.value)}
              rows={7}
              dir="auto"
              placeholder={ti.smsPlaceholder}
              className="w-full px-3 py-2 rounded-md bg-raised border border-control text-ink text-[13px] placeholder:text-faint focus:border-ink focus:bg-surface"
            />
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={readPile} disabled={!pile.trim() || Boolean(busy)}>
                <Icon name="sparkles" className="w-4 h-4" />
                <span>{busy === "read" ? ti.reading : ti.readMessages}</span>
              </Button>
              <input
                type="file"
                accept=".txt,text/plain"
                aria-label={ti.chooseText}
                className="text-[13px] text-muted file:me-2 file:h-8 file:px-2.5 file:rounded file:border file:border-control file:bg-surface file:text-ink"
                onChange={(e) => loadTextFile(e.target.files?.[0])}
              />
              {progress && <span className="text-xs text-muted num">{ti.progress(progress.done, progress.total)}</span>}
            </div>
          </div>
        )}
        {busy === "read" && tab === "file" && <p className="text-xs text-muted">{ti.reading}</p>}
      </Panel>

      {preview?.source === "file" && (
        <MappingPanel preview={preview} onApply={(mapping) => sendFile(file, mapping)} busy={Boolean(busy)} />
      )}

      {preview && (
        <Section
          title={ti.previewTitle}
          description={ti.selectedOf(selected.length, preview.rows.length)}
          action={
            <Button onClick={save} disabled={!selected.length || Boolean(busy)}>
              <Icon name="check" className="w-4 h-4" />
              <span>{busy === "save" ? t.saving : ti.importN(selected.length)}</span>
            </Button>
          }
        >
          <Notes preview={preview} />
          <div className="flex flex-wrap gap-2 mb-3">
            {Object.entries(totals).map(([kind, pt]) => (
              <Badge key={kind} tone={kind === "income" ? "ok" : "neutral"} className="num">
                {ti.kinds[kind] || kind}: {egp(pt)} {t.egp}
              </Badge>
            ))}
          </div>
          {preview.rows.length ? (
            <ul className="divide-y divide-rule border border-rule rounded-md">
              {preview.rows.map((row, i) => (
                <li key={i} className={clsx("flex items-start gap-3 px-3 py-2", !checked[i] && "opacity-60")}>
                  <input
                    type="checkbox"
                    className="mt-1 w-4 h-4 shrink-0"
                    checked={Boolean(checked[i])}
                    aria-label={ti.includeRow(row.line)}
                    onChange={(e) => setChecked((old) => ({ ...old, [i]: e.target.checked }))}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5 text-[13px] text-ink">
                      <bdi className="truncate max-w-[32ch]">{row.note || ti.noNote}</bdi>
                      {row.duplicate && <Badge tone="wait">{ti.duplicate}</Badge>}
                      {row.check && <Badge tone="stop">{ti.check}</Badge>}
                    </div>
                    <div className="text-xs text-muted flex flex-wrap gap-x-2">
                      <span className="num">⁦{row.date}⁩</span>
                      {row.category && <CategoryPath path={row.category} />}
                      <bdi>{accounts[row.account] || row.account}</bdi>
                      {row.to_account && <bdi>→ {accounts[row.to_account] || row.to_account}</bdi>}
                    </div>
                  </div>
                  <div className="text-end shrink-0">
                    <div className={clsx("num text-[13px] font-semibold", row.kind === "income" ? "text-brand" : "text-ink")}>
                      <bdi dir="ltr">
                        {row.kind === "income" ? "+" : ""}
                        {egp(row.amount_pt)}
                      </bdi>
                    </div>
                    <div className="text-xs text-muted">{ti.kinds[row.kind] || row.kind}</div>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState message={ti.nothingFound} />
          )}
          {preview.skipped.length > 0 && (
            <details className="mt-3 text-xs text-muted">
              <summary className="cursor-pointer">{ti.skippedN(preview.skipped.length)}</summary>
              <ul className="mt-2 space-y-0.5">
                {preview.skipped.map((each) => (
                  <li key={each.line} className="num">
                    {ti.line(each.line)}: {ti.reasons[each.reason] || each.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </Section>
      )}

      <Section title={ti.historyTitle}>
        {history.length ? (
          <ul className="divide-y divide-rule">
            {history.map((batch) => (
              <li key={batch.id} className="flex items-center justify-between gap-3 py-2">
                <div className="min-w-0">
                  <div className="text-[13px] text-ink">
                    {ti.sources[batch.source] || batch.source} · <span className="num">⁦{batch.created_utc.slice(0, 10)}⁩</span>
                  </div>
                  <div className="text-xs text-muted num">
                    {batch.live ? ti.liveOf(batch.live, batch.count) : ti.wasUndone(batch.count)}
                    {Object.entries(batch.totals).map(([kind, pt]) => ` · ${ti.kinds[kind] || kind} ${egp(pt)}`)}
                  </div>
                </div>
                {batch.live > 0 && (
                  <Button size="sm" variant="danger" onClick={() => undo(batch.id)}>
                    {ti.undo}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState message={ti.noHistory} />
        )}
      </Section>
    </div>
  );
}

function Notes({ preview }) {
  const { t } = useLanguage();
  const ti = t.importUi;
  const notes = [];
  if (preview.cut) notes.push(ti.cut(preview.cut));
  if (preview.repeats) notes.push(ti.repeats(preview.repeats));
  if (preview.unread) notes.push(ti.overCap(preview.unread));
  if (preview.rows.some((row) => row.duplicate)) notes.push(ti.duplicatesNote);
  if (!notes.length) return null;
  return (
    <ul className="mb-3 space-y-1 text-xs text-wait">
      {notes.map((note) => (
        <li key={note}>{note}</li>
      ))}
    </ul>
  );
}

function MappingPanel({ preview, onApply, busy }) {
  const { t } = useLanguage();
  const ti = t.importUi;
  const [mapping, setMapping] = useState(preview.mapping);
  useEffect(() => setMapping(preview.mapping), [preview.mapping]);

  const set = (name, value) => setMapping((old) => ({ ...old, [name]: value }));
  const column = (name) => (e) => set(name, e.target.value === "" ? null : Number(e.target.value));
  const options = preview.columns.map((name, i) => (
    <option key={i} value={i}>
      {name || ti.columnN(i + 1)}
      {preview.examples[i] ? ` (${preview.examples[i]})` : ""}
    </option>
  ));
  const typeValues = mapping.type != null ? preview.choices[mapping.type] || [] : [];
  const roleOf = (value) =>
    mapping.income_values.includes(value) ? "income" : mapping.transfer_values.includes(value) ? "transfer" : "free";
  const setRole = (value, role) =>
    setMapping((old) => ({
      ...old,
      income_values: [...old.income_values.filter((v) => v !== value), ...(role === "income" ? [value] : [])],
      transfer_values: [...old.transfer_values.filter((v) => v !== value), ...(role === "transfer" ? [value] : [])],
    }));
  const categories = [0, 1, 2].map((i) => mapping.category[i] ?? null);
  const setCategory = (i, value) => {
    const next = [...categories];
    next[i] = value === "" ? null : Number(value);
    set("category", next.filter((v) => v != null));
  };

  return (
    <Section title={ti.mappingTitle} description={preview.guessed ? ti.mappingGuessed : ti.mappingPick}>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        {SINGLE.map((name) => (
          <Field key={name} label={ti.fields[name]}>
            <Select value={mapping[name] ?? ""} onChange={column(name)}>
              <option value="">{ti.none}</option>
              {options}
            </Select>
          </Field>
        ))}
        <Field label={ti.fields.date_order}>
          <Select value={mapping.date_order} onChange={(e) => set("date_order", e.target.value)}>
            {["dmy", "mdy", "ymd"].map((order) => (
              <option key={order} value={order}>
                {ti.orders[order]}
              </option>
            ))}
          </Select>
        </Field>
        {mapping.amount != null && (
          <Field label={ti.fields.spending_sign}>
            <Select value={mapping.spending_sign} onChange={(e) => set("spending_sign", e.target.value)}>
              <option value="negative">{ti.signs.negative}</option>
              <option value="positive">{ti.signs.positive}</option>
            </Select>
          </Field>
        )}
        {categories.map((value, i) => (
          <Field key={`c${i}`} label={ti.categoryLevel(i + 1)}>
            <Select value={value ?? ""} onChange={(e) => setCategory(i, e.target.value)}>
              <option value="">{ti.none}</option>
              {options}
            </Select>
          </Field>
        ))}
      </div>
      {typeValues.length > 0 && (
        <div className="mt-3 space-y-2">
          <p className="text-xs text-muted">{ti.typeValuesHint}</p>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
            {typeValues.map((value) => (
              <Field key={value} label={<bdi>{value}</bdi>}>
                <Select value={roleOf(value)} onChange={(e) => setRole(value, e.target.value)}>
                  <option value="free">{ti.kinds.free}</option>
                  <option value="income">{ti.kinds.income}</option>
                  <option value="transfer">{ti.skipTransfer}</option>
                </Select>
              </Field>
            ))}
          </div>
        </div>
      )}
      <div className="mt-3">
        <Button
          variant="secondary"
          onClick={() => onApply(mapping)}
          disabled={busy || mapping.date == null || (mapping.amount == null && mapping.debit == null && mapping.credit == null)}
        >
          {ti.applyMapping}
        </Button>
      </div>
    </Section>
  );
}
