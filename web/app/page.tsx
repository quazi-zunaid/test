"use client";

import { useEffect, useState } from "react";
import ClientSwitcher from "../components/ClientSwitcher";
import { bootstrap, clientStatus } from "../lib/api";

function Snapshot({ id }: { id: string }) {
  const [data, setData] = useState<Awaited<ReturnType<typeof clientStatus>>>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    clientStatus(id, controller.signal)
      .then(result => { if (!controller.signal.aborted) setData(result); })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [id]);

  if (failed) return <p role="alert">Unable to load client status.</p>;
  if (!data) return <p>Loading client…</p>;
  const [integration, dashboard] = data;
  const replay = dashboard.sourceMode === "fixture";
  return <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
    <div className={replay ? "bg-teal-900 px-7 py-4 text-white" : "bg-amber-100 px-7 py-4"}>
      {replay ? "Fixture replay · Simulated data" : "Live mode · No connection"}
    </div>
    <div className="p-7">
      <p className="mb-8 text-sm">Integration · {integration.status.replaceAll("_", " ")}</p>
      {dashboard.kpis ? <>
        <h2 className="text-lg">Recommended restock</h2>
        <p className="my-2 text-5xl font-semibold tracking-tight">
          {dashboard.kpis.recommendedUnits?.toLocaleString("en-US") ?? "Unknown"}
          <span className="ml-2 text-xl font-normal">units</span>
        </p>
        <p className="text-sm text-slate-600">Simulation date · {dashboard.asOf}</p>
      </> : <p>{dashboard.summary}</p>}
    </div>
  </section>;
}

export default function Home() {
  const [data, setData] = useState<Awaited<ReturnType<typeof bootstrap>>>();
  const [id, setId] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    bootstrap(controller.signal).then(result => {
      if (controller.signal.aborted) return;
      setData(result);
      setId(result[1].items[0]?.id ?? "");
    }).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, []);

  return <main className="mx-auto max-w-3xl px-5 py-14" aria-live="polite">
    <header className="mb-8 flex flex-wrap items-center justify-between gap-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">StockSense AI</h1>
        {data && <p className="mt-2 text-sm text-teal-800">API {data[0].status} · Database {data[0].database}</p>}
      </div>
      {data && id && <ClientSwitcher clients={data[1].items} selected={id} onChange={setId} />}
    </header>
    {failed ? <p role="alert">Unable to reach the API.</p> : !data ? <p>Connecting…</p> :
      id ? <Snapshot key={id} id={id} /> : <p>No clients available.</p>}
  </main>;
}
