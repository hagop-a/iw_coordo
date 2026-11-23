import { IssuesView } from "@/components/IssuesView";

export const metadata = { title: "Issues · Coordo" };

export default async function IssuesPage({
  searchParams,
}: {
  searchParams: Promise<{ issue?: string }>;
}) {
  const { issue } = await searchParams;
  return <IssuesView key={issue ?? "all"} initialIssue={issue} />;
}
