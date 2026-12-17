"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, FileText, X } from "lucide-react";
import Link from "next/link";
import { useRef, useState, type FormEvent } from "react";
import { Dialog } from "@/components/ui/dialog";
import { FieldError } from "@/components/ui/field";
import { isBusy } from "@/components/ui/status-badge";
import { useDocument } from "@/hooks/use-documents";
import { useToday } from "@/hooks/use-today";
import { api, ApiError } from "@/lib/api";
import type { DocumentDetail } from "@/lib/api/types";
import { describeFile, fileErrorText, fileProblem, fileTitle } from "@/lib/files";
import { keys } from "@/lib/query-keys";

// Uploading from the question box (D52): the paperclip picks a file, this dialog confirms its title and start date,
// and a chip in the box follows the document until it can be searched.

interface UploadDialogProps {
  file: File | null; // the file picked with the paperclip; null: closed. The parent gives each file its own `key`.
  onChooseAgain: () => void; // opens the paperclip's file picker again
  onClose: () => void;
  onUploaded: (document: DocumentDetail) => void;
}

export function UploadDialog({ file, onChooseAgain, onClose, onUploaded }: UploadDialogProps) {
  const queryClient = useQueryClient();
  const today = useToday();
  const cancel = useRef<AbortController | null>(null);
  const [title, setTitle] = useState(() => (file ? fileTitle(file.name) : ""));
  const [date, setDate] = useState(""); // "" = today in India: shown filled in, decided by the API
  const [progress, setProgress] = useState(0);
  const [fileError, setFileError] = useState<string | null>(() => (file ? fileProblem(file) : null));
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicateOf, setDuplicateOf] = useState<string | null>(null);

  const upload = useMutation({
    mutationFn: (chosen: File) => {
      cancel.current = new AbortController();
      return api.documents.upload(
        { file: chosen, title, effectiveFrom: date, shared: false },
        { onProgress: setProgress, signal: cancel.current.signal },
      );
    },
    onSuccess: async (document) => {
      await queryClient.invalidateQueries({ queryKey: keys.documentsAll });
      onUploaded(document);
    },
    onError: (error) => {
      setProgress(0);
      if (error instanceof DOMException && error.name === "AbortError") return; // cancelled by closing
      if (!(error instanceof ApiError)) return setFormError(error.message);
      if (error.code === "duplicate_file" && error.extra.document_id) return setDuplicateOf(error.extra.document_id);
      const underFile = fileErrorText(error.code);
      if (underFile) return setFileError(underFile);
      setFormError(error.message);
    },
  });

  const uploading = upload.isPending || upload.isSuccess;
  const percent = Math.round(progress * 100);

  const close = () => {
    cancel.current?.abort(); // an upload in progress stops with the dialog
    onClose();
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!file || uploading || fileError || duplicateOf) return;
    setFormError(null);
    upload.mutate(file);
  };

  return (
    <Dialog open={file !== null} onClose={close} labelledBy="upload-title" describedBy="upload-text">
      {file ? (
        <form className="grid gap-5" onSubmit={submit} noValidate>
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 id="upload-title" className="text-xl">
                Upload a document
              </h2>
              <p id="upload-text" className="mt-1 text-sm text-muted">
                Only you can see and search it. Questions use it as soon as it&apos;s ready.
              </p>
            </div>
            <button type="button" className="btn btn-ghost btn-icon -mt-2 -mr-2" aria-label="Close" onClick={close}>
              <X className="icon size-4.5" aria-hidden="true" />
            </button>
          </div>

          {formError ? (
            <p className="alert alert-danger text-sm" role="alert">
              {formError}
            </p>
          ) : null}
          {duplicateOf ? (
            <p className="alert alert-info text-sm">
              <span>
                You&apos;ve already uploaded this file.{" "}
                <Link className="link" href={`/documents/${duplicateOf}`}>
                  Open the document that has it
                </Link>
              </span>
            </p>
          ) : null}

          <div className="grid gap-2">
            <div className="file-row">
              <span className="file-icon">
                <FileText className="icon size-5" aria-hidden="true" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{file.name}</span>
                <span className="block text-xs text-faint tabular-nums">{describeFile(file)}</span>
              </span>
              {uploading ? null : (
                <button type="button" className="btn btn-ghost btn-sm -my-1.5 -mr-1.5" onClick={onChooseAgain}>
                  Change
                </button>
              )}
            </div>
            {fileError ? <FieldError id="upload-file-error">{fileError}</FieldError> : null}
            {uploading ? (
              <div className="grid gap-2 pt-1">
                <div className="progress" role="progressbar" aria-label="Upload progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
                  <span style={{ width: `${percent}%` }} />
                </div>
                <p className="text-xs text-muted tabular-nums">{percent < 100 ? `Uploading, ${percent}%` : "Uploaded"}</p>
              </div>
            ) : null}
          </div>

          <div className="field">
            <label className="label" htmlFor="upload-name">
              Title
            </label>
            <input
              className="input"
              id="upload-name"
              name="title"
              maxLength={200}
              aria-describedby="upload-name-hint"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              disabled={uploading}
            />
            <p className="hint" id="upload-name-hint">
              Shown with every clause from this document.
            </p>
          </div>

          <div className="field">
            <label className="label" htmlFor="upload-date">
              In force from
            </label>
            <input
              className="input w-full sm:w-56"
              id="upload-date"
              name="effective_from"
              type="date"
              required
              aria-describedby="upload-date-hint"
              value={date || today || ""}
              onChange={(event) => setDate(event.target.value === today ? "" : event.target.value)}
              disabled={uploading}
            />
            <p className="hint" id="upload-date-hint">
              The first day this wording applies, usually the policy&apos;s start date. Questions about earlier dates
              won&apos;t use it.
            </p>
          </div>

          <div className="flex flex-wrap justify-end gap-2 pt-1">
            <button type="button" className="btn btn-ghost" onClick={close}>
              Cancel
            </button>
            <button
              type="submit"
              className="btn btn-primary"
              aria-disabled={uploading || fileError !== null || duplicateOf !== null}
              aria-busy={uploading}
            >
              {uploading ? <span className="spinner" aria-hidden="true" /> : null}
              {uploading ? "Uploading" : "Upload"}
            </button>
          </div>
        </form>
      ) : null}
    </Dialog>
  );
}

/** One uploaded document in the question box: "Reading…" until it is ready (it polls by itself, like the documents
 *  list), then "Ready to ask", or "Couldn't be read" with a link to the reason. Hiding it leaves the document alone. */
export function UploadChip({ documentId, title, onHide }: { documentId: string; title: string; onHide: () => void }) {
  const document = useDocument(documentId);
  const versions = document.data?.versions ?? [];
  const status = versions[versions.length - 1]?.status; // version 1 first: the last one is the new upload
  const reading = status === undefined || isBusy(status);

  return (
    <div className="upload-chip">
      {reading ? <span className="spinner size-3.5 shrink-0 text-muted" aria-hidden="true" /> : null}
      {status === "ready" ? <CircleCheck className="icon size-4 shrink-0 text-success" aria-hidden="true" /> : null}
      {status === "failed" ? <CircleAlert className="icon size-4 shrink-0 text-danger" aria-hidden="true" /> : null}
      <span className="min-w-0 truncate font-medium">{title}</span>
      <span className="shrink-0 text-muted" role="status">
        {reading ? "Reading…" : status === "ready" ? "Ready to ask" : "Couldn't be read"}
      </span>
      {status === "failed" ? (
        <Link className="link shrink-0" href={`/documents/${documentId}`}>
          Why
        </Link>
      ) : null}
      <button type="button" className="upload-chip-close" aria-label={`Hide ${title}`} onClick={onHide}>
        <X className="icon size-3.5" aria-hidden="true" />
      </button>
    </div>
  );
}
