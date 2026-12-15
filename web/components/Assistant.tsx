"use client";
import { useState, useRef } from "react";
import Link from "next/link";
import { Send, Sparkles, ArrowUpRight, RotateCcw } from "lucide-react";
import { api, useApi } from "../lib/api";
import type { S } from "../lib/contracts";
import { useSpace } from "./Shell";
import { useData, runQuery } from "../lib/data";
import {
  Badge,
  Button,
  Head,
  Issue,
  Loading,
  Panel,
  Empty,
  money,
  num,
} from "./ui";
import { Sources } from "./Evidence";

const suggestions = [
  "Which products should I restock next month?",
  "Which upcoming events could affect my inventory?",
  "Why is this product classified as critical?",
  "What is my potential revenue at risk?",
  "Which products experienced seasonal demand growth?",
  "What should I prioritize this week?",
];
type Turn = { question: string; reply?: S["ChatResponse"]; error?: unknown };
export function Assistant({ runId }: { runId?: string }) {
  const { url, base, id, fixture } = useSpace(),
    d = useData(runId),
    [turns, set] = useState<Turn[]>([]),
    [busy, wait] = useState(false),
    [text, edit] = useState("");
  const log = useRef<HTMLDivElement>(null);
  const run = runId || d.run,
    metadata = useApi<S["Run"]>(
      url + "/runs/" + encodeURIComponent(run || ""),
      !!run,
    );
  const replay = fixture && id !== "demo-commerce";
  function scroll() {
    requestAnimationFrame(() => {
      if (log.current) log.current.scrollTop = log.current.scrollHeight;
    });
  }
  async function ask(q: string) {
    const question = q.trim();
    if (!question || busy || !run) return;
    wait(true);
    edit("");
    const transcript = turns.slice(-19);
    set([...transcript, { question }]);
    scroll();
    try {
      const reply = await api<S["ChatResponse"]>(url + "/chat", "POST", {
        question,
        runId: run,
      } satisfies S["ChatRequest"]);
      if (reply.runId !== run) throw Error("Scope mismatch");
      set([...transcript, { question, reply }]);
    } catch (error) {
      set([...transcript, { question, error }]);
    } finally {
      wait(false);
      scroll();
    }
  }
  if (d.error || metadata.error)
    return (
      <Issue
        error={d.error || metadata.error}
        retry={() => {
          d.retry();
          metadata.refetch();
        }}
      />
    );
  if (d.loading) return <Loading />;
  return (
    <>
      <Head
        title="AI assistant"
        subtitle="Explore recommendations using read-only, workspace-scoped tools."
      >
        {run && (
          <Button asChild variant="outline">
            <Link href={base + "/runs/" + encodeURIComponent(run)}>
              View execution
              <ArrowUpRight />
            </Link>
          </Button>
        )}
      </Head>
      {!run ? (
        <Panel>
          <Empty>Complete an analysis first.</Empty>
          <Link href={base + "/dashboard"}>Go to overview →</Link>
        </Panel>
      ) : (
        <div className="wide-grid">
          <Panel className="chat">
            <div className="between">
              <div className="row">
                <i className="tile">
                  <Sparkles />
                </i>
                <strong>StockSense AI</strong>
                <Badge
                  value={
                    replay
                      ? "Fixture replay"
                      : d.report?.mockAnalytics
                        ? "Mock analytics"
                        : (d.report?.calculationMode ??
                          metadata.data?.sourceMode)
                  }
                />
              </div>
              <button className="link" disabled={busy} onClick={() => set([])}>
                Clear chat
              </button>
            </div>
            <div
              className="conversation"
              ref={log}
              role="log"
              aria-label="Conversation"
            >
              {!turns.length && (
                <div className="welcome">
                  <i className="tile">
                    <Sparkles />
                  </i>
                  <h2>What would you like to investigate?</h2>
                  <p>
                    Ask about your latest forecast, stock position or regional
                    events.
                  </p>
                </div>
              )}
              {turns.map(({ question, reply, error }, index) => (
                <div key={index}>
                  <div className="bubble mine">{question}</div>
                  {error ? (
                    <div>
                      <Issue error={error} />
                      <Button
                        variant="outline"
                        disabled={busy}
                        onClick={() => ask(question)}
                      >
                        <RotateCcw />
                        Retry
                      </Button>
                    </div>
                  ) : reply ? (
                    <div className="bubble">
                      <div className="row">
                        <Sparkles />
                        <strong>StockSense AI</strong>
                        <Badge value={reply.sourceMode} />
                      </div>
                      <p className="whitespace-pre-wrap mt-3">{reply.answer}</p>
                      {reply.evidence.map((ref) => (
                        <div
                          className="mt-3 row"
                          key={ref.recommendationId + ref.eventId}
                        >
                          <Link
                            href={
                              base +
                              "/recommendations" +
                              runQuery(reply.runId) +
                              "&sku=" +
                              encodeURIComponent(ref.sku)
                            }
                          >
                            {ref.sku} ↗
                          </Link>
                          {ref.eventId && (
                            <Link
                              href={base + "/events" + runQuery(reply.runId)}
                            >
                              {d.events.find((e) => e.id === ref.eventId)
                                ?.name || ref.eventId}{" "}
                              ↗
                            </Link>
                          )}
                        </div>
                      ))}
                      {reply.toolCalls.length > 0 && (
                        <details className="mt-3">
                          <summary>
                            Tools used ({reply.toolCalls.length})
                          </summary>
                          {reply.toolCalls.map((t, i) => (
                            <div className="statline" key={i}>
                              {t.tool}
                              <Badge value={t.status} />
                              {t.resultCount}{" "}
                              {t.resultCount === 1 ? "result" : "results"} ·{" "}
                              {t.durationMs} ms
                            </div>
                          ))}
                        </details>
                      )}
                    </div>
                  ) : (
                    <p role="status">Checking run evidence…</p>
                  )}
                </div>
              ))}
            </div>
            {!turns.length && (
              <div className="suggestions">
                {suggestions.map((q) => (
                  <button key={q} onClick={() => ask(q)}>
                    {q}
                  </button>
                ))}
              </div>
            )}
            <form
              className="composer"
              onSubmit={(e) => {
                e.preventDefault();
                ask(text);
              }}
            >
              <textarea
                maxLength={2000}
                rows={2}
                aria-label="Question"
                placeholder="Ask about inventory…"
                value={text}
                onChange={(e) => edit(e.target.value)}
                onKeyDown={(e) => {
                  if (
                    e.key === "Enter" &&
                    !e.shiftKey &&
                    !e.nativeEvent.isComposing
                  ) {
                    e.preventDefault();
                    ask(text);
                  }
                }}
              />
              <Button
                aria-label="Send question"
                disabled={!text.trim()}
                busy={busy}
              >
                <Send />
              </Button>
            </form>
            <small>
              {replay
                ? "Development replay returns a fixed sample answer."
                : "Each question uses this run independently. Chat clears when you leave."}{" "}
              Never enter credentials.
            </small>
          </Panel>
          <div className="stack self-start">
            <Panel title="Run evidence">
              {d.rows.slice(0, 5).map((r) => (
                <Link
                  key={r.id}
                  className="block my-3"
                  href={
                    base +
                    "/recommendations" +
                    runQuery(run) +
                    "&sku=" +
                    encodeURIComponent(r.sku)
                  }
                >
                  <div className="between">
                    {r.sku}
                    <Badge value={r.risk} />
                  </div>
                  <p>
                    {num(r.restockQty)} restock units ·{" "}
                    {money(r.revenueAtRisk, r.currency)} at risk
                  </p>
                </Link>
              ))}
              {!d.rows.length && <Empty>No recommendations in this run.</Empty>}
            </Panel>
            {d.events.map((e) => (
              <Panel key={e.id}>
                <Sources event={e} />
              </Panel>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
