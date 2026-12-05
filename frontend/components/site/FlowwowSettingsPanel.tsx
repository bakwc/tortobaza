"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardTitle, Field, QueryState } from "@/components/menu/ui";
import { useCan } from "@/hooks/useAuth";
import { useSiteFlowwowSettings } from "@/hooks/useSite";

export function FlowwowSettingsPanel() {
  const t = useTranslations("site");
  const canEdit = useCan("edit_catalog");
  const settings = useSiteFlowwowSettings();
  const [markup, setMarkup] = useState<string | null>(null);
  const value = markup ?? settings.query.data?.markup_percent ?? "";

  return (
    <Card>
      <CardTitle>{t("flowwowSettings")}</CardTitle>
      <QueryState isLoading={settings.query.isLoading} isError={settings.query.isError}>
        <form
          className="mt-4 grid max-w-xs gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            settings.save.mutate({ markup_percent: value });
          }}
        >
          <Field label={t("flowwowMarkup")}>
            <Input
              inputMode="decimal"
              value={value}
              disabled={!canEdit}
              onChange={(event) => setMarkup(event.target.value)}
            />
          </Field>
          {canEdit ? (
            <Button type="submit" disabled={settings.save.isPending}>
              {settings.save.isPending ? <Spinner className="h-4 w-4" /> : t("save")}
            </Button>
          ) : null}
        </form>
      </QueryState>
    </Card>
  );
}
