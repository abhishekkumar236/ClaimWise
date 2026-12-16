"use client";

import { useMutation } from "@tanstack/react-query";
import { api } from "@/lib/api";

/** Log out on this device: the API ends the session and clears the cookies, then a full page load opens the login
 *  page. A full load, not router.replace: it drops every cached answer of this user at once, while emptying the
 *  cache on a screen still showing makes it fetch again, logged out (a 401 that can redirect to the wrong page).
 *  A failure is shown, never hidden: the session would still be open. */
export function useLogout() {
  return useMutation({
    mutationFn: () => api.auth.logout(),
    onSuccess: () => window.location.replace("/login"),
  });
}
