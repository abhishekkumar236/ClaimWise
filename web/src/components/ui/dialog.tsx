"use client";

import { useEffect, useRef, type ReactNode } from "react";

// The browser's own <dialog>: showModal() gives the focus trap, Escape to close and the backdrop for free.
// `open` says whether it should be showing; the effect makes the real element follow.

interface DialogProps {
  open: boolean;
  onClose: () => void; // Escape, a Cancel button, or the parent closing it
  labelledBy: string;
  describedBy?: string;
  children: ReactNode;
}

export function Dialog({ open, onClose, labelledBy, describedBy, children }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog ref={ref} className="dialog" aria-labelledby={labelledBy} aria-describedby={describedBy} onClose={onClose}>
      {open ? children : null}
    </dialog>
  );
}
