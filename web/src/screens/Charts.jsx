import { useEffect, useRef, useState } from "react";
import { useLang } from "../i18n";
import { currentMonth, fmt, monthName, shiftMonth, shortMonth, useData } from "../lib";
import { Button, Loading, Money, Panel, Section } from "../ui";

const HEIGHT = 220;
const LEFT = 58;
const RIGHT = 14;
const TOP = 14;
const BOTTOM = 26;
const PLOT_H = HEIGHT - TOP - BOTTOM;

function niceMax(value) {
  if (value <= 0) return 100;
  const size = 10 ** Math.floor(Math.log10(value));
  for (const step of [1, 2, 2.5, 5, 10]) if (value <= step * size) return step * size;
  return 10 * size;
}

function Grid({ width, top, min = 0 }) {
  const ticks = [0, 0.5, 1].map((part) => min + (top - min) * part);
  const y = (value) => TOP + PLOT_H - ((value - min) / (top - min)) * PLOT_H;
  return ticks.map((value) => (
    <g key={value}>
      <line x1={LEFT} x2={width - RIGHT} y1={y(value)} y2={y(value)} stroke="var(--line)" strokeWidth="1" />
      <text x={LEFT - 8} y={y(value) + 4} textAnchor="end">
        {fmt(value)}
      </text>
    </g>
  ));
}

function Readout({ width, x, lines }) {
  const boxWidth = 150;
  const boxX = x > width / 2 ? x - boxWidth - 8 : x + 8;
  return (
    <g pointerEvents="none">
      <line x1={x} x2={x} y1={TOP} y2={TOP + PLOT_H} stroke="var(--muted)" strokeWidth="1" />
      <rect x={boxX} y={TOP} width={boxWidth} height={10 + lines.length * 17} rx="4" fill="var(--panel)" stroke="var(--line)" />
      {lines.map((line, index) => (
        <text key={line} x={boxX + 8} y={TOP + 18 + index * 17} style={{ fill: "var(--ink)" }}>
          {line}
        </text>
      ))}
    </g>
  );
}

/** Draws at the panel's real pixel width, so chart text stays readable on a phone. */
function Plot({ label, onPick, count, children }) {
  const holder = useRef(null);
  const [width, setWidth] = useState(340);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(260, Math.round(entry.contentRect.width))));
    observer.observe(holder.current);
    return () => observer.disconnect();
  }, []);
  function pick(event) {
    const box = event.currentTarget.getBoundingClientRect();
    const index = Math.round(((event.clientX - box.left - LEFT) / (width - LEFT - RIGHT)) * (count - 1));
    onPick(Math.max(0, Math.min(count - 1, index)));
  }
  return (
    <div ref={holder} className="min-w-0">
      <svg className="chart block touch-pan-y" dir="ltr" width={width} height={HEIGHT} viewBox={`0 0 ${width} ${HEIGHT}`} role="img" aria-label={label} onPointerMove={pick} onPointerDown={pick} onPointerLeave={() => onPick(null)}>
        {children(width)}
      </svg>
    </div>
  );
}

function OnTrack({ data }) {
  const { t } = useLang();
  const [hover, setHover] = useState(null);
  const { days, days_in_month: total, budget_pt: budget } = data;
  const top = niceMax(Math.max(budget, ...days.map((day) => day.used_pt)));
  const y = (value) => TOP + PLOT_H - (value / top) * PLOT_H;
  const last = days[days.length - 1];
  const over = last && last.used_pt > budget;
  const point = hover != null ? days[Math.min(hover, days.length - 1)] : null;
  return (
    <Plot label={t("onTrack")} count={days.length} onPick={setHover}>
      {(width) => {
        const x = (day) => LEFT + ((day - 1) / Math.max(1, total - 1)) * (width - LEFT - RIGHT);
        return (
          <>
            <Grid width={width} top={top} />
            <line x1={x(1)} y1={y(budget / total)} x2={x(total)} y2={y(budget)} stroke="var(--muted)" strokeWidth="1.5" strokeDasharray="4 4" />
            <text x={x(total) - 4} y={y(budget) - 6} textAnchor="end">
              {t("evenPace")}
            </text>
            {days.length > 1 && <polyline points={days.map((day) => `${x(day.day)},${y(day.used_pt)}`).join(" ")} fill="none" stroke={over ? "var(--stop)" : "var(--brand)"} strokeWidth="2.5" strokeLinejoin="round" />}
            {last && <circle cx={x(last.day)} cy={y(last.used_pt)} r="4" fill={over ? "var(--stop)" : "var(--brand)"} stroke="var(--panel)" strokeWidth="2" />}
            <text x={LEFT} y={HEIGHT - 8}>
              1
            </text>
            <text x={width - RIGHT} y={HEIGHT - 8} textAnchor="end">
              {total}
            </text>
            {point && <Readout width={width} x={x(point.day)} lines={[`${point.day}`, `${t("spent")}: ${fmt(point.used_pt)}`, `${t("evenPace")}: ${fmt(point.pace_pt)}`]} />}
          </>
        );
      }}
    </Plot>
  );
}

function History({ rows }) {
  const { t, lang } = useLang();
  const [hover, setHover] = useState(null);
  const top = niceMax(Math.max(...rows.flatMap((row) => [row.used_pt, row.budget_pt]), 1));
  const y = (value) => TOP + PLOT_H - (value / top) * PLOT_H;
  const point = hover != null ? rows[hover] : null;
  return (
    <Plot label={t("monthHistory")} count={rows.length} onPick={setHover}>
      {(width) => {
        const slot = (width - LEFT - RIGHT) / rows.length;
        const every = width < 480 ? 3 : 2;
        return (
          <>
            <Grid width={width} top={top} />
            {rows.map((row, index) => {
              const left = LEFT + index * slot + slot * 0.2;
              const bar = slot * 0.6;
              const over = row.used_pt > row.budget_pt;
              return (
                <g key={row.month}>
                  {row.used_pt > 0 && <rect x={left} y={y(row.used_pt)} width={bar} height={y(0) - y(row.used_pt)} rx="2" fill={over ? "var(--stop)" : "var(--brand)"} opacity={hover === index || hover == null ? 1 : 0.55} />}
                  <line x1={left - 2} x2={left + bar + 2} y1={y(row.budget_pt)} y2={y(row.budget_pt)} stroke="var(--ink)" strokeWidth="2" />
                  {(rows.length - 1 - index) % every === 0 && (
                    <text x={left + bar / 2} y={HEIGHT - 8} textAnchor="middle">
                      {shortMonth(row.month, lang)}
                    </text>
                  )}
                </g>
              );
            })}
            {point && <Readout width={width} x={LEFT + hover * slot + slot / 2} lines={[shortMonth(point.month, lang), `${t("spent")}: ${fmt(point.used_pt)}`, `${t("budgetMark")}: ${fmt(point.budget_pt)}`]} />}
          </>
        );
      }}
    </Plot>
  );
}

function NetWorth({ rows }) {
  const { t, lang } = useLang();
  const [hover, setHover] = useState(null);
  const totals = rows.map((row) => row.total_pt);
  const high = niceMax(Math.max(...totals, 1));
  const low = Math.min(0, ...totals);
  const y = (value) => TOP + PLOT_H - ((value - low) / (high - low)) * PLOT_H;
  const point = hover != null ? rows[hover] : null;
  return (
    <Plot label={t("netWorth")} count={rows.length} onPick={setHover}>
      {(width) => {
        const x = (index) => LEFT + (index / Math.max(1, rows.length - 1)) * (width - LEFT - RIGHT);
        return (
          <>
            <Grid width={width} top={high} min={low} />
            <polyline points={rows.map((row, index) => `${x(index)},${y(row.total_pt)}`).join(" ")} fill="none" stroke="var(--brand)" strokeWidth="2.5" strokeLinejoin="round" />
            <circle cx={x(rows.length - 1)} cy={y(totals[totals.length - 1])} r="4" fill="var(--brand)" stroke="var(--panel)" strokeWidth="2" />
            <text x={LEFT} y={HEIGHT - 8}>
              {shortMonth(rows[0].month, lang)}
            </text>
            <text x={width - RIGHT} y={HEIGHT - 8} textAnchor="end">
              {shortMonth(rows[rows.length - 1].month, lang)}
            </text>
            {point && <Readout width={width} x={x(hover)} lines={[shortMonth(point.month, lang), `${t("total")}: ${fmt(point.total_pt)}`, `${t("cash")}: ${fmt(point.cash_pt)}`, `${t("invested")}: ${fmt(point.investments_pt)}`]} />}
          </>
        );
      }}
    </Plot>
  );
}

function RankedBars({ rows, labelOf, limitOf, extra }) {
  const { t } = useLang();
  const top = Math.max(...rows.map((row) => Math.max(row.total_pt, limitOf?.(row) || 0)), 1);
  return (
    <div className="grid gap-3">
      {rows.map((row) => {
        const limit = limitOf?.(row);
        const over = limit && row.total_pt > limit;
        return (
          <div key={labelOf(row)} className="grid gap-1 text-sm">
            <div className="flex justify-between gap-3">
              <span className="truncate" dir="auto">
                {labelOf(row) || t("noCategory")}
              </span>
              <span className="whitespace-nowrap">
                <Money pt={row.total_pt} />
                {extra?.(row)}
              </span>
            </div>
            <div className="relative h-2 rounded bg-bg">
              <div className={`h-full rounded ${over ? "bg-stop" : "bg-brand"}`} style={{ width: `${(row.total_pt / top) * 100}%` }} />
              {limit ? <div className="absolute -top-1 -bottom-1 w-0.5 bg-ink" title={`${t("limit")}: ${fmt(limit)}`} style={{ insetInlineStart: `${(limit / top) * 100}%` }} /> : null}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function Table({ headers, rows }) {
  const { t } = useLang();
  return (
    <details className="text-sm">
      <summary className="cursor-pointer text-muted">{t("showTable")}</summary>
      <div className="overflow-x-auto pt-2">
        <table className="w-full text-start">
          <thead>
            <tr>
              {headers.map((header) => (
                <th key={header} className="text-start text-muted font-medium pb-1 pe-4">
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row[0]} className="border-t border-line">
                {row.map((cell, index) => (
                  <td key={index} className="py-1 pe-4 whitespace-nowrap">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export default function Charts() {
  const { t, lang } = useLang();
  const [month, setMonth] = useState(currentMonth());
  const state = useData(`dashboard?month=${month}`);
  const { data } = state;
  return (
    <div className="grid gap-6">
      <div className="flex items-center justify-between gap-2">
        <Button aria-label="-" onClick={() => setMonth(shiftMonth(month, -1))}>
          ‹
        </Button>
        <span className="font-bold">{monthName(month, lang)}</span>
        <Button aria-label="+" onClick={() => setMonth(shiftMonth(month, 1))}>
          ›
        </Button>
      </div>
      {!data ? (
        <Loading state={state} />
      ) : (
        <>
          <Section title={t("onTrack")}>
            <Panel className="grid gap-2">
              <OnTrack data={data.on_track} />
              <Table headers={[t("date"), t("spent"), t("evenPace")]} rows={data.on_track.days.map((day) => [day.day, fmt(day.used_pt), fmt(day.pace_pt)])} />
            </Panel>
          </Section>
          <Section title={t("monthHistory")}>
            <Panel className="grid gap-2">
              <History rows={data.history} />
              <p className="text-xs text-muted">{t("budgetMark")}: <span aria-hidden="true">▬</span></p>
              <Table headers={[t("month"), t("spent"), t("budgetMark"), t("income")]} rows={data.history.map((row) => [monthName(row.month, lang), fmt(row.used_pt), fmt(row.budget_pt), fmt(row.income_pt)])} />
            </Panel>
          </Section>
          {data.categories.length > 0 && (
            <Section title={t("categories")}>
              <Panel>
                <RankedBars rows={data.categories} labelOf={(row) => row.category} limitOf={(row) => row.limit_pt} />
              </Panel>
            </Section>
          )}
          {data.top_notes.length > 0 && (
            <Section title={t("topNotes")}>
              <Panel>
                <RankedBars
                  rows={data.top_notes}
                  labelOf={(row) => row.note}
                  extra={(row) =>
                    row.count > 1 ? (
                      <span className="text-muted">
                        {" "}
                        ({row.count} {t("times")})
                      </span>
                    ) : null
                  }
                />
              </Panel>
            </Section>
          )}
          <Section title={t("netWorth")}>
            <Panel className="grid gap-3">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
                {[
                  ["total", data.money.total_pt],
                  ["cash", data.money.cash_pt],
                  ["invested", data.money.investments_pt],
                  ["peopleNet", data.money.people_pt],
                ].map(([key, pt]) => (
                  <div key={key} className="grid">
                    <span className="text-muted">{t(key)}</span>
                    <Money pt={pt} className="font-semibold" />
                  </div>
                ))}
              </div>
              <NetWorth rows={data.net_worth} />
              <Table headers={[t("month"), t("total"), t("cash"), t("invested"), t("peopleNet")]} rows={data.net_worth.map((row) => [monthName(row.month, lang), fmt(row.total_pt), fmt(row.cash_pt), fmt(row.investments_pt), fmt(row.people_pt)])} />
            </Panel>
          </Section>
        </>
      )}
    </div>
  );
}
