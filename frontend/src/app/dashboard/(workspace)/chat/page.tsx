"use client";

import { useWorkspaceSession } from "../../guard";
import { ChatClient } from "../../chat/chat-client";

export default function ChatPage() {
  return <ChatClient {...useWorkspaceSession()} />;
}
