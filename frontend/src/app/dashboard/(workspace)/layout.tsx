import DashboardGuard from "../guard";

export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return <DashboardGuard>{children}</DashboardGuard>;
}
