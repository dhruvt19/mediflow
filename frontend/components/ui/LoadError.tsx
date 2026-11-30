import { AlertTriangle } from "lucide-react";
import Link from "next/link";

import { buttonClasses } from "@/components/ui/Button";

/**
 * A panel whose data failed to load (AUD-030). It must never look like an
 * empty list: "No encounters" after a 500 or a rate limit would tell a
 * clinician that nothing exists when the truth is "we could not check".
 */
export function LoadError({
  what,
  message,
  retryHref,
}: {
  /** What could not be loaded, e.g. "active encounters". */
  what: string;
  /** The backend's message, when it sent one. */
  message?: string | null;
  /** Where "Try again" goes; reloading the page re-fetches the panel. */
  retryHref: string;
}) {
  return (
    <div className="empty-state" role="alert">
      <span className="empty-state-icon" aria-hidden="true">
        <AlertTriangle size={20} strokeWidth={1.8} />
      </span>
      <p className="empty-state-title">Couldn&apos;t load {what}</p>
      <p className="empty-state-body">
        {message || "The server did not answer normally."} This does not mean there are none.
      </p>
      <div className="empty-state-action">
        <Link href={retryHref} className={buttonClasses({ variant: "secondary" })} prefetch={false}>
          Try again
        </Link>
      </div>
    </div>
  );
}
