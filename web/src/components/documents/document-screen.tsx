"use client";

import { ChevronRight, CircleAlert, FileText, Library, Lock, Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { AddVersionDialog } from "@/components/documents/add-version-dialog";
import { isBusy, StatusBadge } from "@/components/ui/status-badge";
import { useDocument } from "@/hooks/use-documents";
import { useMe } from "@/hooks/use-me";
import { useToday } from "@/hooks/use-today";
import { ApiError } from "@/lib/api";
import type { DocumentDetail, Version } from "@/lib/api/types";
import { appliesOn, formatDate, formatSize, inForce, plural } from "@/lib/format";

// Why a version failed, by the API's stable error_code; anything else shows the API's own message
const FAILURES: Record<string, { title: string; text: string }> = {
  parse_failed: {
    title: "This file couldn't be read",
    text: "The file may be damaged or protected with a password. Upload a new copy as a replacement.",
  },
  no_text: {
    title: "No text was found in this file",
    text: "It may be a scan that contains only pictures of text, which can't be read yet. Upload a copy with real text.",
  },
  embedding_failed: {
    title: "This file couldn't be prepared for search",
    text: "Reading worked, but indexing the passages failed. Upload it again as a replacement in a while.",
  },
};

export function DocumentScreen({ id }: { id: string }) {
  const document = useDocument(id);
  const me = useMe();
  const [adding, setAdding] = useState(false);

  if (document.isPending) {
    return (
      <div className="wrap pt-8 md:pt-12" aria-busy="true" aria-label="Loading the document">
        <span className="skeleton block h-4 w-40" />
        <span className="skeleton mt-8 block h-9 w-3/5" />
        <span className="skeleton mt-4 block h-4 w-2/5" />
      </div>
    );
  }

  if (document.isError) {
    // 404 is also what someone else's private document answers: never "it exists but isn't yours"
    const missing = document.error instanceof ApiError && (document.error.status === 404 || document.error.status === 422);
    return (
      <div className="wrap pt-8 md:pt-12">
        <Breadcrumb title={null} />
        {missing ? (
          <div className="empty mt-10">
            <span className="grid size-12 place-items-center rounded-full bg-surface shadow-sm">
              <FileText className="icon size-5" aria-hidden="true" />
            </span>
            <h1 className="text-2xl">This document isn&apos;t available</h1>
            <p className="max-w-[28rem] text-muted">The link may be wrong, or the document was removed.</p>
            <Link className="btn btn-primary mt-2" href="/documents">
              Back to documents
            </Link>
          </div>
        ) : (
          <div className="alert alert-danger mt-10" role="alert">
            <CircleAlert className="icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
            <div className="flex-1">
              <p className="font-medium">This document couldn&apos;t be loaded</p>
              <p className="mt-0.5 text-muted">{document.error.message}</p>
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => document.refetch()}>
              Try again
            </button>
          </div>
        )}
      </div>
    );
  }

  const detail = document.data;
  // Your own documents take new versions; shared ones only from admins (the API says the same)
  const canAdd = !detail.shared || me.data?.role === "admin";
  return (
    <div className="wrap pt-8 md:pt-12">
      <Breadcrumb title={detail.title} />
      <div className="page-head mt-6">
        <div className="min-w-0">
          <h1 className="text-3xl break-words md:text-4xl">{detail.title}</h1>
          <p className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-sm text-muted">
            {detail.shared ? (
              <span className="inline-flex items-center gap-1.5">
                <Library className="icon size-4" aria-hidden="true" />
                Shared library: every user can search it
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5">
                <Lock className="icon size-4" aria-hidden="true" />
                Only you can see it
              </span>
            )}
            <span>Added {formatDate(detail.created_at)}</span>
          </p>
        </div>
        {canAdd ? (
          <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
            <Plus className="icon size-4.5" aria-hidden="true" />
            Add a version
          </button>
        ) : null}
      </div>

      <div className="mt-10 grid grid-cols-1 gap-12 lg:grid-cols-[minmax(0,1fr)_18rem] lg:gap-16">
        <Versions detail={detail} canAdd={canAdd} onReplace={() => setAdding(true)} />
        <aside className="grid content-start gap-4">
          {detail.shared && !canAdd ? (
            <p className="well p-4 text-sm text-muted">Shared documents are added and updated by the ClaimWise team.</p>
          ) : (
            <>
              <dl className="card facts p-5">
                <dt>Who can see it</dt>
                <dd>{detail.shared ? "Every user" : "Only you"}</dd>
                <dt>Versions</dt>
                <dd className="tabular-nums">{detail.versions.length}</dd>
                <dt>Last change</dt>
                <dd>{formatDate(detail.updated_at)}</dd>
              </dl>
              <p className="px-1 text-xs text-faint">Documents and versions can&apos;t be deleted yet.</p>
            </>
          )}
        </aside>
      </div>

      {canAdd ? <AddVersionDialog document={detail} open={adding} onClose={() => setAdding(false)} /> : null}
    </div>
  );
}

function Breadcrumb({ title }: { title: string | null }) {
  return (
    <nav className="breadcrumb" aria-label="Breadcrumb">
      <Link href="/documents">Documents</Link>
      {title ? (
        <>
          <ChevronRight className="icon size-3.5 text-faint" aria-hidden="true" />
          <span aria-current="page" className="min-w-0 truncate text-ink">
            {title}
          </span>
        </>
      ) : null}
    </nav>
  );
}

function Versions({ detail, canAdd, onReplace }: { detail: DocumentDetail; canAdd: boolean; onReplace: () => void }) {
  const today = useToday();
  const newestFirst = [...detail.versions].reverse(); // the API sends version 1 first
  const inForceNow = today
    ? detail.versions.find((version) => version.status === "ready" && appliesOn(today, version.effective_from, version.effective_to))
    : undefined;
  return (
    <section aria-labelledby="versions-heading">
      <h2 id="versions-heading" className="text-xl">
        Versions
      </h2>
      <p className="mt-1 text-sm text-muted">
        Newest first. A question uses the version that was in force on the date it asks about.
      </p>
      <ol className="versions mt-8">
        {newestFirst.map((version) => (
          <VersionItem
            key={version.id}
            version={version}
            current={version.id === inForceNow?.id}
            fallback={inForceNow}
            canAdd={canAdd}
            onReplace={onReplace}
          />
        ))}
      </ol>
    </section>
  );
}

interface VersionItemProps {
  version: Version;
  current: boolean;
  fallback: Version | undefined; // the version questions use while this one isn't ready
  canAdd: boolean;
  onReplace: () => void;
}

function VersionItem({ version, current, fallback, canAdd, onReplace }: VersionItemProps) {
  const failure = version.error_code ? FAILURES[version.error_code] : undefined;
  const passages = version.chunk_count === null ? "" : `, ${plural(version.chunk_count, "passage", "passages")}`;
  return (
    <li className="version" data-current={current ? "" : undefined}>
      <span className="version-dot" />
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h3 className="font-medium">Version {version.version_number}</h3>
        <StatusBadge status={version.status} />
        {current ? <span className="text-xs font-medium text-muted">In force now</span> : null}
      </div>
      <p className="text-sm break-words text-muted">
        {version.file_name}, {formatSize(version.size_bytes)}
        {passages}
      </p>
      {version.status !== "failed" ? (
        <p className="text-sm text-muted">{inForce(version.effective_from, version.effective_to)}</p>
      ) : null}
      {isBusy(version.status) ? (
        <p className="mt-2 flex items-center gap-2 text-sm text-muted" role="status">
          <span className="spinner size-3.5 text-faint" aria-hidden="true" />
          {version.status === "queued" ? "Waiting its turn." : "Reading the file."} This page updates by itself.
        </p>
      ) : null}
      {version.status === "failed" ? (
        <div className="alert alert-danger mt-3">
          <CircleAlert className="icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
          <div>
            <p className="font-medium">{failure?.title ?? "This file couldn't be processed"}</p>
            <p className="mt-0.5 text-muted">
              {failure?.text ?? version.error_message ?? "Upload a new copy as a replacement."}
              {fallback ? ` Until then, questions keep using version ${fallback.version_number}.` : ""}
            </p>
            {canAdd ? (
              <button type="button" className="btn btn-secondary btn-sm mt-3" onClick={onReplace}>
                Upload a replacement
              </button>
            ) : null}
            <p className="mt-3 text-xs text-faint">
              Tried {plural(version.attempts, "time", "times")}. Error code: {version.error_code ?? "unknown"}
            </p>
          </div>
        </div>
      ) : (
        <p className="text-xs text-faint">Uploaded {formatDate(version.created_at)}</p>
      )}
    </li>
  );
}
