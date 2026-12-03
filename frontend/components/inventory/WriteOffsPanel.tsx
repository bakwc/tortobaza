"use client";

import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { GroupPicker } from "@/components/crm/GroupPicker";
import {
  ComponentLinesEditor,
  componentOptions,
  componentRef,
  draftFromLine,
  newDraftKey,
  type ComponentLineDraft,
} from "@/components/menu/ComponentLinesEditor";
import { EditorDialog } from "@/components/menu/EditorDialog";
import { SearchSelect } from "@/components/menu/SearchSelect";
import { useCan } from "@/hooks/useAuth";
import {
  Card,
  CardTitle,
  ErrorText,
  Field,
  NativeSelect,
  QueryState,
  formatMoney,
  formatQuantity,
} from "@/components/menu/ui";
import { useIngredients, useSemiProducts, useTechCards, useWriteOffReasons, useWriteOffs } from "@/hooks/useStock";
import { usePathname, useRouter } from "@/i18n/navigation";
import type { TechCard, WriteOff, WriteOffBody } from "@/lib/api/types";
import type { CrmItemModifierDraft } from "@/lib/crmItems";
import { getTbilisiTodayIsoDate } from "@/lib/format";

type FinishedLineDraft = {
  key: string;
  tech_card: string;
  weight_kg: string;
  modifiers: CrmItemModifierDraft[];
  quantity: string;
};

type WriteOffDraft = {
  date: string;
  reason: string;
  comment: string;
  lines: ComponentLineDraft[];
  finished: FinishedLineDraft[];
};

function emptyFinishedLine(): FinishedLineDraft {
  return { key: newDraftKey(), tech_card: "", weight_kg: "", modifiers: [], quantity: "1" };
}

function draftFrom(row: WriteOff | null): WriteOffDraft {
  if (row === null) {
    return { date: getTbilisiTodayIsoDate(), reason: "", comment: "", lines: [], finished: [] };
  }
  return {
    date: row.date,
    reason: String(row.reason),
    comment: row.comment,
    lines: row.lines
      .filter((line) => line.tech_card === null)
      .map((line) => draftFromLine({ ...line, quantity_unit: line.unit })),
    finished: row.lines
      .filter((line) => line.tech_card !== null)
      .map((line) => ({
        key: newDraftKey(),
        tech_card: String(line.tech_card),
        weight_kg: line.weight_kg ?? "",
        modifiers: line.modifiers.map((modifier) => ({
          modifier: modifier.modifier,
          quantity: String(modifier.quantity),
        })),
        quantity: String(Number(line.quantity)),
      })),
  };
}

function finishedLineBody(line: FinishedLineDraft, card: TechCard | undefined): WriteOffBody["lines"][number] {
  return {
    ingredient: null,
    semi_product: null,
    tech_card: Number(line.tech_card),
    weight_kg: card?.kind === "weighted" ? line.weight_kg.replace(",", ".") : null,
    modifiers: line.modifiers.map((row) => {
      const group = card?.modifier_groups.find((item) => item.modifiers.some((modifier) => modifier.id === row.modifier));
      return {
        modifier: row.modifier,
        quantity: group !== undefined && !group.has_quantity ? 1 : Number(row.quantity),
      };
    }),
    quantity: line.quantity.replace(",", "."),
  };
}

export function WriteOffsPanel() {
  const t = useTranslations("stock");
  const tForms = useTranslations("forms");
  const canEdit = useCan("edit_inventory");
  const units = useTranslations("stock.units");
  const writeOffs = useWriteOffs();
  const reasons = useWriteOffReasons();
  const ingredients = useIngredients();
  const semiProducts = useSemiProducts();
  const techCards = useTechCards();
  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const focusedWriteOffId = searchParams.get("write_off");
  const openedWriteOff = useRef<string | null>(null);
  const [editing, setEditing] = useState<WriteOff | null>(null);
  const [draft, setDraft] = useState<WriteOffDraft | null>(null);
  const [newReason, setNewReason] = useState("");
  const cards = techCards.list.data ?? [];

  const options = componentOptions(
    ingredients.list.data ?? [],
    semiProducts.list.data ?? [],
    "all",
    t("ingredient"),
    t("semiProduct"),
  );

  const open = (row: WriteOff | null) => {
    writeOffs.save.reset();
    writeOffs.remove.reset();
    setEditing(row);
    setDraft(draftFrom(row));
  };
  const close = () => {
    setDraft(null);
    if (searchParams.get("write_off") !== null) {
      router.replace(pathname, { scroll: false });
    }
  };

  useEffect(() => {
    if (focusedWriteOffId === null) {
      openedWriteOff.current = null;
      return;
    }
    if (writeOffs.list.isLoading || openedWriteOff.current === focusedWriteOffId) return;
    const row = (writeOffs.list.data ?? []).find((item) => String(item.id) === focusedWriteOffId);
    if (row === undefined) return;
    openedWriteOff.current = focusedWriteOffId;
    open(row);
  }, [focusedWriteOffId, writeOffs.list.isLoading, writeOffs.list.data]);

  return (
    <div className="grid gap-6">
      <Card>
        <div className="flex items-center justify-between gap-3">
          <CardTitle>{t("inventory.writeOffs")}</CardTitle>
          {canEdit ? (
          <Button type="button" size="sm" onClick={() => open(null)}>
            <Plus className="mr-1 h-4 w-4" />
            {t("add")}
          </Button>
          ) : null}
        </div>
        <QueryState isLoading={writeOffs.list.isLoading} isError={writeOffs.list.isError}>
          <div className="mt-4 grid gap-2">
            {(writeOffs.list.data ?? []).map((row) => (
              <button
                key={row.id}
                type="button"
                onClick={() => open(row)}
                className="rounded-2xl border border-[var(--line)] px-4 py-3 text-left hover:bg-[var(--cream)]"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium text-[var(--ink)]">
                    {row.date} · {row.reason_name}
                  </span>
                  {row.total_cost !== undefined ? (
                    <span className="text-sm font-semibold">{formatMoney(row.total_cost)}</span>
                  ) : null}
                </div>
                <p className="mt-1 text-sm text-[var(--muted-2)]">
                  {row.lines.map((line) => `${line.name} ${formatQuantity(line.quantity)} ${units(line.unit)}`).join(", ")}
                </p>
              </button>
            ))}
          </div>
        </QueryState>
      </Card>

      <Card>
        <CardTitle>{t("writeOffReasons")}</CardTitle>
        <div className="mt-4 flex flex-wrap gap-2">
          {(reasons.list.data ?? []).map((row) => (
            <span
              key={row.id}
              className="inline-flex items-center gap-1 rounded-full border border-[var(--line)] px-3 py-1 text-sm"
            >
              {row.name}
              <button
                type="button"
                aria-label={t("delete")}
                onClick={() => reasons.remove.mutate(row.id)}
                className="text-[var(--muted-2)] hover:text-[var(--danger)]"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </span>
          ))}
        </div>
        <form
          className="mt-4 flex gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            reasons.save.mutate({ id: null, body: { name: newReason } }, { onSuccess: () => setNewReason("") });
          }}
        >
          <Input
            required
            value={newReason}
            placeholder={t("newReason")}
            onChange={(event) => setNewReason(event.target.value)}
          />
          <Button type="submit" disabled={reasons.save.isPending}>
            {t("add")}
          </Button>
        </form>
        <div className="mt-2">
          <ErrorText error={reasons.save.error ?? reasons.remove.error} />
        </div>
      </Card>

      {draft ? (
        <EditorDialog
          open
          onOpenChange={(value) => (value ? null : close())}
          onCancel={null}
          title={editing === null ? t("newWriteOff") : `${editing.reason_name} · ${editing.date}`}
          pending={writeOffs.save.isPending}
          error={writeOffs.save.error ?? writeOffs.remove.error}
          submitLabel={canEdit ? t("save") : null}
          onSubmit={() =>
            writeOffs.save.mutate(
              {
                id: editing ? editing.id : null,
                body: {
                  date: draft.date,
                  reason: Number(draft.reason),
                  comment: draft.comment,
                  lines: [
                    ...draft.lines.map((line) => {
                      const ref = componentRef(line.component);
                      return {
                        ingredient: ref.ingredient,
                        semi_product: ref.semi_product,
                        tech_card: null,
                        weight_kg: null,
                        modifiers: [],
                        quantity: line.quantity.replace(",", "."),
                      };
                    }),
                    ...draft.finished.map((line) =>
                      finishedLineBody(
                        line,
                        cards.find((card) => String(card.id) === line.tech_card),
                      ),
                    ),
                  ],
                },
              },
              { onSuccess: close },
            )
          }
          onDelete={canEdit && editing !== null ? () => writeOffs.remove.mutate(editing.id, { onSuccess: close }) : null}
          deletePending={writeOffs.remove.isPending}
          headerAction={null}
          below={null}
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("date")}>
              <Input
                type="date"
                required
                value={draft.date}
                onChange={(event) => setDraft({ ...draft, date: event.target.value })}
              />
            </Field>
            <Field label={t("reason")}>
              <NativeSelect
                required
                value={draft.reason}
                onChange={(event) => setDraft({ ...draft, reason: event.target.value })}
              >
                <option value="">{t("chooseReason")}</option>
                {(reasons.list.data ?? []).map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.name}
                  </option>
                ))}
              </NativeSelect>
            </Field>
            <Field label={t("comment")} className="sm:col-span-2">
              <Textarea value={draft.comment} onChange={(event) => setDraft({ ...draft, comment: event.target.value })} />
            </Field>
          </div>
          <CardTitle>{t("lines")}</CardTitle>
          <ComponentLinesEditor
            lines={draft.lines}
            onChange={(lines) => setDraft({ ...draft, lines })}
            options={options}
            extraColumn={null}
            quantityLabel={t("quantity")}
            chooseQuantityUnit={false}
            linePrice={null}
            onCreateSuggestion={null}
            onCreateIngredient={null}
            suggestionPending={false}
            keepSelectedOnDigit={false}
            quantityRequired={true}
            showTotalWeight={false}
            pieceGrams={null}
          />
          <CardTitle>{t("finishedGood")}</CardTitle>
          {draft.finished.map((line, index) => {
            const card = cards.find((row) => String(row.id) === line.tech_card);
            return (
              <div
                key={line.key}
                data-field-group={tForms("rowNumber", { number: index + 1 })}
                data-error-list="lines"
                className="grid gap-3 rounded-2xl border border-[var(--line)] p-3"
              >
                <div className="grid gap-3 sm:grid-cols-[1fr_8rem_6rem_auto]">
                  <Field label={t("techCard")}>
                    <SearchSelect
                      options={cards
                        .filter((row) => row.is_active || String(row.id) === line.tech_card)
                        .map((row) => ({ value: String(row.id), label: row.name }))}
                      value={line.tech_card}
                      onChange={(tech_card) =>
                        setDraft({
                          ...draft,
                          finished: draft.finished.map((row) =>
                            row.key === line.key ? { ...row, tech_card, modifiers: [], weight_kg: "" } : row,
                          ),
                        })
                      }
                      placeholder={t("chooseComponent")}
                      required={true}
                      name="tech_card"
                      className=""
                      onCreate={null}
                      createPending={false}
                      keepSelectedOnDigit={false}
                    />
                  </Field>
                  {card?.kind === "weighted" ? (
                    <Field label={t("weightKg")}>
                      <Input
                        name="weight_kg"
                        required
                        inputMode="decimal"
                        value={line.weight_kg}
                        onChange={(event) =>
                          setDraft({
                            ...draft,
                            finished: draft.finished.map((row) =>
                              row.key === line.key ? { ...row, weight_kg: event.target.value } : row,
                            ),
                          })
                        }
                      />
                    </Field>
                  ) : (
                    <span />
                  )}
                  <Field label={t("pieces")}>
                    <Input
                      name="quantity"
                      required
                      inputMode="numeric"
                      value={line.quantity}
                      onChange={(event) =>
                        setDraft({
                          ...draft,
                          finished: draft.finished.map((row) =>
                            row.key === line.key ? { ...row, quantity: event.target.value } : row,
                          ),
                        })
                      }
                    />
                  </Field>
                  <div className="flex items-end">
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label={t("removeLine")}
                      onClick={() =>
                        setDraft({ ...draft, finished: draft.finished.filter((row) => row.key !== line.key) })
                      }
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </div>
                </div>
                {card && card.modifier_groups.length > 0 ? (
                  <div className="grid gap-3">
                    {card.modifier_groups.map((group) => (
                      <GroupPicker
                        key={group.group}
                        group={group}
                        selected={line.modifiers}
                        modifierPrice={() => null}
                        onChange={(modifiers) =>
                          setDraft({
                            ...draft,
                            finished: draft.finished.map((row) => (row.key === line.key ? { ...row, modifiers } : row)),
                          })
                        }
                      />
                    ))}
                  </div>
                ) : null}
              </div>
            );
          })}
          <div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setDraft({ ...draft, finished: [...draft.finished, emptyFinishedLine()] })}
            >
              <Plus className="mr-1 h-4 w-4" />
              {t("addLine")}
            </Button>
          </div>
        </EditorDialog>
      ) : null}
    </div>
  );
}
