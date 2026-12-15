"use client";
import {
  BarChart,
  Bar,
  LineChart,
  Line,
  CartesianGrid,
  XAxis,
  YAxis,
  ResponsiveContainer,
  Tooltip,
  Legend,
  PieChart,
  Pie,
  Cell,
} from "recharts";
import type { S } from "../lib/contracts";
import { riskOrder } from "../lib/data";
import { Empty, num } from "./ui";
const colors = ["#e44a60", "#ec8530", "#eab632", "#12aa89", "#9ca9bf"];
const ticks = { fontSize: 11, fill: "#71809a" };
export function RiskChart({ rows }: { rows: S["Recommendation"][] }) {
  const groups = riskOrder.map((name, i) => ({
    name,
    count: rows.filter((r) => r.risk === name).length,
    fill: colors[i],
  }));
  if (!rows.length) return <Empty>No risk classifications available.</Empty>;
  return (
    <div className="donut">
      <div>
        <ResponsiveContainer width="100%" height={175}>
          <PieChart>
            <Pie
              data={groups.filter((g) => g.count)}
              dataKey="count"
              nameKey="name"
              cx="50%"
              cy="50%"
              innerRadius={56}
              outerRadius={76}
              startAngle={90}
              endAngle={-270}
              strokeWidth={0}
              isAnimationActive={false}
            />
            <Tooltip />
          </PieChart>
        </ResponsiveContainer>
        <div className="donut-label">
          <strong>{rows.length}</strong>
          <small>SKUs</small>
        </div>
      </div>
      <div>
        {groups
          .filter((g) => g.name !== "unknown" || g.count)
          .map((g) => (
            <div key={g.name} className="between py-2">
              <span className="row capitalize">
                <i style={{ background: g.fill }} />
                {g.name}
              </span>
              <strong>{g.count}</strong>
            </div>
          ))}
      </div>
    </div>
  );
}
export function Demand({ row }: { row: S["Recommendation"] }) {
  const bars = [
    { label: "Available", units: row.availableQty, fill: "#19b39b" },
    { label: "Baseline", units: row.baselineQty, fill: "#a9b8f9" },
    { label: "Forecast", units: row.forecastQty, fill: "#5149df" },
    { label: "Shortage", units: row.shortageQty, fill: "#ef7385" },
    { label: "Restock", units: row.restockQty, fill: "#6885ef" },
  ].filter((b) => b.units != null);
  return bars.length ? (
    <div
      role="group"
      aria-label={bars.map((b) => b.label + " " + num(b.units)).join(", ")}
    >
      <ResponsiveContainer width="100%" height={218}>
        <BarChart
          data={bars}
          margin={{ top: 24, left: -4, right: 8, bottom: 0 }}
        >
          <CartesianGrid
            vertical={false}
            stroke="#e8edf5"
            strokeDasharray="4 4"
          />
          <XAxis
            dataKey="label"
            tick={ticks}
            tickLine={false}
            axisLine={false}
            interval={0}
            tickMargin={9}
          />
          <YAxis tick={ticks} tickLine={false} width={48} axisLine={false} />
          <Tooltip cursor={{ fill: "#f4f5fb" }} />
          <Bar
            dataKey="units"
            name="Units"
            maxBarSize={54}
            radius={[5, 5, 0, 0]}
            isAnimationActive={false}
            label={{ position: "top", fill: "#425272", fontSize: 11 }}
          >
            {bars.map((b) => (
              <Cell key={b.label} fill={b.fill} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  ) : (
    <Empty>No quantities supplied.</Empty>
  );
}
export function Series({ detail }: { detail: S["RecommendationDetail"] }) {
  const data = [
    ...detail.history.map((d) => ({ date: d.date, actual: d.netQty })),
    ...detail.forecast.map((d) => ({ ...d, forecast: d.quantity })),
  ].sort((a, b) => a.date.localeCompare(b.date));
  if (!data.length)
    return (
      <Empty>
        No dated sales or forecast points were returned. Daily, seasonal and
        year-over-year trends are unavailable.
      </Empty>
    );
  return (
    <ResponsiveContainer width="100%" height={260}>
      <LineChart data={data}>
        <CartesianGrid vertical={false} stroke="#e6ebf4" />
        <XAxis dataKey="date" tick={ticks} />
        <YAxis tick={ticks} />
        <Tooltip />
        <Legend />
        <Line
          dot={false}
          isAnimationActive={false}
          dataKey="actual"
          name="Historical sales"
          stroke="#129886"
          strokeWidth={2}
        />
        <Line
          dataKey="lower"
          name="Empirical low"
          stroke="#9da8bb"
          dot={false}
          isAnimationActive={false}
        />
        <Line
          dataKey="upper"
          name="Empirical high"
          stroke="#9da8bb"
          dot={false}
          isAnimationActive={false}
        />
        <Line
          dataKey="baseline"
          name="Baseline"
          stroke="#d97706"
          dot={false}
          isAnimationActive={false}
        />
        <Line
          dot={false}
          isAnimationActive={false}
          dataKey="forecast"
          name="Forecast"
          stroke="#5047de"
          strokeWidth={2}
          strokeDasharray="5 4"
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
