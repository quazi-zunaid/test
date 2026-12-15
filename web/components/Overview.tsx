"use client";
import Link from "next/link";
import { useState } from "react";
import {
  ArrowRight,
  Boxes,
  CalendarDays,
  CircleDollarSign,
  PackagePlus,
  ShieldAlert,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import type { S } from "../lib/contracts";
import { useApi } from "../lib/api";
import { riskOrder, type Data, useDetail } from "../lib/data";
import { useSpace } from "./Shell";
import {
  Badge,
  Button,
  date,
  Empty,
  Head,
  Info,
  Issue,
  Metric,
  money,
  num,
  Panel,
  stamp,
} from "./ui";
import { Demand, RiskChart, Series } from "./Charts";
import { Drawer, Product } from "./Evidence";
import { Changes } from "./Schedule";
import { Operations } from "./Operations";
import { Table } from "./Table";
export function Overview({ data: d }: { data: Data }) {
  const { url, base, fixture, id } = useSpace(),
    [sku, open] = useState("");
  const recent = useApi<S["Page_RunSummary_"]>(url + "/runs?limit=3");
  const run = useApi<S["Run"]>(
    url + "/runs/" + encodeURIComponent(d.run || ""),
    !!d.run,
  );
  const sorted = [...d.rows].sort(
    (a, b) =>
      riskOrder.indexOf(a.risk) - riskOrder.indexOf(b.risk) ||
      (b.restockQty || 0) - (a.restockQty || 0),
  );
  const [focus, select] = useState("");
  const r = sorted.find((r) => r.sku === focus) || sorted[0],
    detail = useDetail(r?.sku, d.run);
  const dash = d.dash,
    k = dash?.kpis,
    i = d.integration;
  const replay = fixture && id !== "demo-commerce";
  return (
    <>
      <Head
        title="Inventory overview"
        subtitle={
          <span className="row">
            <Badge value={dash?.sourceMode} />
            <span>
              {dash?.asOf ? "As of " + date(dash.asOf) : "Awaiting analysis"}
            </span>
            {i && <span>· Integration {i.status}</span>}
          </span>
        }
      >
        <Operations />
      </Head>
      {dash?.stale && (
        <div className="issue">
          Partial or stale data. Check analysis history for warnings.
        </div>
      )}
      {d.report?.calculationMode === "computed" && (
        <p className="note">
          Computed on {d.report.commerceMode} commerce /{" "}
          {d.report.discoveryMode === "fixture" ? "offline" : "live"} events /{" "}
          {d.report.modelVersion}. {num(dash?.coverage.orders)} orders,{" "}
          {num(k?.forecastedSkus)} forecasted SKUs. Synced {date(i?.lastSyncAt)}
          .{" "}
          {!!k?.unknownExposures && (
            <>
              Gross exposure excludes {k.unknownExposures} unavailable values.
            </>
          )}
        </p>
      )}
      {run.data && (
        <p className="fine">
          Trigger {run.data.trigger} / {run.data.status} / Mapping{" "}
          {run.data.mappingMode === "fixture"
            ? "offline"
            : (run.data.mappingMode ?? "unavailable")}{" "}
          / Summary {run.data.summaryProvider ?? "unavailable"}
        </p>
      )}
      {d.report && <Changes report={d.report} />}
      <div className="metrics">
        <Metric
          title="Total products"
          icon={<Boxes />}
          value={num(dash?.coverage.products)}
        />
        <Metric
          title="Upcoming events"
          icon={<CalendarDays />}
          value={num(k?.upcomingEvents)}
          tone="blue"
        />
        <Metric
          title="Products at risk"
          icon={<ShieldAlert />}
          tone="red"
          value={num(k?.atRiskSkus)}
        />
        <Metric
          title="Estimated gross exposure"
          icon={<CircleDollarSign />}
          tone="orange"
          value={money(k?.revenueAtRisk, k?.currency)}
          help="Potential gross sales affected by shortages. This is not a guaranteed loss."
        />
      </div>
      <section className="insight">
        <i>
          <Sparkles />
        </i>
        <div>
          <div className="row">
            <h2>Intelligence brief</h2>
            <Badge
              value={
                replay
                  ? "Fixture replay"
                  : d.report?.mockAnalytics
                    ? "Mock analytics"
                    : (d.report?.calculationMode ?? dash?.sourceMode)
              }
            />
          </div>
          <p>{d.report?.summary?.actions[0]?.reason || dash?.summary}</p>
        </div>
        {d.run && (
          <Button variant="outline" asChild>
            <Link href={base + "/runs/" + encodeURIComponent(d.run)}>
              View execution
              <ArrowRight />
            </Link>
          </Button>
        )}
      </section>
      <div className="wide-grid">
        <Panel
          title="Demand & inventory"
          action={
            r && (
              <select
                className="mini"
                aria-label="Chart product"
                value={r.sku}
                onChange={(e) => select(e.target.value)}
              >
                {sorted.map((x) => (
                  <option key={x.sku}>{x.sku}</option>
                ))}
              </select>
            )
          }
        >
          {r ? (
            <>
              <p className="fine">
                {r.productName} · Demand window units ·{" "}
                {r.evidence.uplift != null
                  ? r.evidence.uplift + "× uplift"
                  : "Uplift unavailable"}
              </p>
              <Demand row={r} />
            </>
          ) : (
            <Empty>Run an analysis to compare demand and stock.</Empty>
          )}
        </Panel>
        <Panel title="Inventory risk">
          <RiskChart rows={d.rows} />
          <div className="statline">
            <span>
              <TriangleAlert />
              Critical shortages
            </span>
            <strong>
              {k
                ? (k.criticalShortages ??
                  d.rows.filter(
                    (x) => x.risk === "critical" && (x.shortageQty ?? 0) > 0,
                  ).length)
                : "—"}
            </strong>
          </div>
          <div className="statline">
            <span>
              <PackagePlus />
              Recommended units
            </span>
            <strong>{num(k?.recommendedUnits)}</strong>
          </div>
        </Panel>
      </div>
      <Panel
        title="Restock priorities"
        className="priorities"
        action={
          <Link href={base + "/recommendations"}>All recommendations →</Link>
        }
      >
        <Table
          rows={sorted.slice(0, 5)}
          rowKey={(r) => r.id}
          columns={[
            ["Product", (r) => <Product r={r} onClick={() => open(r.sku)} />],
            ["Risk", (r) => <Badge value={r.risk} />],
            ["Available", (r) => num(r.availableQty)],
            ["Forecast", (r) => num(r.forecastQty)],
            ["Restock", (r) => <strong>{num(r.restockQty)}</strong>],
            ["Order by", (r) => date(r.orderBy)],
            [
              "Evidence",
              (r) => (
                <button className="link" onClick={() => open(r.sku)}>
                  View details →
                </button>
              ),
            ],
          ]}
        />
      </Panel>
      <div className="grid2">
        <Panel
          title="Upcoming events"
          action={<Link href={base + "/events"}>View all →</Link>}
        >
          {d.events.map((e) => (
            <div className="statline" key={e.id}>
              <span>
                <CalendarDays />
                {e.name}
              </span>
              <strong>{date(e.startDate)}</strong>
            </div>
          ))}
          {!d.events.length && <Empty>No events for this window.</Empty>}
        </Panel>
        <Panel
          title="Recent activity"
          action={<Link href={base + "/runs"}>Analysis history →</Link>}
        >
          <Issue error={recent.error || run.error} />
          <Info
            rows={[
              ["Last synchronization", stamp(i?.lastSyncAt)],
              ["Latest analysis end", stamp(run.data?.endedAt)],
            ]}
          />
          {recent.data?.items.map((x) => (
            <Link
              key={x.runId}
              href={base + "/runs/" + x.runId}
              className="statline"
            >
              <span title={x.runId}>
                {date(x.asOf)} · {x.trigger} · {x.runId.slice(-6)}
              </span>
              <Badge value={x.status} />
            </Link>
          ))}
        </Panel>
      </div>
      {r && (
        <Panel
          title="Historical sales & forecast"
          action={<Link href={base + "/forecasts"}>Explore forecasts →</Link>}
        >
          <Issue error={detail.error} />
          {detail.data && <Series detail={detail.data} />}
        </Panel>
      )}
      {sku && <Drawer sku={sku} close={() => open("")} data={d} />}
    </>
  );
}
