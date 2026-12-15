import { cache } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import type { User } from "./contracts";
import { destination } from "./contracts";

export const fixtures = process.env.PORTAL_MODE === "fixtures";
export const upstream =
  process.env.PORTAL_API_URL ||
  (fixtures ? "http://127.0.0.1:4100" : "http://127.0.0.1:8000");
export const current = cache(async function current(): Promise<User | null> {
  const cookie = (await cookies()).toString();
  if (!cookie) return null;
  const response = await fetch(upstream + "/auth/me", {
    headers: { cookie },
    redirect: "error",
    cache: "no-store",
    signal: AbortSignal.timeout(8000),
  });
  if ([401, 403, 404].includes(response.status)) return null;
  if (!response.ok) throw Error("Session service unavailable");
  return response.json();
});
export async function guard(clientId?: string) {
  const user = await current();
  if (!user) redirect(clientId ? "/login" : "/admin/login");
  if (user.mustChangePassword) redirect(destination(user));
  if (
    clientId
      ? !user.memberships.some((m) => m.clientId === clientId)
      : user.platformRole !== "platform_admin"
  )
    redirect("/denied");
  return user;
}
