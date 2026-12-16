"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { Dialog } from "@/components/ui/dialog";
import { FieldError } from "@/components/ui/field";
import { api, ApiError } from "@/lib/api";
import type { DocumentDetail } from "@/lib/api/types";
import { ACCEPT, fileErrorText, fileProblem } from "@/lib/files";
import { formatDate, nextDay } from "@/lib/format";
import { keys } from "@/lib/query-keys";

interface AddVersionDialogProps {
  document: DocumentDetail;
  open: boolean;
  onClose: () => void;
}

/** New wording for a document. Its date must be after the newest version's start that hasn't failed (the API's rule:
 *  a failed version never becomes searchable, so it doesn't block a replacement). */
export function AddVersionDialog({ document, open, onClose }: AddVersionDialogProps) {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [date, setDate] = useState("");
  const [dateError, setDateError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicateOf, setDuplicateOf] = useState<string | null>(null);

  const newest = document.versions
    .filter((version) => version.status !== "failed")
    .reduce<(typeof document.versions)[number] | null>(
      (latest, version) => (latest === null || version.effective_from > latest.effective_from ? version : latest),
      null,
    );
  const earliest = newest ? nextDay(newest.effective_from) : undefined;
  const dateRule = newest
    ? `After ${formatDate(newest.effective_from)}, when version ${newest.version_number} starts.`
    : "The first day this wording applies.";
  const tooEarly = newest
    ? `Choose a date after ${formatDate(newest.effective_from)}, when version ${newest.version_number} starts.`
    : "Choose a later date.";

  const add = useMutation({
    mutationFn: (chosen: File) => api.documents.addVersion(document.id, { file: chosen, effectiveFrom: date }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.document(document.id) }),
        queryClient.invalidateQueries({ queryKey: keys.documentsAll }),
      ]);
      close();
    },
    onError: (error) => {
      if (!(error instanceof ApiError)) return setFormError(error.message);
      if (error.code === "invalid_effective_date") return setDateError(tooEarly);
      if (error.code === "duplicate_file" && error.extra.document_id) return setDuplicateOf(error.extra.document_id);
      const underFile = fileErrorText(error.code);
      if (underFile) return setFileError(underFile);
      setFormError(error.message);
    },
  });

  const reset = () => {
    setFile(null);
    setFileError(null);
    setDate("");
    setDateError(null);
    setFormError(null);
    setDuplicateOf(null);
    add.reset();
  };

  const close = () => {
    reset();
    onClose();
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (add.isPending) return;
    setFormError(null);
    if (!file) return setFileError("Choose the file with the new wording.");
    if (fileError) return;
    // Empty means today; the API checks that too, with India's date
    if (date && earliest && date < earliest) return setDateError(tooEarly);
    add.mutate(file);
  };

  return (
    <Dialog open={open} onClose={close} labelledBy="add-version-title">
      <form className="grid gap-5" onSubmit={submit} noValidate>
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="add-version-title" className="text-xl">
              Add a version
            </h2>
            <p className="mt-1 text-sm text-muted">
              New wording for this document.
              {newest ? ` Version ${newest.version_number} stays and is still used for dates before the new one starts.` : ""}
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
              This file is already uploaded.{" "}
              <Link className="link" href={`/documents/${duplicateOf}`} onClick={close}>
                Open the document that has it
              </Link>
            </span>
          </p>
        ) : null}

        <div className="field">
          <label className="label" htmlFor="v-file">
            File
          </label>
          <input
            type="file"
            id="v-file"
            className="input py-2 text-sm file:mr-3 file:cursor-pointer file:rounded-sm file:bg-sunken file:px-2.5 file:py-1.5 file:text-sm file:font-medium file:text-ink"
            accept={ACCEPT}
            aria-describedby={fileError ? "v-file-error" : "v-file-hint"}
            aria-invalid={fileError ? true : undefined}
            onChange={(event) => {
              const chosen = event.target.files?.[0] ?? null;
              setFile(chosen);
              setFileError(chosen ? fileProblem(chosen) : null);
              setDuplicateOf(null);
            }}
          />
          {fileError ? (
            <FieldError id="v-file-error">{fileError}</FieldError>
          ) : (
            <p className="hint" id="v-file-hint">
              PDF, Word (.docx) or HTML, up to 20 MB
            </p>
          )}
        </div>
        <div className="field">
          <label className="label" htmlFor="v-date">
            In force from
          </label>
          <input
            className="input w-full sm:w-56"
            type="date"
            id="v-date"
            min={earliest}
            value={date}
            aria-describedby={dateError ? "v-date-error" : "v-date-hint"}
            aria-invalid={dateError ? true : undefined}
            onChange={(event) => {
              setDate(event.target.value);
              setDateError(null);
            }}
          />
          {dateError ? (
            <FieldError id="v-date-error">{dateError}</FieldError>
          ) : (
            <p className="hint" id="v-date-hint">
              {dateRule} Leave empty for today.
            </p>
          )}
        </div>
        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <button type="button" className="btn btn-ghost" onClick={close}>
            Cancel
          </button>
          <button type="submit" className="btn btn-primary" aria-disabled={add.isPending} aria-busy={add.isPending}>
            {add.isPending ? <span className="spinner" aria-hidden="true" /> : null}
            {add.isPending ? "Uploading" : "Upload version"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
