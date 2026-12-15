"use client";
import { useState } from "react";
import {
  CalendarDays,
  Download,
  ExternalLink,
  PackageSearch,
} from "lucide-react";
import type { S } from "../lib/contracts";
import { days, type Data, useData, useDetail, riskOrder } from "../lib/data";
import {
  Badge,
  Button,
  date,
  Empty,
  Head,
  Issue,
  Loading,
  money,
  num,
  Panel,
} from "./ui";
import { Table, Filter, SearchBox } from "./Table";
import {
  Method,
  Assumptions,
  Drawer,
  EventDetail,
  Product,
  Source,
} from "./Evidence";
import { Demand, Series } from "./Charts";
import { Operations } from "./Operations";
import { Overview } from "./Overview";
type Row = S["Recommendation"];
function Events({ d }: { d: Data }) {
  const [region, setRegion] = useState(""),
    [category, set] = useState(""),
    [from, start] = useState(""),
    [to, end] = useState(""),
    [relevance, filter] = useState(""),
    [active, open] = useState<S["Event"]>();
  const events = d.events.filter(
    (e) =>
      (!region || e.region === region) &&
      (!category || e.type === category) &&
      (!from || (!!e.startDate && e.startDate >= from)) &&
      (!to || (!!e.startDate && e.startDate <= to)) &&
      (!relevance ||
        d.report?.mappings?.some(
          (m) => m.eventId === e.id && m.relevance === relevance,
        )),
  );
  return (
    <>
      <Head
        title="Upcoming events"
        subtitle="Regional dates, product relevance and demand evidence."
      >
        <Operations />
      </Head>
      <Panel>
        <div className="row filters">
          <Filter
            label="All regions"
            value={region}
            set={setRegion}
            options={d.events.map((e) => e.region)}
          />
          <Filter
            label="All categories"
            value={category}
            set={set}
            options={d.events.map((e) => e.type)}
          />
          <Filter
            label="All relevance"
            value={relevance}
            set={filter}
            options={["high", "medium", "low"]}
          />
          <label className="row">
            From
            <input
              type="date"
              value={from}
              onChange={(e) => start(e.target.value)}
            />
          </label>
          <label className="row">
            To
            <input
              type="date"
              value={to}
              onChange={(e) => end(e.target.value)}
            />
          </label>
        </div>
        {!events.length && <Empty>No matching events in this run.</Empty>}
        {events.map((e) => {
          const rows = d.rows.filter((r) => r.eventIds.includes(e.id)),
            remaining = days(e.startDate, d.dash?.asOf);
          const mapped =
            d.report?.mappings?.filter((m) => m.eventId === e.id) || [];
          return (
            <article key={e.id} className="event">
              <div className="between">
                <div className="row">
                  <i className="tile">
                    <CalendarDays />
                  </i>
                  <div>
                    <h2>{e.name}</h2>
                    <small>
                      {e.region} · {e.type} · {date(e.startDate)} –{" "}
                      {date(e.endDate)}
                    </small>
                  </div>
                </div>
                <div className="row">
                  <Badge value={e.sourceMode} />
                  <Badge value={e.verified ? "verified" : "unverified"} />
                  {remaining != null && (
                    <small>
                      {remaining < 0
                        ? "Started"
                        : remaining + " days from analysis"}
                    </small>
                  )}
                </div>
              </div>
              <p>
                {mapped.length
                  ? mapped
                      .map((m) => m.sku + " · " + m.relevance + " relevance")
                      .join(", ")
                  : "Mapping evidence unavailable"}{" "}
                · {e.historicalOccurrences.length} historical{" "}
                {e.historicalOccurrences.length === 1 ? "record" : "records"}
              </p>
              {rows.map((r) => (
                <div key={r.id} className="row">
                  <strong>
                    {r.productName} / {r.sku}
                  </strong>
                  {d.report?.associations?.[r.sku]
                    ?.filter((a) => a.eventId === e.id)
                    .map((a) => (
                      <span key={a.eventId}>
                        {a.status} / median observed ratio {num(a.median)}
                      </span>
                    ))}
                  <span>
                    {r.evidence.uplift != null
                      ? r.evidence.uplift + "× uplift"
                      : "Uplift unavailable"}
                  </span>
                  <Badge value={r.confidence + " confidence"} />
                </div>
              ))}
              <div className="between">
                <div>
                  {e.sources.map((s, i) => (
                    <Source key={i} url={s.url} title={s.title} />
                  ))}
                </div>
                <Button variant="outline" onClick={() => open(e)}>
                  View evidence
                  <ExternalLink />
                </Button>
              </div>
            </article>
          );
        })}
      </Panel>
      <EventDetail event={active} data={d} close={() => open(undefined)} />
    </>
  );
}
function Forecasts({ d }: { d: Data }) {
  const [query, set] = useState(""),
    [sku, select] = useState("");
  const options = d.products.filter((p) =>
    (p.name + " " + p.sku).toLowerCase().includes(query.toLowerCase()),
  );
  const code = options.find((p) => p.sku === sku)?.sku || options[0]?.sku;
  const row = d.rows.find((x) => x.sku === code),
    detail = useDetail(row?.sku, d.run);
  return (
    <>
      <Head
        title="Demand forecasts"
        subtitle="Explore the sales history and forecast evidence for a product."
      >
        <Operations />
      </Head>
      <Panel>
        <div className="row">
          <SearchBox
            value={query}
            set={set}
            placeholder="Search product or SKU"
          />
          <select
            aria-label="Forecast product"
            value={code || ""}
            onChange={(e) => select(e.target.value)}
          >
            {options.map((o) => (
              <option key={o.sku} value={o.sku}>
                {o.name} · {o.sku}
              </option>
            ))}
          </select>
        </div>
      </Panel>
      {!row ? (
        <Empty>No forecast available for this selection.</Empty>
      ) : (
        <>
          <div className="wide-grid">
            <div className="stack">
              <Panel
                title="Observed sales vs. forecast"
                action={<Badge value={row.confidence + " confidence"} />}
              >
                <Issue error={detail.error} />
                {detail.data ? (
                  <Series detail={detail.data} />
                ) : detail.isPending ? (
                  <Loading />
                ) : null}
              </Panel>
              <Panel title="Demand window / units">
                <Demand row={row} />
              </Panel>
            </div>
            <Panel title="Forecast methodology">
              <p>{row.explanation}</p>
              {detail.data && <Method detail={detail.data} />}
              <Assumptions r={row} />
            </Panel>
          </div>
          <Panel title="Historical event windows">
            {d.events
              .filter((e) => row.eventIds.includes(e.id))
              .flatMap((e) =>
                e.historicalOccurrences.map((h) => (
                  <div className="statline" key={e.id + h.startDate}>
                    <strong>{e.name}</strong>
                    <Source
                      url={h.sourceUrl}
                      title={date(h.startDate) + " – " + date(h.endDate)}
                    />
                  </div>
                )),
              )}
            <p className="fine">
              Historical associations alone cannot establish causation.
            </p>
          </Panel>
        </>
      )}
    </>
  );
}
function csv(rows: Row[]) {
  const keys = [
    "sku",
    "productName",
    "risk",
    "availableQty",
    "eligibleIncoming",
    "forecastQty",
    "shortageQty",
    "safetyStockQty",
    "restockQty",
    "orderBy",
    "revenueAtRisk",
    "currency",
    "confidence",
  ] as const;
  const text = [
    keys.join(","),
    ...rows.map((r) =>
      keys
        .map((k) => {
          const raw = String(r[k] ?? "");
          return (
            '"' +
            (/^[\s]*[=+@-]/.test(raw) ? "'" : "") +
            raw.replaceAll('"', '""') +
            '"'
          );
        })
        .join(","),
    ),
  ].join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  a.download = "stocksense-recommendations.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function Risks({
  d,
  inventory,
  initial,
}: {
  d: Data;
  inventory: boolean;
  initial?: string;
}) {
  const [sku, open] = useState(initial || ""),
    [search, set] = useState(""),
    [risk, filter] = useState(""),
    [category, group] = useState(""),
    [event, pick] = useState(""),
    [urgent, deadline] = useState("");
  const rows = d.rows.filter((r) => {
    const n = days(r.orderBy, d.dash?.asOf);
    return (
      (r.sku + " " + r.productName)
        .toLowerCase()
        .includes(search.toLowerCase()) &&
      (!risk || r.risk === risk) &&
      (!category ||
        d.products.some((p) => p.sku === r.sku && p.category === category)) &&
      (!event || r.eventIds.includes(event)) &&
      (!urgent ||
        (n != null && (urgent === "Overdue" ? n < 0 : n >= 0 && n <= 7)))
    );
  });
  function lead(r: Row) {
    const items = d.stock.filter((i) => i.sku === r.sku && i.leadDays != null);
    return (
      items.map((i) => i.leadDays + " days · " + i.leadTimeSource).join(", ") ||
      "Unavailable"
    );
  }
  return (
    <>
      <Head
        title={inventory ? "Inventory intelligence" : "Recommendations"}
        subtitle="Procurement guidance is advisory. No orders are placed."
      >
        <Button
          variant="outline"
          disabled={!rows.length}
          onClick={() => csv(rows)}
        >
          <Download />
          Export CSV
        </Button>
      </Head>
      <Panel
        title={inventory ? "Inventory risks" : "Restock priorities"}
        action={<Badge value={d.dash?.sourceMode} />}
      >
        <div className="row filters">
          <SearchBox
            value={search}
            set={set}
            placeholder="Search product or SKU"
          />
          <Filter
            label="All risks"
            value={risk}
            set={filter}
            options={riskOrder}
          />
          <Filter
            label="All categories"
            value={category}
            set={group}
            options={d.products.map((p) => p.category)}
          />
          <select
            aria-label="Event filter"
            value={event}
            onChange={(e) => pick(e.target.value)}
          >
            <option value="">All events</option>
            {d.events.map((e) => (
              <option key={e.id} value={e.id}>
                {e.name}
              </option>
            ))}
          </select>
          <Filter
            label="All deadlines"
            value={urgent}
            set={deadline}
            options={["Overdue", "Due within 7 days"]}
          />
        </div>
        <Table
          rows={rows}
          rowKey={(r) => r.id}
          columns={[
            [
              "Product / SKU",
              (r) => <Product r={r} onClick={() => open(r.sku)} />,
              (r) => r.productName,
            ],
            [
              "Risk",
              (r) => <Badge value={r.risk} />,
              (r) => riskOrder.indexOf(r.risk),
            ],
            [
              "Restock",
              (r) => <strong>{num(r.restockQty)}</strong>,
              (r) => r.restockQty,
            ],
            ["Order by", (r) => date(r.orderBy), (r) => r.orderBy],
            ["Available", (r) => num(r.availableQty), (r) => r.availableQty],
            [
              "Incoming",
              (r) => num(r.eligibleIncoming),
              (r) => r.eligibleIncoming,
            ],
            ["Forecast", (r) => num(r.forecastQty), (r) => r.forecastQty],
            ["Shortage", (r) => num(r.shortageQty), (r) => r.shortageQty],
            [
              "Safety stock",
              (r) => num(r.safetyStockQty),
              (r) => r.safetyStockQty,
            ],
            ["Current lead time", lead],
            [
              "Sales at risk",
              (r) => money(r.revenueAtRisk, r.currency),
              (r) => r.revenueAtRisk,
            ],
            ["Confidence", (r) => <Badge value={r.confidence} />],
            [
              "Events",
              (r) =>
                d.events
                  .filter((e) => r.eventIds.includes(e.id))
                  .map((e) => e.name)
                  .join(", ") || "—",
            ],
            [
              "Evidence",
              (r) => (
                <button className="link" onClick={() => open(r.sku)}>
                  View details
                </button>
              ),
            ],
          ]}
        />
        <p className="fine mt-4">
          Select a product to inspect evidence. Incoming includes eligible
          shipments only. Deadlines are relative to the analysis date.
        </p>
      </Panel>
      {inventory && (
        <Panel title="Location stock" action={<PackageSearch />}>
          <Table
            rows={d.stock.filter((r) =>
              r.sku.toLowerCase().includes(search.toLowerCase()),
            )}
            rowKey={(r) => r.sku + r.locationId}
            columns={[
              ["SKU", (r) => r.sku, (r) => r.sku],
              ["Location", (r) => r.locationId],
              ["On hand", (r) => num(r.onHandQty)],
              ["Reserved", (r) => num(r.reservedQty)],
              ["Available", (r) => num(r.availableQty), (r) => r.availableQty],
              ["Incoming", (r) => num(r.incomingQty)],
              ["ETA", (r) => date(r.incomingEta)],
              ["Observed", (r) => date(r.observedAt)],
            ]}
          />
        </Panel>
      )}
      {sku && <Drawer sku={sku} data={d} close={() => open("")} />}
    </>
  );
}
export function Intelligence({
  page,
  sku,
  run,
}: {
  page: string;
  sku?: string;
  run?: string;
}) {
  const d = useData(run);
  if (d.error) return <Issue error={d.error} retry={d.retry} />;
  if (d.loading) return <Loading />;
  return page === "dashboard" ? (
    <Overview data={d} />
  ) : page === "events" ? (
    <Events d={d} />
  ) : page === "forecasts" ? (
    <Forecasts d={d} />
  ) : (
    <Risks d={d} initial={sku} inventory={page === "inventory"} />
  );
}
