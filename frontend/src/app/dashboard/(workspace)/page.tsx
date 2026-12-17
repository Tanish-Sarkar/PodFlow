import type { Metadata } from "next";
import WorkspaceHome from "./workspace-home";

export const metadata: Metadata = {
  title: "Dashboard",
  description: "Your PodFlow knowledge workspace.",
  robots: { index: false, follow: false },
};

export default function DashboardPage() {
  return <WorkspaceHome />;
}
