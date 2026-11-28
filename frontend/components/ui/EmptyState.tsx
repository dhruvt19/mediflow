import { Inbox, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

/**
 * Empty state contract: what is empty, why, and what the user can do next.
 * Never a bare "No data".
 */
export function EmptyState({
  title,
  body,
  action,
  icon: Icon = Inbox,
}: {
  title: string;
  body?: string;
  action?: ReactNode;
  icon?: LucideIcon;
}) {
  return (
    <div className="empty-state">
      <span className="empty-state-icon" aria-hidden="true">
        <Icon size={20} strokeWidth={1.8} />
      </span>
      <p className="empty-state-title">{title}</p>
      {body && <p className="empty-state-body">{body}</p>}
      {action && <div className="empty-state-action">{action}</div>}
    </div>
  );
}
