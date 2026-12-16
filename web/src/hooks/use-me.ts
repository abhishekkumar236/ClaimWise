"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { keys } from "@/lib/query-keys";

/** The logged-in user (GET /auth/me). Login and signup put their answer here, so the app needn't ask again. */
export function useMe() {
  return useQuery({ queryKey: keys.me, queryFn: () => api.auth.me(), staleTime: 5 * 60_000 });
}
