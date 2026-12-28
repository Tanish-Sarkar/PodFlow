import type { Metadata } from "next";
import DashboardGuard from "../guard";
import ArtifactLibrary from "./artifact-library";

export const metadata: Metadata = {
  title: "Artifacts",
  description: "Browse and manage your saved research artifacts.",
  robots: { index: false, follow: false },
};

export default function ArtifactsPage() {
  return <DashboardGuard><ArtifactLibrary /></DashboardGuard>;
}
