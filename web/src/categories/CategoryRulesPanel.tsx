import { type FormEvent, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { api, dataChangedMatches, getCached, onDataChanged } from "@/api/api";
import { catPathLabel, useLanguage } from "@/i18n";
import type { CategoryNode } from "@/types/domain";
import { IconPlus, IconTrash } from "@/ui/Icons";
import { egp } from "@/ui/money";
import { Badge, Button, Field, Input, Panel, PanelHeader, Select } from "@/ui/ui";

interface CategoryRuleItem {
  id: string;
  name?: string;
  pattern: string;
  match_type?: string;
  scope?: string;
  priority?: number;
  hits?: number;
  enabled?: boolean;
  target_path?: string;
  target_path_en?: string;
  [key: string]: unknown;
}

interface CatRuleTestMatch {
  id: string;
  note?: string;
  merchant?: string;
  amount_pt?: number;
}

interface CatRuleTestResult {
  count?: number;
  matches?: CatRuleTestMatch[];
  sample?: CatRuleTestMatch[];
}

interface SettingsGuardrails {
  cat_confidence_threshold?: number | null;
  cat_max_auto_split?: number | null;
  cat_rule_suggest_min?: number | null;
  [key: string]: unknown;
}

export interface CategoryRulesPanelProps {
  categories?: CategoryNode[] | null;
  showGuardrails?: boolean;
}

export function CategoryRulesPanel({
  categories: propCategories = null,
  showGuardrails = true,
}: CategoryRulesPanelProps) {
  const { lang, t } = useLanguage();
  const initialRules = getCached<{ rules?: CategoryRuleItem[] }>("catrules")?.data || null;
  const initialCfg = showGuardrails
    ? getCached<SettingsGuardrails>("settings")?.data || null
    : null;
  const [rules, setRules] = useState<CategoryRuleItem[]>(() => initialRules?.rules || []);
  const [categories, setCategories] = useState<CategoryNode[]>(
    () =>
      propCategories ||
      getCached<{ categories?: CategoryNode[] }>("categories")?.data?.categories ||
      [],
  );
  const [loading, setLoading] = useState(() => !initialRules);
  const [busy, setBusy] = useState(false);

  const [name, setName] = useState("");
  const [matchType, setMatchType] = useState("keyword");
  const [pattern, setPattern] = useState("");
  const [scope, setScope] = useState("exact");
  const [targetId, setTargetId] = useState("");
  const [priority, setPriority] = useState("50");
  const [minEgp, setMinEgp] = useState("");
  const [maxEgp, setMaxEgp] = useState("");
  const [kindFilter, setKindFilter] = useState("");
  const [testResult, setTestResult] = useState<CatRuleTestResult | null>(null);

  const [confThreshold, setConfThreshold] = useState(() =>
    initialCfg?.cat_confidence_threshold != null
      ? String(initialCfg.cat_confidence_threshold)
      : "0.7",
  );
  const [maxAutoSplit, setMaxAutoSplit] = useState(() =>
    initialCfg?.cat_max_auto_split != null ? String(initialCfg.cat_max_auto_split) : "15",
  );
  const [ruleSuggestMin, setRuleSuggestMin] = useState(() =>
    initialCfg?.cat_rule_suggest_min != null ? String(initialCfg.cat_rule_suggest_min) : "3",
  );

  const load = useCallback(async () => {
    try {
      const [rulesRes, catsRes, cfgRes] = await Promise.all([
        api<{ rules?: CategoryRuleItem[] }>("catrules"),
        propCategories ? Promise.resolve(null) : api<{ categories?: CategoryNode[] }>("categories"),
        showGuardrails ? api<SettingsGuardrails>("settings") : Promise.resolve(null),
      ]);
      setRules(rulesRes?.rules || []);
      if (catsRes?.categories) setCategories(catsRes.categories);
      if (cfgRes) {
        if (cfgRes.cat_confidence_threshold != null)
          setConfThreshold(String(cfgRes.cat_confidence_threshold));
        if (cfgRes.cat_max_auto_split != null) setMaxAutoSplit(String(cfgRes.cat_max_auto_split));
        if (cfgRes.cat_rule_suggest_min != null)
          setRuleSuggestMin(String(cfgRes.cat_rule_suggest_min));
      }
    } catch {
      toast.error(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [propCategories, showGuardrails, t.loadFailed]);

  useEffect(() => {
    if (propCategories) setCategories(propCategories);
  }, [propCategories]);

  useEffect(() => {
    load();
    return onDataChanged((e) => {
      if (dataChangedMatches(e, ["catrules", "categories", "settings", "restore"])) {
        load();
      }
    });
  }, [load]);

  function buildPayload() {
    return {
      name: name.trim() || pattern.trim(),
      match_type: matchType,
      pattern: pattern.trim(),
      scope,
      target_category_id: targetId,
      priority: Number(priority) || 50,
      kind_filter: kindFilter,
      min_amount_pt: minEgp ? Math.round((Number(minEgp) || 0) * 100) : null,
      max_amount_pt: maxEgp ? Math.round((Number(maxEgp) || 0) * 100) : null,
    };
  }

  async function handleTestRule() {
    if (!pattern.trim() || !targetId) return;
    setBusy(true);
    try {
      const res = await api<CatRuleTestResult>("catrules/test", {
        method: "POST",
        body: buildPayload(),
      });
      setTestResult(res);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateRule(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!pattern.trim() || !targetId) return;
    setBusy(true);
    try {
      await api("catrules", { method: "POST", body: buildPayload() });
      setName("");
      setPattern("");
      setMinEgp("");
      setMaxEgp("");
      setTestResult(null);
      toast.success(t.saved);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function toggleRule(rule: CategoryRuleItem, patch: Record<string, unknown>) {
    setBusy(true);
    try {
      await api(`catrules/${encodeURIComponent(rule.id)}`, { method: "PATCH", body: patch });
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function deleteRule(ruleId: string) {
    setBusy(true);
    try {
      await api(`catrules/${encodeURIComponent(ruleId)}`, { method: "DELETE" });
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function saveGuardrails(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    try {
      await api("settings", {
        method: "PATCH",
        body: {
          cat_confidence_threshold: Number(confThreshold) || 0.7,
          cat_max_auto_split: Number(maxAutoSplit) || 15,
          cat_rule_suggest_min: Number(ruleSuggestMin) || 3,
        },
      });
      toast.success(t.saved);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <Panel>
        <PanelHeader
          title={t.categoriesUi.rulesUi.addRule}
          subtitle={t.categoriesUi.rulesUi.desc}
        />
        <form
          onSubmit={handleCreateRule}
          className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 items-end"
        >
          <Field label={t.categoriesUi.rulesUi.ruleName}>
            <Input
              compact
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. X Beans"
            />
          </Field>
          <Field label={t.categoriesUi.rulesUi.matchType}>
            <Select compact value={matchType} onChange={(e) => setMatchType(e.target.value)}>
              {Object.entries(t.categoriesUi.rulesUi.matchTypes as Record<string, string>).map(
                ([k, lbl]) => (
                  <option key={k} value={k}>
                    {lbl}
                  </option>
                ),
              )}
            </Select>
          </Field>
          <Field label={t.categoriesUi.rulesUi.pattern}>
            <Input
              compact
              value={pattern}
              onChange={(e) => setPattern(e.target.value)}
              required
              placeholder="x beans"
            />
          </Field>
          <Field label={t.categoriesUi.rulesUi.scope}>
            <Select compact value={scope} onChange={(e) => setScope(e.target.value)}>
              <option value="exact">{t.categoriesUi.rulesUi.scopes.exact}</option>
              <option value="subtree">{t.categoriesUi.rulesUi.scopes.subtree}</option>
            </Select>
          </Field>
          <Field label={t.categoriesUi.rulesUi.targetCategory} className="sm:col-span-2">
            <Select compact value={targetId} onChange={(e) => setTargetId(e.target.value)} required>
              <option value="">—</option>
              {categories.map((c) => {
                const cid = String(c.id || c.key || "");
                return (
                  <option key={cid} value={cid}>
                    {catPathLabel(c, lang)}
                  </option>
                );
              })}
            </Select>
          </Field>
          <Field label={t.categoriesUi.rulesUi.priority}>
            <Input
              compact
              type="number"
              value={priority}
              onChange={(e) => setPriority(e.target.value)}
              className="num"
            />
          </Field>
          <Field label={t.categoriesUi.rulesUi.kindFilter}>
            <Select compact value={kindFilter} onChange={(e) => setKindFilter(e.target.value)}>
              <option value="">{t.allKinds}</option>
              {["free", "fixed", "goal", "refund"].map((k) => (
                <option key={k} value={k}>
                  {t.kinds[k] || k}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t.categoriesUi.rulesUi.minAmount}>
            <Input
              compact
              type="number"
              step="0.01"
              value={minEgp}
              onChange={(e) => setMinEgp(e.target.value)}
              className="num"
            />
          </Field>
          <Field label={t.categoriesUi.rulesUi.maxAmount}>
            <Input
              compact
              type="number"
              step="0.01"
              value={maxEgp}
              onChange={(e) => setMaxEgp(e.target.value)}
              className="num"
            />
          </Field>
          <div className="sm:col-span-2 flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={busy || !pattern.trim() || !targetId}
              onClick={handleTestRule}
            >
              {t.categoriesUi.rulesUi.testRule}
            </Button>
            <Button
              type="submit"
              size="sm"
              variant="primary"
              disabled={busy || !pattern.trim() || !targetId}
            >
              <IconPlus className="w-4 h-4" />
              <span>{t.categoriesUi.rulesUi.addRule}</span>
            </Button>
          </div>
        </form>

        {testResult && (
          <div className="mt-3 pt-3 border-t border-rule text-xs space-y-1.5">
            <div className="font-medium text-brand">
              {t.categoriesUi.rulesUi.testMatches(testResult.count || 0)}
            </div>
            {(testResult.matches || testResult.sample || []).slice(0, 5).map((m) => (
              <div key={m.id} className="text-muted flex items-center justify-between gap-2">
                <span className="truncate">{m.note || m.merchant || m.id}</span>
                <span className="num shrink-0">{egp(m.amount_pt)}</span>
              </div>
            ))}
          </div>
        )}
      </Panel>

      <Panel>
        <PanelHeader title={t.categoriesUi.tabs.rules} subtitle={`${rules.length}`} />
        {loading ? (
          <p className="text-xs text-faint">…</p>
        ) : rules.length === 0 ? (
          <p className="text-xs text-faint">{t.noData}</p>
        ) : (
          <div className="divide-y divide-rule text-xs">
            {rules.map((r) => (
              <div key={r.id} className="py-2.5 flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-semibold text-ink">{r.name || r.pattern}</span>
                    <Badge tone={r.scope === "exact" ? "positive" : "brand"}>{r.scope}</Badge>
                    <Badge tone="neutral">{r.match_type}</Badge>
                    <span className="text-faint num">
                      p={r.priority} · {r.hits || 0} {t.categoriesUi.rulesUi.hits}
                    </span>
                  </div>
                  <div className="text-muted">
                    <span className="font-mono" dir="ltr">
                      "{r.pattern}"
                    </span>{" "}
                    <span className="inline-block rtl:rotate-180" aria-hidden="true">
                      →
                    </span>{" "}
                    <span>
                      {lang === "en"
                        ? r.target_path_en || r.target_path
                        : r.target_path || r.target_path_en}
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <Button
                    size="xs"
                    variant={r.enabled ? "secondary" : "ghost"}
                    disabled={busy}
                    onClick={() => toggleRule(r, { enabled: !r.enabled })}
                  >
                    {r.enabled ? t.categoriesUi.rulesUi.enabled : "Off"}
                  </Button>
                  <Button
                    size="xs"
                    variant="ghost"
                    disabled={busy}
                    onClick={() => deleteRule(r.id)}
                  >
                    <IconTrash className="w-3.5 h-3.5" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Panel>

      {showGuardrails && (
        <Panel>
          <PanelHeader title={t.categoriesUi.rulesUi.guardrailsTitle} />
          <form
            onSubmit={saveGuardrails}
            className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end"
          >
            <Field label={t.categoriesUi.rulesUi.confThreshold}>
              <Input
                compact
                type="number"
                step="0.05"
                min="0.1"
                max="0.99"
                value={confThreshold}
                onChange={(e) => setConfThreshold(e.target.value)}
                className="num"
              />
            </Field>
            <Field label={t.categoriesUi.rulesUi.maxAutoSplit}>
              <Input
                compact
                type="number"
                min="1"
                max="100"
                value={maxAutoSplit}
                onChange={(e) => setMaxAutoSplit(e.target.value)}
                className="num"
              />
            </Field>
            <Field label={t.categoriesUi.rulesUi.ruleSuggestMin}>
              <Input
                compact
                type="number"
                min="2"
                max="20"
                value={ruleSuggestMin}
                onChange={(e) => setRuleSuggestMin(e.target.value)}
                className="num"
              />
            </Field>
            <Button type="submit" size="sm" variant="primary" disabled={busy}>
              {t.save}
            </Button>
          </form>
        </Panel>
      )}
    </div>
  );
}
