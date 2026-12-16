"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { ApiError } from "@/lib/api/client";

// TanStack Query keeps what the API answered (D46): one cache for the app, so pages share data (the profile, the
// document list), show it at once when you come back, and refresh it in the background.
function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000, // fresh for 30 s: moving between pages doesn't refetch everything
        // Try again only when it may help: no answer, or a server error. A 4xx won't change by asking again.
        retry: (failures, error) => failures < 2 && (!(error instanceof ApiError) || error.status === 0 || error.status >= 500),
      },
      mutations: { retry: false }, // uploads and changes are never sent twice by accident
    },
  });
}

export function Providers({ children }: { children: ReactNode }) {
  // useState, not a module variable: each server render gets its own cache, the browser keeps one for the session.
  const [queryClient] = useState(makeQueryClient);
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}
