import type { Metadata } from "next";
import PrivateDocument from "./private-document";

export const metadata: Metadata = {
  title: "Knowledge document",
  robots: { index: false, follow: false },
};

export default function DocumentPage() {
  return <PrivateDocument />;
}
