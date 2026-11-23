import { DrawingReview } from "@/components/drawings/DrawingReview";

export const metadata = { title: "Shop drawings · Coordo" };

export default async function DrawingsPage({
  searchParams,
}: {
  searchParams: Promise<{ issue?: string }>;
}) {
  const { issue } = await searchParams;
  return <DrawingReview key={issue ?? "first"} initialIssue={issue} />;
}
