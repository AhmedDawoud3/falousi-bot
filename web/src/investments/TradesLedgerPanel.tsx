import { useLanguage } from "@/i18n";
import { IconTrash } from "@/ui/Icons";
import { egp, formatNumber } from "@/ui/money";
import { Badge, EmptyState, Panel, PanelHeader } from "@/ui/ui";

export interface InvestmentTradeItem {
  id: string;
  side: string;
  ticker: string;
  quantity: number;
  price_pt: number;
  trade_date?: string;
}

export interface TradesLedgerPanelProps {
  trades: InvestmentTradeItem[];
  onDeleteTrade: (id: string) => void;
}

export function TradesLedgerPanel({ trades, onDeleteTrade }: TradesLedgerPanelProps) {
  const { t } = useLanguage();
  return (
    <Panel>
      <PanelHeader title={t.trades} />
      {trades.length > 0 ? (
        <div className="divide-y divide-rule text-sm">
          {trades.map((trItem) => (
            <div
              key={trItem.id}
              className="py-2.5 flex flex-wrap items-center justify-between gap-3"
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <Badge tone={trItem.side === "buy" ? "brand" : "warning"}>
                  {t.sides[trItem.side] || trItem.side}
                </Badge>
                <span className="font-mono font-semibold text-ink">{trItem.ticker}</span>
                <span className="text-xs text-faint num" dir="ltr">
                  {formatNumber(trItem.quantity, 4)} @ {egp(trItem.price_pt)}
                </span>
                <span className="text-xs text-faint num" dir="ltr">
                  {trItem.trade_date}
                </span>
              </div>
              <button
                type="button"
                onClick={() => onDeleteTrade(trItem.id)}
                aria-label={t.delete}
                className="p-1.5 text-faint hover:text-negative pressable"
              >
                <IconTrash className="w-4 h-4" />
              </button>
            </div>
          ))}
        </div>
      ) : (
        <EmptyState message={t.noTrades} />
      )}
    </Panel>
  );
}
