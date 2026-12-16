"use client";

import { CircleAlert, FileText, Library, Lock, Upload } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Pager } from "@/components/ui/pager";
import { isBusy, StatusBadge } from "@/components/ui/status-badge";
import { DOCUMENTS_PAGE_SIZE, useDocumentsPage } from "@/hooks/use-documents";
import type { DocumentSummary } from "@/lib/api/types";
import { formatDate, formatSize, plural } from "@/lib/format";

export function DocumentsScreen() {
  const [page, setPage] = useState(0);
  const list = useDocumentsPage(page);
  const reading = list.data?.filter((document) => isBusy(document.latest_version?.status)).length ?? 0;

  return (
    <div className="wrap pt-10 md:pt-14">
      <div className="page-head">
        <div className="max-w-[40rem]">
          <h1 className="text-3xl md:text-4xl">Documents</h1>
          <p className="mt-3 text-muted">
            Your own documents are private. The shared library holds public rules, such as IRDAI regulations, added by
            the ClaimWise team.
          </p>
        </div>
        <Link className="btn btn-primary" href="/documents/new">
          <Upload className="icon size-4.5" aria-hidden="true" />
          Upload document
        </Link>
      </div>

      {list.isPending ? (
        <div className="mt-10 grid gap-0 border-t border-line" aria-busy="true" aria-label="Loading documents">
          {["w-3/5", "w-2/5", "w-1/2"].map((width) => (
            <div key={width} className="doc-row">
              <span className={`skeleton h-4 ${width}`} />
              <span className="skeleton h-5 w-20 rounded-full" />
            </div>
          ))}
        </div>
      ) : list.isError ? (
        <div className="alert alert-danger mt-10" role="alert">
          <CircleAlert className="icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
          <div className="flex-1">
            <p className="font-medium">Your documents couldn&apos;t be loaded</p>
            <p className="mt-0.5 text-muted">{list.error.message}</p>
          </div>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => list.refetch()}>
            Try again
          </button>
        </div>
      ) : list.data.length === 0 && page === 0 ? (
        <div className="empty mt-10">
          <span className="grid size-12 place-items-center rounded-full bg-surface shadow-sm">
            <FileText className="icon size-5" aria-hidden="true" />
          </span>
          <h2 className="text-xl">Upload your first policy</h2>
          <p className="max-w-[28rem] text-muted">
            PDF, Word or a saved web page, up to 20 MB. Until then, questions search the shared library of IRDAI rules.
          </p>
          <Link className="btn btn-primary mt-2" href="/documents/new">
            <Upload className="icon size-4.5" aria-hidden="true" />
            Upload document
          </Link>
        </div>
      ) : (
        <div className="mt-10">
          {reading > 0 ? (
            <p className="mb-4 flex items-center gap-2 text-sm text-muted" role="status">
              <span className="spinner size-3.5 text-faint" aria-hidden="true" />
              {reading === 1
                ? "1 document is being read. Its status updates by itself."
                : `${plural(reading, "document", "documents")} are being read. Their status updates by itself.`}
            </p>
          ) : null}
          <div className="doc-row doc-row-head" aria-hidden="true">
            <span>Document</span>
            <span>Status</span>
            <span>Version</span>
            <span>In force from</span>
            <span>Who can see it</span>
          </div>
          <ul className="border-t border-line md:border-t-0">
            {list.data.map((document) => (
              <DocumentRow key={document.id} document={document} />
            ))}
          </ul>
          <Pager page={page} pageSize={DOCUMENTS_PAGE_SIZE} shown={list.data.length} onPage={setPage} />
        </div>
      )}
    </div>
  );
}

function DocumentRow({ document }: { document: DocumentSummary }) {
  const version = document.latest_version;
  const who = document.shared ? "Shared library" : "Only you";
  const WhoIcon = document.shared ? Library : Lock;
  // On phones the version and date move under the title (the columns are hidden)
  const phoneLine = document.shared
    ? ". Shared library"
    : version
      ? `. Version ${version.version_number}, from ${formatDate(version.effective_from)}`
      : "";
  return (
    <li className="doc-row">
      <div className="min-w-0">
        <Link className="row-link block font-medium md:truncate" href={`/documents/${document.id}`}>
          {document.title}
        </Link>
        <p className="mt-0.5 truncate text-xs text-faint">
          {version ? `${version.file_name}, ${formatSize(version.size_bytes)}` : "No file yet"}
          <span className="md:hidden">{phoneLine}</span>
        </p>
      </div>
      {version ? <StatusBadge status={version.status} className="w-fit" /> : <span />}
      <span className="hidden text-sm text-muted md:block">{version ? `Version ${version.version_number}` : ""}</span>
      <span className="hidden text-sm text-muted tabular-nums md:block">{version ? formatDate(version.effective_from) : ""}</span>
      <span className="hidden items-center gap-1.5 text-sm text-muted md:flex">
        <WhoIcon className="icon size-3.5" aria-hidden="true" />
        {who}
      </span>
    </li>
  );
}
