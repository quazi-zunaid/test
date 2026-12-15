import { History, Execution } from "../../../../components/Execution";
import { Assistant } from "../../../../components/Assistant";
import { Setup } from "../../../../components/Setup";
import { Intelligence } from "../../../../components/Intelligence";
import { redirect, notFound } from "next/navigation";
import { cookies } from "next/headers";
import { upstream, guard } from "../../../../lib/server";
type Search = { edit?: string; runId?: string; sku?: string };
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ clientId: string; section: string[] }>;
  searchParams: Promise<Search>;
}) {
  const {
      section: [page, detail, more],
      clientId,
    } = await params,
    query = await searchParams;
  await guard(clientId);
  if (more || (detail && page !== "runs")) notFound();
  if (["onboarding", "integrations", "settings"].includes(page))
    return <Setup page={page} edit={query.edit === "1"} />;
  const res = await fetch(
    upstream + "/clients/" + encodeURIComponent(clientId) + "/integration",
    {
      headers: { cookie: (await cookies()).toString() },
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
      redirect: "error",
    },
  );
  if (res.status === 401) redirect("/login?expired=1");
  if (res.status === 403) redirect("/denied");
  if (!res.ok) throw Error("Integration unavailable");
  if ((await res.json()).status !== "active")
    redirect("/app/" + encodeURIComponent(clientId) + "/onboarding");
  if (page === "runs")
    return detail ? <Execution runId={detail} /> : <History />;
  if (page === "assistant") return <Assistant runId={query.runId} />;
  if (
    ![
      "dashboard",
      "forecasts",
      "events",
      "inventory",
      "recommendations",
    ].includes(page)
  )
    notFound();
  return <Intelligence page={page} sku={query.sku} run={query.runId} />;
}
