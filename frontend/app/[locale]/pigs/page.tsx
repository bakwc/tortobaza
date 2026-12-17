"use client";

import { CrmAuthGate } from "@/components/crm/CrmAuthGate";

export default function PigsPage() {
  return (
    <CrmAuthGate>
      <iframe src="/pigs/index.html" className="fixed inset-0 h-full w-full border-0" title="pigs" />
    </CrmAuthGate>
  );
}
