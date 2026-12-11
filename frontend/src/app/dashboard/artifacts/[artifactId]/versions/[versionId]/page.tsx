import type { Metadata } from "next";
import { Suspense } from "react";
import PrivateDocument from "./private-document";

export const metadata: Metadata = {
  title: "Knowledge document",
  robots: { index: false, follow: false },
};

export default function DocumentPage() {
  return <Suspense fallback={<main className="mx-auto max-w-4xl p-5 sm:p-8"><p role="status">Loading document…</p></main>}>
    <PrivateDocument />
  </Suspense>;
}
