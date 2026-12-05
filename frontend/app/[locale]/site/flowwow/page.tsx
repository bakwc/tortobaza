"use client";

import { FlowwowSettingsPanel } from "@/components/site/FlowwowSettingsPanel";
import { SiteShell } from "@/components/site/SiteShell";

export default function SiteFlowwowPage() {
  return (
    <SiteShell section="flowwow">
      <FlowwowSettingsPanel />
    </SiteShell>
  );
}
