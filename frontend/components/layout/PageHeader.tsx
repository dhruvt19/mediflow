import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

/**
 * Standard page header: an optional section icon, the title, one line of
 * context, and the page's primary actions. Every workspace page starts with
 * this so hierarchy and action placement are predictable.
 */
export function PageHeader({
  title,
  description,
  actions,
  icon: Icon,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  icon?: LucideIcon;
}) {
  return (
    <div className="page-head">
      <div className="page-head-main">
        {Icon && (
          <span className="page-icon" aria-hidden="true">
            <Icon size={20} strokeWidth={1.9} />
          </span>
        )}
        <div>
          <h1 className="page-title">{title}</h1>
          {description && <p className="page-sub">{description}</p>}
        </div>
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}
