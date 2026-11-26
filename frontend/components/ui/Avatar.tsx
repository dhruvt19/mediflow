import { cx } from "@/lib/cx";
import { initialsOf } from "@/lib/initials";

/**
 * Initials disc for a person. Decorative: the name is always rendered as
 * text next to it, so the avatar itself is hidden from assistive tech.
 */
export function Avatar({
  name,
  size = "md",
  className,
}: {
  name: string;
  size?: "md" | "lg";
  className?: string;
}) {
  return (
    <span className={cx("avatar", size === "lg" && "avatar-lg", className)} aria-hidden="true">
      {initialsOf(name)}
    </span>
  );
}
