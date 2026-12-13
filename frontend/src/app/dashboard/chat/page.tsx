"use client";

import DashboardGuard from "../guard";
import { ChatClient } from "./chat-client";

export default function ChatPage() {
  return (
    <DashboardGuard>
      {(session, displayName) => (
        <ChatClient accessToken={session?.access_token ?? null} displayName={displayName} />
      )}
    </DashboardGuard>
  );
}
