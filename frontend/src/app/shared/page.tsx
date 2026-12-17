import type { Metadata } from "next";
import SharedDocument from "./shared-document";

export const metadata: Metadata = { title: "Shared knowledge", robots: { index: false, follow: false }, referrer: "no-referrer" };

export default function SharedPage() {
  return <SharedDocument />;
}
