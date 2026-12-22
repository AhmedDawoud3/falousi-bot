import type { ReactNode } from "react";
import { Panel } from "@/ui/ui";

export interface SettingsRowProps {
  title: ReactNode;
  description?: ReactNode;
  panelClassName?: string;
  children: ReactNode;
}

export function SettingsRow({
  title,
  description,
  panelClassName = "",
  children,
}: SettingsRowProps) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 lg:gap-8 py-6 border-b border-rule last:border-b-0 items-start">
      <div className="lg:col-span-5 space-y-1">
        <h2 className="text-[15px] font-semibold text-ink">{title}</h2>
        {description && <p className="text-[13px] text-muted leading-relaxed">{description}</p>}
      </div>
      <div className="lg:col-span-7 min-w-0">
        <Panel className={panelClassName}>{children}</Panel>
      </div>
    </div>
  );
}
