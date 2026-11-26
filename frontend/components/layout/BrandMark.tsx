import { Activity } from "lucide-react";
import Link from "next/link";

/**
 * The MediFlow wordmark: the same pulse glyph and mint full stop used on
 * the sign-in screen, so the product reads as one brand end to end.
 */
export function BrandMark({ className, size = 18 }: { className: string; size?: number }) {
  return (
    <Link href="/dashboard" className={className} aria-label="MediFlow dashboard">
      <span className="brand-mark" aria-hidden="true">
        <Activity size={size} strokeWidth={2.4} />
      </span>
      <span>
        MediFlow<span className="brand-dot">.</span>
      </span>
    </Link>
  );
}
