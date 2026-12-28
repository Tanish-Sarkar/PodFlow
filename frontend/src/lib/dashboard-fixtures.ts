/** Illustrative integration statuses shown in the dashboard. */

export type IntegrationStatus = "connected" | "not_connected" | "coming_soon";

export interface MockIntegration {
  id: string;
  name: string;
  description: string;
  status: IntegrationStatus;
}

export const MOCK_INTEGRATIONS: MockIntegration[] = [
  {
    id: "gmail",
    name: "Gmail",
    description: "Import newsletter digests, research threads, and saved links from your inbox.",
    status: "not_connected",
  },
  {
    id: "notion",
    name: "Notion",
    description: "Pull in pages and databases as source documents.",
    status: "coming_soon",
  },
  {
    id: "drive",
    name: "Google Drive",
    description: "Access PDFs, Docs, and presentations directly.",
    status: "coming_soon",
  },
];
