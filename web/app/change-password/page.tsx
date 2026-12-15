import { redirect } from "next/navigation";
import { current, fixtures } from "../../lib/server";
import { Auth } from "../../components/Auth";
export default async function Page() {
  if (!(await current())) redirect("/login");
  return <Auth rotate fixture={fixtures} />;
}
