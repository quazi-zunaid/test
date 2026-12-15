import { Auth } from "../../../components/Auth";
import { fixtures, current } from "../../../lib/server";
import { destination } from "../../../lib/contracts";
import { redirect } from "next/navigation";
export default async function Login({
  searchParams,
}: {
  searchParams: Promise<{ expired?: string }>;
}) {
  const user = await current();
  if (user) redirect(destination(user));
  return (
    <Auth admin expired={!!(await searchParams).expired} fixture={fixtures} />
  );
}
