import { Shell } from "../../../components/Shell";
import { guard, fixtures } from "../../../lib/server";
export default async function Layout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ clientId: string }>;
}) {
  const { clientId } = await params;
  return (
    <Shell id={clientId} user={await guard(clientId)} fixture={fixtures}>
      {children}
    </Shell>
  );
}
