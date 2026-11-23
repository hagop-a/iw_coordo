import { ScheduleView } from "@/components/schedule/ScheduleView";

export const metadata = { title: "Schedule · Coordo" };

export default async function SchedulePage({
  searchParams,
}: {
  searchParams: Promise<{ activity?: string }>;
}) {
  const { activity } = await searchParams;
  return <ScheduleView key={activity ?? "all"} initialActivity={activity} />;
}
