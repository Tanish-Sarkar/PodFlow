"use client";

import { DashboardOverview } from "@/components/dashboard/overview";
import { useWorkspaceSession } from "../guard";

export default function WorkspaceHome() {
  const { accessToken } = useWorkspaceSession();
  return <DashboardOverview accessToken={accessToken} />;
}
