import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Evaluation report",
  robots: { index: false, follow: false },
};

export default function EvaluationPage() {
  return <iframe
    src="/evaluation-report/index.html?embedded=1"
    title="PodFlow evaluation report"
    className="block min-h-[calc(100dvh-3.5rem)] w-full border-0 md:min-h-screen"
  />;
}
