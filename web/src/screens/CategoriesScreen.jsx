import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Button, EmptyState, ErrorBlock, Input, PageHeader, Panel, SkeletonRows } from "../components/ui.jsx";
import { api, notifyDataChanged, onDataChanged } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { egp } from "../lib/money.js";

function CategoryRow({ node, busy, onMove, onDelete }) {
  const { t, tr } = useLanguage();
  const [editing, setEditing] = useState(false);
  const [path, setPath] = useState(node.canonical);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const ui = t.categoriesUi;

  return (
    <li className="py-2.5 border-b border-rule last:border-b-0">
      <div className="flex flex-wrap items-center justify-between gap-2" style={{ paddingInlineStart: `${node.depth * 20}px` }}>
        <div className="min-w-0">
          <span className="text-sm font-medium text-ink">{tr(node.name)}</span>
          <span className="ms-2 text-xs text-faint num">
            {ui.entries(node.count_all)} · {egp(node.total_all_pt)}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <Button size="xs" variant="ghost" disabled={busy} onClick={() => setEditing((v) => !v)}>
            {ui.edit}
          </Button>
          <Button
            size="xs"
            variant={confirmDelete ? "danger" : "ghost"}
            disabled={busy}
            onClick={() => {
              if (!confirmDelete) return setConfirmDelete(true);
              setConfirmDelete(false);
              onDelete(node);
            }}
          >
            {confirmDelete ? t.confirmDelete : ui.remove}
          </Button>
        </div>
      </div>
      {editing && (
        <div className="mt-2 flex items-center gap-1.5" style={{ paddingInlineStart: `${node.depth * 20}px` }}>
          <Input compact value={path} onChange={(e) => setPath(e.target.value)} className="flex-1" aria-label={ui.pathLabel} />
          <Button
            size="xs"
            variant="primary"
            disabled={busy || !path.trim() || path.trim() === node.canonical}
            onClick={async () => {
              if (await onMove(node, path.trim())) setEditing(false);
            }}
          >
            {t.entriesUi.apply}
          </Button>
        </div>
      )}
    </li>
  );
}

export function CategoriesScreen() {
  const { t } = useLanguage();
  const ui = t.categoriesUi;
  const [nodes, setNodes] = useState([]);
  const [proposals, setProposals] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setError("");
      const res = await api("categories");
      setNodes(res?.categories || []);
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged(load);
  }, [load]);

  function undoToast(label, runId) {
    toast.success(label, {
      duration: 6000,
      action: {
        label: t.undo,
        onClick: async () => {
          try {
            await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
            notifyDataChanged();
          } catch {
            toast.error(t.chatUi.failed);
          }
        },
      },
    });
  }

  async function run(path, body, label) {
    setBusy(true);
    try {
      const res = await api(path, { method: "POST", body });
      await load();
      notifyDataChanged();
      if (res?.undo?.run_id) undoToast(label(res), res.undo.run_id);
      return true;
    } catch {
      toast.error(t.chatUi.failed);
      return false;
    } finally {
      setBusy(false);
    }
  }

  const moveNode = (node, to) => run("categories/move", { from: node.canonical, to }, (res) => ui.moved(res.moved));
  const deleteNode = (node) => run("categories/delete", { path: node.canonical }, (res) => ui.deleted(res.moved));

  async function tidy() {
    setBusy(true);
    try {
      const res = await api("categories/tidy", { method: "POST" });
      setProposals(res?.proposals || []);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function accept(proposal) {
    const ok = await moveNode({ canonical: proposal.from }, proposal.to);
    if (ok) setProposals((list) => list.filter((p) => p !== proposal));
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title={t.nav.categories}
        subtitle={t.navDesc.categories}
        actions={
          <Button variant="secondary" disabled={busy || nodes.length < 2} onClick={tidy}>
            {busy ? "…" : ui.aiTidy}
          </Button>
        }
      />
      {error && <ErrorBlock message={error} onRetry={load} />}

      {proposals && (
        <Panel>
          <h2 className="text-sm font-semibold text-ink mb-2">{ui.proposals}</h2>
          {proposals.length === 0 ? (
            <p className="text-sm text-muted">{ui.noProposals}</p>
          ) : (
            <ul>
              {proposals.map((p) => (
                <li key={p.from} className="py-2 border-b border-rule last:border-b-0 flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0 text-sm">
                    <div className="text-ink">
                      {p.from} <span className="text-faint">→</span> {p.to}
                    </div>
                    {p.reason && <div className="text-xs text-muted">{p.reason}</div>}
                  </div>
                  <div className="flex gap-1.5">
                    <Button size="xs" variant="primary" disabled={busy} onClick={() => accept(p)}>
                      {ui.accept}
                    </Button>
                    <Button size="xs" variant="ghost" disabled={busy} onClick={() => setProposals((list) => list.filter((x) => x !== p))}>
                      {ui.dismiss}
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      )}

      <Panel>
        {loading ? (
          <SkeletonRows rows={6} />
        ) : nodes.length === 0 ? (
          <EmptyState message={ui.empty} />
        ) : (
          <ul>
            {nodes.map((node) => (
              <CategoryRow key={node.key} node={node} busy={busy} onMove={moveNode} onDelete={deleteNode} />
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}
