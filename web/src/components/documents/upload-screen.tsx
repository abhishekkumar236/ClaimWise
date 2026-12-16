"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, CircleAlert, FileText, Info, Upload, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, type DragEvent, type FormEvent } from "react";
import { FieldError } from "@/components/ui/field";
import { useMe } from "@/hooks/use-me";
import { api, ApiError } from "@/lib/api";
import { ACCEPT, describeFile, fileErrorText, fileProblem, fileTitle } from "@/lib/files";
import { keys } from "@/lib/query-keys";

export function UploadScreen() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const me = useMe();
  const fileInput = useRef<HTMLInputElement>(null);
  const cancel = useRef<AbortController | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [effectiveFrom, setEffectiveFrom] = useState("");
  const [shared, setShared] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState(0);
  const [duplicateOf, setDuplicateOf] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  // The API names the document that already holds this file: show its title and a link to it
  const duplicate = useQuery({
    queryKey: keys.document(duplicateOf ?? ""),
    queryFn: () => api.documents.get(duplicateOf ?? ""),
    enabled: duplicateOf !== null,
  });

  const upload = useMutation({
    mutationFn: (chosen: File) => {
      cancel.current = new AbortController();
      return api.documents.upload(
        { file: chosen, title, effectiveFrom, shared },
        { onProgress: setProgress, signal: cancel.current.signal },
      );
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.documentsAll });
      router.push("/documents"); // the new document shows there as Queued, then Processing, then Ready
    },
    onError: (error) => {
      setProgress(0);
      if (error instanceof DOMException && error.name === "AbortError") return; // cancelled: back to the form
      if (!(error instanceof ApiError)) return setFormError(error.message);
      if (error.code === "duplicate_file" && error.extra.document_id) return setDuplicateOf(error.extra.document_id);
      const underFile = fileErrorText(error.code);
      if (underFile) return setFileError(underFile);
      setFormError(error.message);
    },
  });

  const choose = (chosen: File | undefined) => {
    if (!chosen) return;
    setFile(chosen);
    setFileError(fileProblem(chosen));
    setDuplicateOf(null);
    setFormError(null);
  };

  const removeFile = () => {
    setFile(null);
    setFileError(null);
    setDuplicateOf(null);
    if (fileInput.current) fileInput.current.value = "";
  };

  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    choose(event.dataTransfer.files[0]);
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (uploading) return;
    setFormError(null);
    if (!file) return fileInput.current?.focus(); // nothing chosen yet: the drop zone is the next step
    if (fileError || duplicateOf) return;
    upload.mutate(file);
  };

  const uploading = upload.isPending || upload.isSuccess;
  const percent = Math.round(progress * 100);
  const isAdmin = me.data?.role === "admin";

  return (
    <div className="wrap pt-8 md:pt-12">
      <nav className="breadcrumb" aria-label="Breadcrumb">
        <Link href="/documents">Documents</Link>
        <ChevronRight className="icon size-3.5 text-faint" aria-hidden="true" />
        <span aria-current="page" className="text-ink">
          Upload
        </span>
      </nav>

      <div className="mt-6 grid grid-cols-1 gap-12 lg:grid-cols-[minmax(0,1fr)_20rem] lg:gap-16">
        <form className="grid max-w-[40rem] content-start gap-6" onSubmit={submit} noValidate>
          <h1 className="text-3xl md:text-4xl">Upload a document</h1>

          {duplicateOf ? (
            <div className="alert alert-info">
              <Info className="icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-medium">You&apos;ve already uploaded this file</p>
                <p className="mt-0.5 text-muted">
                  {duplicate.data ? `It's in “${duplicate.data.title}”. ` : "It's already in your documents. "}
                  To add new wording to that document, upload it as a new version there.
                </p>
                <Link className="btn btn-secondary btn-sm mt-3" href={`/documents/${duplicateOf}`}>
                  Open the document
                </Link>
              </div>
            </div>
          ) : null}

          {formError ? (
            <div className="alert alert-danger" role="alert">
              <CircleAlert className="icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-medium">The file couldn&apos;t be uploaded</p>
                <p className="mt-0.5 text-muted">{formError}</p>
              </div>
            </div>
          ) : null}

          <div className="field">
            <span className="label" id="file-label">
              File
            </span>
            <label
              className="dropzone"
              hidden={file !== null}
              data-dragging={dragging ? "" : undefined}
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
            >
              <input
                ref={fileInput}
                type="file"
                className="sr-only"
                name="file"
                accept={ACCEPT}
                aria-labelledby="file-label"
                aria-describedby="file-hint"
                onChange={(event) => choose(event.target.files?.[0])}
              />
              <span className="grid size-11 place-items-center rounded-full bg-sunken">
                <Upload className="icon size-5" aria-hidden="true" />
              </span>
              <span className="text-base font-medium">
                Drop a file here, or <span className="underline decoration-line-strong underline-offset-[3px]">choose one</span>
              </span>
              <span className="hint" id="file-hint">
                PDF, Word (.docx) or a saved web page (.html), up to 20 MB
              </span>
            </label>

            {file ? (
              <div className="grid gap-3">
                <div className="file-row">
                  <span className="file-icon">
                    <FileText className="icon size-5" aria-hidden="true" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{file.name}</span>
                    <span className="block text-xs text-faint tabular-nums">{describeFile(file)}</span>
                  </span>
                  {uploading ? null : (
                    <button type="button" className="btn btn-ghost btn-icon -my-1.5 -mr-1.5" aria-label="Remove the file" onClick={removeFile}>
                      <X className="icon size-4.5" aria-hidden="true" />
                    </button>
                  )}
                </div>
                {uploading ? (
                  <div className="grid gap-2">
                    <div className="progress" role="progressbar" aria-label="Upload progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
                      <span style={{ width: `${percent}%` }} />
                    </div>
                    <p className="text-xs text-muted tabular-nums">
                      {percent < 100 ? `Uploading, ${percent}%` : "Uploaded. Opening your documents…"}
                    </p>
                  </div>
                ) : null}
                {fileError ? <FieldError>{fileError}</FieldError> : null}
              </div>
            ) : null}
          </div>

          <div className="field">
            <label className="label" htmlFor="title">
              Title <span className="font-normal text-faint">(optional)</span>
            </label>
            <input
              className="input"
              id="title"
              name="title"
              maxLength={200}
              aria-describedby="title-hint"
              placeholder={file ? fileTitle(file.name) : undefined}
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              disabled={uploading}
            />
            <p className="hint" id="title-hint">
              Shown with every clause from this document. Leave empty to use the file name.
            </p>
          </div>

          <div className="field">
            <label className="label" htmlFor="effective-from">
              In force from <span className="font-normal text-faint">(optional)</span>
            </label>
            <input
              className="input w-full sm:w-56"
              id="effective-from"
              name="effective_from"
              type="date"
              aria-describedby="date-hint"
              value={effectiveFrom}
              onChange={(event) => setEffectiveFrom(event.target.value)}
              disabled={uploading}
            />
            <p className="hint" id="date-hint">
              The first day this wording applies, from the policy&apos;s start date. Leave empty for today.
            </p>
          </div>

          {isAdmin ? (
            <div className="flex items-start gap-3 rounded-lg bg-sunken p-4">
              <input
                type="checkbox"
                className="switch mt-0.5"
                role="switch"
                id="shared"
                name="shared"
                aria-describedby="shared-hint"
                checked={shared}
                onChange={(event) => setShared(event.target.checked)}
                disabled={uploading}
              />
              <div>
                <label className="text-sm font-medium" htmlFor="shared">
                  Add to the shared library
                </label>{" "}
                <span className="badge badge-neutral ml-1">Admins</span>
                <p className="mt-1 text-xs text-muted" id="shared-hint">
                  Every user can search it. Only for public documents, such as IRDAI regulations and circulars.
                </p>
              </div>
            </div>
          ) : null}

          <div className="flex flex-wrap gap-3 pt-2">
            <button type="submit" className="btn btn-primary" aria-disabled={uploading} aria-busy={uploading}>
              {uploading ? <span className="spinner" aria-hidden="true" /> : null}
              {uploading ? "Uploading" : "Upload"}
            </button>
            {uploading && !upload.isSuccess ? (
              <button type="button" className="btn btn-ghost" onClick={() => cancel.current?.abort()}>
                Cancel
              </button>
            ) : (
              <Link className="btn btn-ghost" href="/documents">
                Cancel
              </Link>
            )}
          </div>
        </form>

        <aside className="grid content-start gap-5 lg:pt-16" aria-labelledby="next-heading">
          <h2 id="next-heading" className="text-lg">
            After you upload
          </h2>
          <ol className="grid gap-4 text-sm">
            {[
              { badge: "badge-queued", label: "Queued", text: "The file waits its turn, usually a few seconds." },
              { badge: "badge-processing", label: "Processing", text: "ClaimWise reads the text and splits it into passages." },
              { badge: "badge-ready", label: "Ready", text: "Questions now search it. You can leave the page at any time." },
            ].map((step, index) => (
              <li key={step.label} className="flex gap-3">
                <span className="step-no size-6 text-xs">{index + 1}</span>
                <span>
                  <span className={`badge ${step.badge}`}>
                    <span className="badge-dot" />
                    {step.label}
                  </span>
                  <span className="mt-1 block text-muted">{step.text}</span>
                </span>
              </li>
            ))}
          </ol>
          <p className="well p-4 text-sm text-muted">Scanned PDFs that contain only pictures of text can&apos;t be read yet.</p>
        </aside>
      </div>
    </div>
  );
}
