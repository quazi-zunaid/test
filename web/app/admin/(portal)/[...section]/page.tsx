import { Admin } from "../../../../components/Admin";
import { notFound } from "next/navigation";
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ section: string[] }>;
  searchParams: Promise<{ provision?: string }>;
}) {
  const { section } = await params;
  if (
    !["dashboard", "clients", "integrations", "runs", "settings"].includes(
      section[0],
    ) ||
    section.length > (section[0] === "clients" ? 2 : 1)
  )
    notFound();
  return (
    <Admin parts={section} provision={(await searchParams).provision === "1"} />
  );
}
