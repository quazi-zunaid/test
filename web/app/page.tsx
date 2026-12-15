import { redirect } from "next/navigation";
import { current } from "../lib/server";
import { destination } from "../lib/contracts";
export default async function Root() {
  const u = await current();
  redirect(u ? destination(u) : "/login");
}
