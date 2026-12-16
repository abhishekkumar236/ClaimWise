import type { VersionStatus } from "@/lib/api/types";

// Whole class names, never built from pieces ("badge-" + status): Tailwind finds class names by reading the source.
const BADGES: Record<VersionStatus, { className: string; label: string }> = {
  queued: { className: "badge badge-queued", label: "Queued" },
  processing: { className: "badge badge-processing", label: "Processing" },
  ready: { className: "badge badge-ready", label: "Ready" },
  failed: { className: "badge badge-failed", label: "Failed" },
};

export function StatusBadge({ status, className = "" }: { status: VersionStatus; className?: string }) {
  const badge = BADGES[status];
  return (
    <span className={`${badge.className} ${className}`}>
      <span className="badge-dot" />
      {badge.label}
    </span>
  );
}

/** Queued and processing versions change by themselves: pages poll while one is showing. */
export function isBusy(status: VersionStatus | undefined): boolean {
  return status === "queued" || status === "processing";
}
