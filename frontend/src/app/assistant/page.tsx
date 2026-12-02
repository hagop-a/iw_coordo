import { AssistantChat, AssistantStatusBar } from "@/components/assistant/AssistantChat";
import { PageHeader } from "@/components/ui";
import { data } from "@/lib/data";

export const metadata = { title: "Ask Coordo · Coordo" };

const SUGGESTIONS = [
  "What are the most urgent issues, and who needs to act on each?",
  "Which issues hold up critical path activities or milestones?",
  "Summarize the shop drawing discrepancies for the steel fabricator.",
  "Which submittals and orders are holding up work?",
  "What could the engine not check because data was missing?",
];

export default function AssistantPage() {
  return (
    <div className="mx-auto max-w-4xl px-6 py-6">
      <PageHeader
        title="Ask Coordo"
        subtitle={`Questions about the ${data.conflicts.length} issues the rule engine found on ${data.project.name}. Answers explain those findings and cite them; the AI never detects issues or calculates dates itself.`}
      />
      <div className="mb-5">
        <AssistantStatusBar />
      </div>
      <AssistantChat suggestions={SUGGESTIONS} />
    </div>
  );
}
