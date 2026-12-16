"use client";

import { useQuery } from "@tanstack/react-query";
import { isBusy } from "@/components/ui/status-badge";
import { api } from "@/lib/api";
import { keys } from "@/lib/query-keys";

export const DOCUMENTS_PAGE_SIZE = 20;
const POLL_MS = 3000;

/** One page of the document list. While any document on it is queued or processing, it asks again every 3 seconds,
 *  so statuses update by themselves; it stops as soon as none is. */
export function useDocumentsPage(page: number) {
  return useQuery({
    queryKey: keys.documents(page),
    queryFn: () => api.documents.list(page * DOCUMENTS_PAGE_SIZE, DOCUMENTS_PAGE_SIZE),
    refetchInterval: (query) =>
      query.state.data?.some((document) => isBusy(document.latest_version?.status)) ? POLL_MS : false,
  });
}

/** One document with all its versions; polls the same way while a version is being read. */
export function useDocument(id: string) {
  return useQuery({
    queryKey: keys.document(id),
    queryFn: () => api.documents.get(id),
    refetchInterval: (query) => (query.state.data?.versions.some((version) => isBusy(version.status)) ? POLL_MS : false),
  });
}
