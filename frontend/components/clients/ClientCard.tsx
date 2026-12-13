"use client";

import { useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";
import { Cake } from "lucide-react";
import { SectionShell, type SectionTab } from "@/components/menu/SectionShell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { useCan } from "@/hooks/useAuth";
import { useCrmClient, usePatchCrmClient } from "@/hooks/useClients";
import { Link } from "@/i18n/navigation";
import { CRM_ORDER_STATUS_MESSAGE_KEYS, crmOrderStatusTone } from "@/lib/crmStatus";
import { formatAmount } from "@/lib/format";
import { cn } from "@/lib/utils";

function localeTag(locale: string): string {
  if (locale === "ka") return "ka-GE";
  if (locale === "ru") return "ru-RU";
  return "en-GB";
}

function formatOrderDate(iso: string, locale: string): string {
  const [year, month, day] = iso.split("-");
  return new Intl.DateTimeFormat(localeTag(locale), {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(Number(year), Number(month) - 1, Number(day))));
}

export function ClientCard({ id }: { id: number }) {
  const t = useTranslations("clients");
  const tabs: SectionTab[] = [{ key: "clients", href: "/clients", label: t("title") }];
  return (
    <SectionShell active="clients" permission="view_clients" tabs={tabs}>
      <ClientCardContent id={id} />
    </SectionShell>
  );
}

function ClientCardContent({ id }: { id: number }) {
  const t = useTranslations("clients");
  const tCrm = useTranslations("crm");
  const locale = useLocale();
  const canEdit = useCan("edit_clients");
  const query = useCrmClient(id, true);
  const patch = usePatchCrmClient(id);
  const [name, setName] = useState<string | null>(null);
  const [nickname, setNickname] = useState<string | null>(null);
  const [phones, setPhones] = useState<string | null>(null);
  const [notes, setNotes] = useState<string | null>(null);

  if (query.isPending) {
    return (
      <div className="flex justify-center py-16">
        <Spinner className="h-6 w-6 text-[var(--brand)]" />
      </div>
    );
  }
  if (query.isError || query.data === undefined) {
    return <p className="text-sm text-[var(--ink)]">{t("loadError")}</p>;
  }

  const client = query.data;
  const nameValue = name ?? client.name;
  const nicknameValue = nickname ?? client.nickname;
  const phonesValue = phones ?? client.phones.join("\n");
  const notesValue = notes ?? client.notes;

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    patch.mutate({
      name: nameValue,
      nickname: nicknameValue,
      phones: phonesValue
        .split("\n")
        .map((value) => value.trim())
        .filter((value) => value !== ""),
      notes: notesValue,
    });
  };

  return (
    <div className="grid gap-6">
      <Link href="/clients" className="text-sm font-medium text-[var(--brand)]">
        {t("back")}
      </Link>
      <form onSubmit={onSubmit} className="grid gap-4 rounded-3xl border border-[var(--line)] bg-white p-6">
        <label className="grid gap-1 text-sm text-[var(--ink)]">
          {t("name")}
          <Input value={nameValue} onChange={(event) => setName(event.target.value)} disabled={!canEdit} />
        </label>
        <label className="grid gap-1 text-sm text-[var(--ink)]">
          {t("nickname")}
          <Input
            value={nicknameValue}
            onChange={(event) => setNickname(event.target.value)}
            disabled={!canEdit}
          />
        </label>
        <label className="grid gap-1 text-sm text-[var(--ink)]">
          {t("phones")}
          <Textarea
            value={phonesValue}
            onChange={(event) => setPhones(event.target.value)}
            disabled={!canEdit}
          />
        </label>
        <label className="grid gap-1 text-sm text-[var(--ink)]">
          {t("notes")}
          <Textarea
            value={notesValue}
            onChange={(event) => setNotes(event.target.value)}
            disabled={!canEdit}
          />
        </label>
        {client.names.length > 0 ? (
          <p className="text-sm text-[var(--ink)]">
            <span className="text-[var(--ink)]/60">{t("names")}: </span>
            {client.names.join(", ")}
          </p>
        ) : null}
        {client.nicknames.length > 0 ? (
          <p className="text-sm text-[var(--ink)]">
            <span className="text-[var(--ink)]/60">{t("nicknames")}: </span>
            {client.nicknames.join(", ")}
          </p>
        ) : null}
        {canEdit ? (
          <Button type="submit" size="sm" disabled={patch.isPending}>
            {t("save")}
          </Button>
        ) : null}
      </form>
      <section className="grid gap-3">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-[var(--ink)]/50">{t("history")}</h2>
        <div className="divide-y divide-[var(--line)] overflow-hidden rounded-3xl border border-[var(--line)] bg-white">
          {client.orders.map((order) => {
            const tone = crmOrderStatusTone(order.status);
            return (
              <Link
                key={order.id}
                href={`/crm?date=${order.date}&order=${order.id}`}
                className="flex h-14 items-center gap-3 overflow-hidden px-4 hover:bg-[var(--cream-soft)]"
              >
                <span className="flex h-10 w-10 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-[var(--cream)]">
                  {order.image ? (
                    <img
                      src={order.image.src}
                      srcSet={order.image.srcset}
                      sizes="40px"
                      alt=""
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <Cake className="h-4 w-4 text-[var(--ink)]/40" />
                  )}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium leading-5 text-[var(--ink)]">
                    {formatOrderDate(order.date, locale)} · #{order.id}
                  </span>
                  <span className="block truncate text-xs leading-4 text-[var(--ink)]/60">
                    {order.filling ? `${order.weight} · ${order.filling}` : order.weight}
                  </span>
                </span>
                <span className="flex shrink-0 flex-col items-end gap-1">
                  {order.total !== null ? (
                    <span className="text-sm font-semibold leading-none text-[var(--ink)]">
                      {formatAmount(order.total)} ₾
                    </span>
                  ) : null}
                  <span
                    className={cn(
                      "whitespace-nowrap rounded-full px-2 py-0.5 text-[10px] font-semibold leading-none",
                      tone.chip,
                    )}
                  >
                    {tCrm(CRM_ORDER_STATUS_MESSAGE_KEYS[order.status])}
                  </span>
                </span>
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}
