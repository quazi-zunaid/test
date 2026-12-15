import { Shell } from "../../../components/Shell";
import { guard, fixtures } from "../../../lib/server";
export default async function Layout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <Shell user={await guard()} fixture={fixtures}>
      {children}
    </Shell>
  );
}
