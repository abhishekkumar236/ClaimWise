import type { Metadata } from "next";
import { DocumentScreen } from "@/components/documents/document-screen";

export const metadata: Metadata = { title: "Document" };

// Next.js 16: params arrive as a Promise; the id is read here and the page itself is drawn in the browser (D44)
export default async function DocumentPage({ params }: PageProps<"/documents/[id]">) {
  const { id } = await params;
  return <DocumentScreen id={id} />;
}
