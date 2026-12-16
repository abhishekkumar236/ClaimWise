"use client";

import { Check } from "lucide-react";
import { useEffect } from "react";

/** A short confirmation at the bottom of the screen ("Changes saved"); hides itself after a moment. */
export function Toast({ message, onDone }: { message: string | null; onDone: () => void }) {
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(onDone, 2600);
    return () => clearTimeout(timer);
  }, [message, onDone]);

  return (
    <div className="toast" role="status" hidden={!message}>
      <Check className="icon size-4.5" aria-hidden="true" />
      {message}
    </div>
  );
}
