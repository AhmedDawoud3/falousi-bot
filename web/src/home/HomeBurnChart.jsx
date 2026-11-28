import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AXIS_PROPS, ChartTooltipBox, GRID_PROPS } from "../charts/ChartWidgets.jsx";
import { compactEgp } from "../ui/money.js";

function endPointLabel(text, targetIndex, color) {
  return (props) => {
    const { x, y, index, value } = props || {};
    if (index !== targetIndex || value == null || x == null || y == null) return null;
    return (
      <text x={x + 6} y={y + 3} fill={color} fontSize={10} fontWeight={500}>
        {text}
      </text>
    );
  };
}

export function HomeBurnChart({ burnSeries, todayKey, todayIdx, futureDays, isEmptyPool, t }) {
  return (
    <div className="h-[220px] w-full" dir="ltr">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={burnSeries} margin={{ top: 18, right: 92, left: 4, bottom: 0 }}>
          <CartesianGrid {...GRID_PROPS} />
          <XAxis dataKey="day" {...AXIS_PROPS} minTickGap={16} />
          <YAxis
            {...AXIS_PROPS}
            tickFormatter={(v) => compactEgp(v * 100)}
            width={58}
          />
          <Tooltip
            content={
              <ChartTooltipBox
                formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
              />
            }
          />
          {todayKey && (
            <ReferenceLine
              x={todayKey}
              stroke="var(--faint)"
              strokeDasharray="3 3"
              label={{ value: t.todayMarker, position: "top", fill: "var(--muted)", fontSize: 10 }}
            />
          )}
          {!isEmptyPool && (
            <Line
              type="linear"
              dataKey="pacePast"
              name={t.budgetPaceLine}
              stroke="var(--muted)"
              strokeDasharray="4 4"
              strokeWidth={1.6}
              dot={false}
              connectNulls={false}
              label={
                futureDays.length === 0
                  ? endPointLabel(t.budgetPaceLine, burnSeries.length - 1, "var(--muted)")
                  : false
              }
            />
          )}
          {!isEmptyPool && futureDays.length > 0 && (
            <Line
              type="linear"
              dataKey="paceFuture"
              name={t.budgetPaceLine}
              stroke="var(--faint)"
              strokeOpacity={0.45}
              strokeDasharray="3 4"
              strokeWidth={1.3}
              dot={false}
              connectNulls={false}
              label={endPointLabel(t.budgetPaceLine, burnSeries.length - 1, "var(--faint)")}
            />
          )}
          <Line
            type="linear"
            dataKey="actual"
            name={t.actualCumulative}
            stroke="var(--chart-1)"
            strokeWidth={2.2}
            dot={false}
            connectNulls={false}
            activeDot={{ r: 4, fill: "var(--chart-1)" }}
            label={endPointLabel(t.actualLabel, Math.max(0, todayIdx), "var(--chart-1)")}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export default HomeBurnChart;
