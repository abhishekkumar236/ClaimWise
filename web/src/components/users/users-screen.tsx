"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleAlert, Info, Lock } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Pager } from "@/components/ui/pager";
import { useMe } from "@/hooks/use-me";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { keys } from "@/lib/query-keys";

const PAGE_SIZE = 20;

export function UsersScreen() {
  const me = useMe();
  const [page, setPage] = useState(0);
  const isAdmin = me.data?.role === "admin";
  const users = useQuery({
    queryKey: keys.users(page),
    queryFn: () => api.users.list(page * PAGE_SIZE, PAGE_SIZE),
    enabled: isAdmin, // the API answers 403 to everyone else; don't ask
  });

  if (me.data && !isAdmin) {
    return (
      <div className="wrap pt-10 md:pt-14">
        <div className="empty">
          <span className="grid size-12 place-items-center rounded-full bg-surface shadow-sm">
            <Lock className="icon size-5" aria-hidden="true" />
          </span>
          <h1 className="text-2xl">Only admins can see this page</h1>
          <p className="max-w-[28rem] text-muted">It lists everyone with an account.</p>
          <Link className="btn btn-primary mt-2" href="/ask">
            Go to Ask
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="wrap pt-10 md:pt-14">
      <div className="page-head">
        <div className="max-w-[40rem]">
          <h1 className="text-3xl md:text-4xl">Users</h1>
          <p className="mt-3 text-muted">Everyone with an account. Only admins see this page.</p>
        </div>
      </div>

      <p className="alert alert-neutral mt-8 max-w-[44rem]">
        <Info className="icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
        <span>
          Roles are changed on the server with <code className="kbd">claimwise-admin promote</code> and{" "}
          <code className="kbd">demote</code>, not from here.
        </span>
      </p>

      {users.isError ? (
        <div className="alert alert-danger mt-8" role="alert">
          <CircleAlert className="icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
          <div className="flex-1">
            <p className="font-medium">The users couldn&apos;t be loaded</p>
            <p className="mt-0.5 text-muted">{users.error.message}</p>
          </div>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => users.refetch()}>
            Try again
          </button>
        </div>
      ) : (
        <>
          <div className="mt-8 overflow-x-auto">
            <table className="table min-w-[36rem]" aria-busy={users.isPending}>
              <caption className="sr-only">Users, oldest first</caption>
              <thead>
                <tr>
                  <th scope="col">Username</th>
                  <th scope="col">Email</th>
                  <th scope="col">Role</th>
                  <th scope="col">Joined</th>
                </tr>
              </thead>
              <tbody>
                {users.data
                  ? users.data.map((user) => (
                      <tr key={user.id}>
                        <td className="font-medium">
                          {user.username}
                          {user.id === me.data?.id ? <span className="text-xs font-normal text-faint"> (you)</span> : null}
                        </td>
                        <td className="text-muted">{user.email}</td>
                        <td>{user.role === "admin" ? <span className="badge badge-neutral">Admin</span> : <span className="text-muted">User</span>}</td>
                        <td className="text-muted tabular-nums">{formatDate(user.created_at)}</td>
                      </tr>
                    ))
                  : [0, 1, 2].map((row) => (
                      <tr key={row} aria-hidden="true">
                        <td colSpan={4}>
                          <span className="skeleton block h-4 w-3/5" />
                        </td>
                      </tr>
                    ))}
              </tbody>
            </table>
          </div>
          {users.data ? <Pager page={page} pageSize={PAGE_SIZE} shown={users.data.length} onPage={setPage} /> : null}
        </>
      )}
    </div>
  );
}
