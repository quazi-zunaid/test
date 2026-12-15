"use client";
import Link from "next/link";
import { ExternalLink, Package, ArrowUpRight } from "lucide-react";
import type { S } from "../lib/contracts";
import { type Data, useDetail, runQuery } from "../lib/data";
import { useSpace } from "./Shell";
import {
  Badge,
  Button,
  date,
  Empty,
  Info,
  Issue,
  Loading,
  Modal,
  money,
  num,
  Panel,
} from "./ui";
import { Series } from "./Charts";

export function Source({ url, title }: { url: string | null; title: string }) {
  if (url && URL.canParse(url) && new URL(url).protocol === "https:")
    return (
      <a
        className="row break-all"
        href={url}
        target="_blank"
        rel="noopener noreferrer"
      >
        {title}
        <ExternalLink />
      </a>
    );
  return <span className="muted">{title} · No verified link</span>;
}
export function Sources({ event }: { event: S["Event"] }) {
  return (
    <div className="stack">
      <div className="between">
        <h3>{event.name}</h3>
        <Badge
          value={
            event.sourceMode === "fixture"
              ? "fixture"
              : event.verified
                ? "verified"
                : "tentative"
          }
        />
      </div>
      <p>
        {date(event.startDate)} – {date(event.endDate)} · {event.region}
      </p>
      {event.sources.map((s, i) => (
        <div key={i}>
          <Source url={s.url} title={s.title} />
          <small className="block mt-1">Retrieved {date(s.retrievedAt)}</small>
        </div>
      ))}
      <h3>Historical occurrences</h3>
      {event.historicalOccurrences.map((d, i) => (
        <div key={i}>
          <Source
            url={d.sourceUrl}
            title={date(d.startDate) + " – " + date(d.endDate)}
          />
        </div>
      ))}
      {!event.historicalOccurrences.length && <p>No prior dates supplied.</p>}
    </div>
  );
}
export function Product({
  r,
  onClick,
}: {
  r: S["Recommendation"];
  onClick: () => void;
}) {
  return (
    <button className="company text-left" onClick={onClick}>
      <i className="tile">
        <Package />
      </i>
      <span>
        {r.productName}
        <small>{r.sku}</small>
      </span>
    </button>
  );
}
export function Assumptions({ r }: { r: S["Recommendation"] }) {
  const e = r.evidence;
  return (
    <>
      <Info
        rows={[
          ["Baseline daily rate", num(e.baselineDailyRate)],
          ["Window", e.windowDays == null ? null : e.windowDays + " days"],
          ["Demand uplift", e.uplift == null ? null : e.uplift + "×"],
          ["Usable occurrences", num(e.usableOccurrences)],
          [
            "Coverage",
            e.coverageDays == null ? null : e.coverageDays + " days",
          ],
          ["Confidence", r.confidence],
        ]}
      />
      <h3 className="mt-4">Assumptions and limits</h3>
      <ul className="list-disc ml-5 mt-2 muted">
        {e.assumptions.map((a) => (
          <li key={a}>{a}</li>
        ))}
      </ul>
      {e.sourceMode === "fixture" && (
        <p className="note mt-4">
          Simulated evidence. These figures do not establish actual seasonal
          demand.
        </p>
      )}
    </>
  );
}
export function Drawer({
  sku,
  data,
  close,
}: {
  sku: string;
  data: Data;
  close: () => void;
}) {
  const q = useDetail(sku, data.run),
    r = q.data?.recommendation,
    { base } = useSpace();
  return (
    <Modal title="Recommendation evidence" drawer open={!!sku} close={close}>
      {q.error ? (
        <Issue error={q.error} retry={q.refetch} />
      ) : !r || !q.data ? (
        <Loading />
      ) : (
        <div className="stack">
          <div className="between">
            <div>
              <h2>{r.productName}</h2>
              <small>{sku}</small>
            </div>
            <Badge value={r.risk} />
          </div>
          <div className="note">
            <h3>
              {r.restockQty == null
                ? "Restock amount unavailable"
                : "Restock " + num(r.restockQty) + " units"}
              {r.orderBy ? " by " + date(r.orderBy) : ""}
            </h3>
            {r.explanation}
          </div>
          <Panel title="Demand and stock position">
            <Info
              rows={[
                ["Baseline demand", num(r.baselineQty)],
                ["Forecast demand", num(r.forecastQty)],
                ["Pre-window demand", num(r.preWindowDemand)],
                ["Available", num(r.availableQty)],
                ["Eligible incoming", num(r.eligibleIncoming)],
                ["Projected shortage", num(r.shortageQty)],
                ["Safety stock", num(r.safetyStockQty)],
                ["Recommended restock", num(r.restockQty)],
                [
                  "Potential gross sales at risk",
                  money(r.revenueAtRisk, r.currency),
                ],
              ]}
            />
            <p className="fine">
              Advisory only. No purchase order will be created.
            </p>
          </Panel>
          <Panel title="Forecast evidence">
            <Assumptions r={r} />
          </Panel>
          <Panel title="Sales and demand">
            <Series detail={q.data} />
          </Panel>
          {data.events
            .filter((e) => r.eventIds.includes(e.id))
            .map((e) => (
              <Panel key={e.id}>
                <Sources event={e} />
              </Panel>
            ))}
          <Button asChild variant="outline">
            <Link href={base + "/assistant" + runQuery(r.runId)}>
              Ask about this run
              <ArrowUpRight />
            </Link>
          </Button>
        </div>
      )}
    </Modal>
  );
}
export function EventDetail({
  event,
  data,
  close,
}: {
  event?: S["Event"];
  data: Data;
  close: () => void;
}) {
  const { base } = useSpace();
  if (!event) return null;
  const links =
    data.report?.mappings?.filter((m) => m.eventId === event.id) || [];
  const matched = data.rows.filter((r) => r.eventIds.includes(event.id));
  return (
    <Modal title="Event evidence" open close={close} drawer>
      <div className="stack">
        <Sources event={event} />
        <h3>Mapped products</h3>
        {links.map((m) => (
          <div className="note" key={m.sku}>
            <strong>
              {m.sku} · {m.relevance} relevance · {m.evidenceStatus}
            </strong>
            <p>{m.reason}</p>
          </div>
        ))}
        {matched.map((r) => (
          <Panel key={r.id} title={r.productName}>
            <Assumptions r={r} />
            <Link
              className="row mt-4"
              href={
                base +
                "/recommendations?sku=" +
                encodeURIComponent(r.sku) +
                "&runId=" +
                encodeURIComponent(r.runId)
              }
            >
              View recommendation <ArrowUpRight />
            </Link>
          </Panel>
        ))}
        {!links.length && !matched.length && (
          <Empty>No product associations reported.</Empty>
        )}
      </div>
    </Modal>
  );
}
