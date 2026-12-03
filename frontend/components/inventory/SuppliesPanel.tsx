"use client";

import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { usePathname, useRouter } from "@/i18n/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Package, Plus, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { FinanceAuthGate } from "@/components/finance/FinanceAuthGate";
import { newDraftKey } from "@/components/menu/ComponentLinesEditor";
import { SearchSelect } from "@/components/menu/SearchSelect";
import { EditorDialog } from "@/components/menu/EditorDialog";
import {
  CardTitle,
  ErrorText,
  Field,
  NativeSelect,
  QueryState,
  formatMoney,
  formatQuantity,
} from "@/components/menu/ui";
import {
  RsgeChip,
  RsgeDayHeader,
  RsgeDocumentRow,
  groupRsgeByDate,
  rsgeMonth,
  rsgeTone,
  sumGel,
  type RsgeColumn,
} from "@/components/rsge/RsgeDocumentRow";
import { WaybillIngredientDialog } from "@/components/rsge/WaybillIngredientDialog";
import { WaybillPriceChange } from "@/components/rsge/WaybillPriceChange";
import { formatCrmCompactDate, formatMoney as formatGel } from "@/lib/format";
import { useCan } from "@/hooks/useAuth";
import { useFinanceAccounts } from "@/hooks/useFinanceTransactions";
import { useIngredients, useSuppliers, useSupplies, useSupplyReceiptUpload, useSupplyTransactions } from "@/hooks/useStock";
import type { MenuUnit, Supply, SupplyReceipt, SupplyTransaction } from "@/lib/api/types";
import { getTbilisiTodayIsoDate } from "@/lib/format";

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

type SupplyLineDraft = {
  key: string;
  ingredient: string;
  quantity: string;
  total: string;
  hint: string;
  suggestedName: string;
  suggestedUnit: MenuUnit | null;
};

type ReceiptPreview = { id: number; image: string };

type ReceiptMismatch = { receiptId: number; total: string; lines: string };

type SupplyDraft = {
  date: string;
  supplier: number | null;
  financial_transactions: number[];
  paymentAccountId: string;
  paymentAmount: string;
  paymentDescription: string;
  comment: string;
  lines: SupplyLineDraft[];
  receipts: ReceiptPreview[];
  mismatches: ReceiptMismatch[];
};

function emptyLine(): SupplyLineDraft {
  return {
    key: newDraftKey(),
    ingredient: "",
    quantity: "",
    total: "",
    hint: "",
    suggestedName: "",
    suggestedUnit: null,
  };
}

function draftFrom(row: Supply | null): SupplyDraft {
  if (row === null) {
    return {
      date: getTbilisiTodayIsoDate(),
      supplier: null,
      financial_transactions: [],
      paymentAccountId: "",
      paymentAmount: "",
      paymentDescription: "",
      comment: "",
      lines: [],
      receipts: [],
      mismatches: [],
    };
  }
  return {
    date: row.date,
    supplier: row.supplier,
    financial_transactions: row.financial_transactions.map((transaction) => transaction.id),
    paymentAccountId: "",
    paymentAmount: "",
    paymentDescription: "",
    comment: row.comment,
    lines: row.lines.map((line) => ({
      key: newDraftKey(),
      ingredient: String(line.ingredient),
      quantity: line.quantity,
      total: line.total,
      hint: "",
      suggestedName: "",
      suggestedUnit: null,
    })),
    receipts: row.receipts.map((receipt) => ({ id: receipt.id, image: receipt.image })),
    mismatches: [],
  };
}

function applyReceipt(draft: SupplyDraft, receipt: SupplyReceipt, dateEdited: boolean): SupplyDraft {
  const recognized = receipt.recognized;
  const added = recognized.lines.map((line) => ({
    key: newDraftKey(),
    ingredient: line.ingredient_id === null ? "" : String(line.ingredient_id),
    quantity: line.quantity,
    total: line.total,
    hint: `${line.name_ru} · ${line.original_name}`,
    suggestedName: line.name_ru,
    suggestedUnit: line.unit,
  }));
  const linesSum = added.reduce((sum, line) => sum + Number(decimal(line.total) || "0"), 0);
  const mismatches = [...draft.mismatches];
  if (recognized.is_itemized && Math.abs(linesSum - Number(recognized.total)) >= 0.01) {
    mismatches.push({ receiptId: receipt.id, total: recognized.total, lines: linesSum.toFixed(2) });
  }
  return {
    ...draft,
    date: !dateEdited && ISO_DATE.test(recognized.date) ? recognized.date : draft.date,
    supplier: draft.supplier === null ? recognized.supplier : draft.supplier,
    receipts: [...draft.receipts, { id: receipt.id, image: receipt.image }],
    lines: [...draft.lines, ...added],
    mismatches,
  };
}

function decimal(value: string): string {
  return value.replace(",", ".");
}

function transactionLabel(row: SupplyTransaction): string {
  return `${row.date} · ${formatMoney(row.amount)} · ${row.counterparty_name || row.description} · ${row.account_name}`;
}

function SupplyEditor({ supply, onClose }: { supply: Supply | null; onClose: () => void }) {
  const t = useTranslations("stock");
  const tForms = useTranslations("forms");
  const canEdit = useCan("view_costs");
  const canEditFinance = useCan("edit_finance");
  const units = useTranslations("stock.units");
  const supplies = useSupplies();
  const suppliers = useSuppliers();
  const ingredients = useIngredients();
  const transactions = useSupplyTransactions(supply ? supply.id : null);
  const canCreatePayment = supply === null && canEditFinance;
  const accounts = useFinanceAccounts(canCreatePayment, "business");
  const receiptUpload = useSupplyReceiptUpload();
  const fileInput = useRef<HTMLInputElement>(null);
  const dateEdited = useRef(supply !== null);
  const paymentAmountEdited = useRef(false);
  const [draft, setDraft] = useState<SupplyDraft>(() => draftFrom(supply));
  const [newSupplier, setNewSupplier] = useState("");
  const [showNewPayment, setShowNewPayment] = useState(false);
  const [creating, setCreating] = useState<{ key: string; name: string; unit: MenuUnit } | null>(null);

  const updateLine = (key: string, patch: Partial<SupplyLineDraft>) =>
    setDraft((prev) => ({ ...prev, lines: prev.lines.map((line) => (line.key === key ? { ...line, ...patch } : line)) }));

  const uploadFiles = (files: File[]) => {
    const [file, ...rest] = files;
    if (file === undefined) {
      return;
    }
    receiptUpload.mutate(file, {
      onSuccess: (receipt) => {
        setDraft((prev) => applyReceipt(prev, receipt, dateEdited.current));
        uploadFiles(rest);
      },
    });
  };

  const total = draft.lines.reduce((sum, line) => sum + Number(decimal(line.total) || "0"), 0);
  const paymentAmount = paymentAmountEdited.current ? draft.paymentAmount : total.toFixed(2);
  const newPayment =
    canCreatePayment && draft.paymentAccountId !== "" ? Math.abs(Number(decimal(paymentAmount) || "0")) : 0;
  const rows = transactions.data ?? [];
  const linked = rows.filter((row) => draft.financial_transactions.includes(row.id));
  const unselected = rows.filter((row) => !draft.financial_transactions.includes(row.id));
  const linkedAmount = linked.reduce((sum, row) => sum + Math.abs(Number(row.amount)), 0) + newPayment;
  const mismatch = (linked.length > 0 || newPayment > 0) && Math.abs(linkedAmount - total) >= 0.01;

  return (
    <>
    <EditorDialog
      open
      onOpenChange={(value) => {
        if (!value && creating === null) onClose();
      }}
      onCancel={null}
      title={supply === null ? t("newSupply") : `${t("inventory.supplies")} · ${supply.date}`}
      pending={supplies.save.isPending}
      error={supplies.save.error ?? supplies.remove.error}
      submitLabel={canEdit ? t("save") : null}
      onSubmit={() =>
        supplies.save.mutate(
          {
            id: supply ? supply.id : null,
            body: {
              date: draft.date,
              supplier: draft.supplier,
              financial_transactions: draft.financial_transactions,
              new_financial_transaction:
                canCreatePayment && draft.paymentAccountId !== ""
                  ? {
                      account_id: Number(draft.paymentAccountId),
                      amount: decimal(paymentAmount),
                      description: draft.paymentDescription,
                    }
                  : null,
              comment: draft.comment,
              receipts: draft.receipts.map((receipt) => receipt.id),
              lines: draft.lines.map((line) => ({
                ingredient: Number(line.ingredient),
                quantity: decimal(line.quantity),
                total: decimal(line.total),
              })),
            },
          },
          { onSuccess: onClose },
        )
      }
      onDelete={canEdit && supply !== null ? () => supplies.remove.mutate(supply.id, { onSuccess: onClose }) : null}
      deletePending={supplies.remove.isPending}
      headerAction={null}
      below={null}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("date")}>
          <Input
            type="date"
            required
            value={draft.date}
            onChange={(event) => {
              dateEdited.current = true;
              setDraft({ ...draft, date: event.target.value });
            }}
          />
        </Field>
        <Field label={t("supplier")}>
          <NativeSelect
            value={draft.supplier ?? ""}
            onChange={(event) =>
              setDraft({ ...draft, supplier: event.target.value === "" ? null : Number(event.target.value) })
            }
          >
            <option value="">—</option>
            {(suppliers.list.data ?? []).map((row) => (
              <option key={row.id} value={row.id}>
                {row.name}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <div className="flex gap-2 sm:col-span-2">
          <Input
            value={newSupplier}
            placeholder={t("newSupplier")}
            onChange={(event) => setNewSupplier(event.target.value)}
          />
          <Button
            type="button"
            variant="outline"
            disabled={newSupplier.trim() === "" || suppliers.save.isPending}
            onClick={() =>
              suppliers.save.mutate(
                { id: null, body: { name: newSupplier.trim(), phone: "", comment: "" } },
                {
                  onSuccess: (created) => {
                    setNewSupplier("");
                    setDraft((prev) => ({ ...prev, supplier: created.id }));
                  },
                },
              )
            }
          >
            {t("add")}
          </Button>
        </div>
        <ErrorText error={suppliers.save.error} />
        <div className="flex flex-col gap-2 sm:col-span-2">
          <span className="text-xs font-medium uppercase tracking-wide text-[var(--ink)]/60">{t("bankTransaction")}</span>
          {linked.length > 0 ? (
            <div className="flex flex-wrap gap-2">
              {linked.map((row) => (
                <span
                  key={row.id}
                  className="inline-flex items-center gap-1 rounded-full bg-violet-100 px-3 py-1 text-sm text-violet-900"
                >
                  {transactionLabel(row)}
                  <button
                    type="button"
                    aria-label={transactionLabel(row)}
                    className="rounded-full p-0.5 hover:bg-violet-200"
                    onClick={() =>
                      setDraft({
                        ...draft,
                        financial_transactions: draft.financial_transactions.filter((id) => id !== row.id),
                      })
                    }
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </span>
              ))}
            </div>
          ) : null}
          {unselected.length > 0 ? (
            <SearchSelect
              options={unselected.map((row) => ({ value: String(row.id), label: transactionLabel(row) }))}
              value=""
              onChange={(value) =>
                setDraft({
                  ...draft,
                  financial_transactions: [...draft.financial_transactions, Number(value)],
                })
              }
              placeholder={t("searchBankTransaction")}
              required={false}
              name={null}
              className=""
              onCreate={null}
              createPending={false}
              keepSelectedOnDigit={false}
            />
          ) : rows.length === 0 ? (
            <p className="text-sm text-[var(--muted-2)]">{t("noBankTransaction")}</p>
          ) : null}
          {canCreatePayment ? (
            <div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  if (showNewPayment) {
                    paymentAmountEdited.current = false;
                    setDraft((prev) => ({
                      ...prev,
                      paymentAccountId: "",
                      paymentAmount: "",
                      paymentDescription: "",
                    }));
                    setShowNewPayment(false);
                    return;
                  }
                  setShowNewPayment(true);
                }}
              >
                {t("newPayment")}
              </Button>
            </div>
          ) : null}
          {canCreatePayment && showNewPayment ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("paymentAccount")}>
                <NativeSelect
                  value={draft.paymentAccountId}
                  onChange={(event) => {
                    if (event.target.value === "") {
                      paymentAmountEdited.current = false;
                      setDraft({
                        ...draft,
                        paymentAccountId: "",
                        paymentAmount: "",
                        paymentDescription: "",
                      });
                      setShowNewPayment(false);
                      return;
                    }
                    setDraft({ ...draft, paymentAccountId: event.target.value });
                  }}
                >
                  <option value="">{t("chooseAccount")}</option>
                  {(accounts.data ?? []).map((account) => (
                    <option key={account.id} value={account.id}>
                      {account.name} ({account.currency})
                    </option>
                  ))}
                </NativeSelect>
              </Field>
              <Field label={t("paymentAmount")}>
                <Input
                  inputMode="decimal"
                  value={paymentAmount}
                  onChange={(event) => {
                    paymentAmountEdited.current = true;
                    setDraft({ ...draft, paymentAmount: event.target.value });
                  }}
                />
              </Field>
              <Field label={t("paymentDescription")} className="sm:col-span-2">
                <Input
                  value={draft.paymentDescription}
                  onChange={(event) => setDraft({ ...draft, paymentDescription: event.target.value })}
                />
              </Field>
              <ErrorText error={accounts.error} />
            </div>
          ) : null}
        </div>
        <Field label={t("comment")} className="sm:col-span-2">
          <Textarea value={draft.comment} onChange={(event) => setDraft({ ...draft, comment: event.target.value })} />
        </Field>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <CardTitle>{t("lines")}</CardTitle>
        <div>
          <input
            ref={fileInput}
            type="file"
            multiple
            accept="image/*"
            className="hidden"
            onChange={(event) => {
              const files = event.target.files === null ? [] : Array.from(event.target.files);
              event.target.value = "";
              if (files.length > 0) {
                uploadFiles(files);
              }
            }}
          />
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={receiptUpload.isPending}
            onClick={() => fileInput.current?.click()}
          >
            {receiptUpload.isPending ? <Spinner className="mr-1 h-4 w-4" /> : null}
            {receiptUpload.isPending ? t("recognizingReceipt") : t("uploadReceipt")}
          </Button>
        </div>
      </div>
      <ErrorText error={receiptUpload.error} />
      {draft.receipts.length > 0 ? (
        <div className="flex flex-wrap gap-3">
          {draft.receipts.map((receipt) => (
            <div key={receipt.id} className="relative">
              <a href={receipt.image} target="_blank" rel="noreferrer">
                <img src={receipt.image} alt="" className="h-28 w-28 rounded-xl object-cover" />
              </a>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label={t("removeReceipt")}
                className="absolute right-1 top-1 bg-white/90"
                onClick={() =>
                  setDraft((prev) => ({
                    ...prev,
                    receipts: prev.receipts.filter((row) => row.id !== receipt.id),
                    mismatches: prev.mismatches.filter((row) => row.receiptId !== receipt.id),
                  }))
                }
              >
                <Trash2 className="h-4 w-4" />
              </Button>
            </div>
          ))}
        </div>
      ) : null}
      {draft.mismatches.map((row) => (
        <p key={row.receiptId} className="text-sm font-semibold text-amber-700">
          {t("receiptTotalDiffers", { total: formatMoney(row.total), lines: formatMoney(row.lines) })}
        </p>
      ))}
      <div className="grid gap-2">
        {draft.lines.map((line, index) => {
          const ingredient = (ingredients.list.data ?? []).find((row) => String(row.id) === line.ingredient);
          const suggestedUnit = line.suggestedUnit;
          return (
            <div
              key={line.key}
              data-field-group={tForms("rowNumber", { number: index + 1 })}
              data-error-list="lines"
              className="grid gap-2 border-t border-[var(--line)] pt-3"
            >
              <div className="grid grid-cols-[1fr_auto] gap-2 sm:grid-cols-[1fr_9rem_9rem_auto]">
                <SearchSelect
                  options={(ingredients.list.data ?? [])
                    .filter((row) => row.is_active || String(row.id) === line.ingredient)
                    .map((row) => ({ value: String(row.id), label: row.name }))}
                  value={line.ingredient}
                  onChange={(ingredient) => updateLine(line.key, { ingredient })}
                  placeholder={t("chooseComponent")}
                  required={true}
                  name="ingredient"
                  className="col-span-2 sm:col-span-1"
                  onCreate={(name) =>
                    setCreating({ key: line.key, name, unit: line.suggestedUnit ?? "g" })
                  }
                  createPending={false}
                  keepSelectedOnDigit={false}
                />
                <div className="relative">
                  <Input
                    name="quantity"
                    required
                    inputMode="decimal"
                    placeholder={t("quantity")}
                    value={line.quantity}
                    onChange={(event) => updateLine(line.key, { quantity: event.target.value })}
                    className="pr-12"
                  />
                  <span className="pointer-events-none absolute right-4 top-1/2 -translate-y-1/2 text-xs text-[var(--muted-2)]">
                    {ingredient ? units(ingredient.unit) : suggestedUnit !== null ? units(suggestedUnit) : ""}
                  </span>
                </div>
                <Input
                  name="total"
                  required
                  inputMode="decimal"
                  placeholder={t("lineTotal")}
                  value={line.total}
                  onChange={(event) => updateLine(line.key, { total: event.target.value })}
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label={t("removeLine")}
                  onClick={() =>
                    setDraft((prev) => ({ ...prev, lines: prev.lines.filter((row) => row.key !== line.key) }))
                  }
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              </div>
              {line.hint !== "" ? <p className="text-xs text-[var(--muted-2)]">{line.hint}</p> : null}
              {line.ingredient === "" && line.suggestedName !== "" && suggestedUnit !== null ? (
                <div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={ingredients.save.isPending}
                    onClick={() => {
                      const body = {
                        name: line.suggestedName,
                        category: null,
                        unit: suggestedUnit,
                        is_active: true,
                        in_inventory_blank: true,
                        avg_cost: null,
                        cost_quantity: null,
                        grams_per_unit: null,
                        sale_price: null,
                      };
                      Reflect.deleteProperty(body, "avg_cost");
                      Reflect.deleteProperty(body, "cost_quantity");
                      ingredients.save.mutate(
                        { id: null, body },
                        { onSuccess: (created) => updateLine(line.key, { ingredient: String(created.id) }) },
                      );
                    }}
                  >
                    {t("createIngredient")}
                  </Button>
                </div>
              ) : null}
              {supply === null && ingredient !== undefined ? (
                <WaybillPriceChange
                  avgCost={ingredient.avg_cost}
                  costQuantity={ingredient.cost_quantity}
                  unitLabel={units(ingredient.unit)}
                  amount={line.total}
                  quantity={line.quantity}
                />
              ) : null}
            </div>
          );
        })}
        <ErrorText error={ingredients.save.error} />
        <div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setDraft((prev) => ({ ...prev, lines: [...prev.lines, emptyLine()] }))}
          >
            <Plus className="mr-1 h-4 w-4" />
            {t("addLine")}
          </Button>
        </div>
      </div>
      <p className={mismatch ? "text-sm font-semibold text-amber-700" : "text-sm text-[var(--ink)]"}>
        {t("total")}: {formatMoney(String(total))}
        {mismatch ? ` · ${t("bankAmountDiffers", { amount: formatMoney(linkedAmount.toFixed(2)) })}` : ""}
      </p>
    </EditorDialog>
    {creating === null ? null : (
      <WaybillIngredientDialog
        name={creating.name}
        unit={creating.unit}
        onClose={() => setCreating(null)}
        onCreated={(id) => {
          updateLine(creating.key, { ingredient: String(id) });
          setCreating(null);
        }}
      />
    )}
    </>
  );
}

function SuppliesList() {
  const t = useTranslations("stock");
  const canEdit = useCan("view_costs");
  const rsge = useTranslations("rsge");
  const units = useTranslations("stock.units");
  const locale = useLocale();
  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const supplies = useSupplies();
  const [editing, setEditing] = useState<Supply | null | "new">(null);
  const focusedSupplyId = searchParams.get("supply");
  const openedSupply = useRef<string | null>(null);
  const documents = supplies.list.data ?? [];
  const groups = groupRsgeByDate(documents, (row) => row.date, () => false);

  const columns: RsgeColumn[] = [
    { label: rsge("name"), align: "left" },
    { label: rsge("quantity"), align: "right" },
    { label: rsge("unit"), align: "left" },
    { label: rsge("amount"), align: "right" },
  ];

  useEffect(() => {
    if (focusedSupplyId === null) {
      openedSupply.current = null;
      return;
    }
    if (supplies.list.isLoading || openedSupply.current === focusedSupplyId) return;
    const row = (supplies.list.data ?? []).find((item) => String(item.id) === focusedSupplyId);
    if (row === undefined) return;
    openedSupply.current = focusedSupplyId;
    supplies.save.reset();
    setEditing(row);
  }, [focusedSupplyId, supplies.list.isLoading, supplies.list.data, supplies.save]);

  const closeEditing = () => {
    setEditing(null);
    if (searchParams.get("supply") !== null) {
      router.replace(pathname, { scroll: false });
    }
  };

  return (
    <div className="grid gap-6">
      <div className="flex items-center justify-between gap-3">
        <CardTitle>{t("inventory.supplies")}</CardTitle>
        {canEdit ? (
        <Button
          type="button"
          size="sm"
          onClick={() => {
            supplies.save.reset();
            setEditing("new");
          }}
        >
          <Plus className="mr-1 h-4 w-4" />
          {t("add")}
        </Button>
        ) : null}
      </div>
      <QueryState isLoading={supplies.list.isLoading} isError={supplies.list.isError}>
        <div className="grid gap-6">
          {groups.map((day) => (
            <section key={day.date} className="grid gap-2">
              <RsgeDayHeader
                date={day.date}
                count={day.items.length}
                sum={formatGel(sumGel(day.items.map((row) => row.total)), "GEL")}
              />
              {day.items.map((row) => (
                <RsgeDocumentRow
                  key={row.id}
                  id={`supply-${row.id}`}
                  tone={rsgeTone("neutral")}
                  icon={<Package className="h-4 w-4" />}
                  title={row.supplier_name ?? "—"}
                  subtitle={formatCrmCompactDate(row.date, locale)}
                  amount={formatGel(row.total, "GEL")}
                  chips={
                    <>
                      <RsgeChip href={null} className="bg-black/[0.04] text-[var(--muted-2)]">
                        {t("positionsCount", { count: row.lines.length })}
                      </RsgeChip>
                      {row.waybill !== null ? (
                        <RsgeChip
                          href={`/rsge?month=${rsgeMonth(row.waybill.create_date)}&waybill=${row.waybill.id}`}
                          className="bg-emerald-100 text-emerald-900"
                        >
                          {rsge("waybillBadge")} {row.waybill.waybill_number}{" "}
                          {formatGel(row.waybill.full_amount, "GEL")}
                        </RsgeChip>
                      ) : null}
                      {row.financial_transactions.map((transaction) => (
                        <RsgeChip
                          key={transaction.id}
                          href={`/finance?month=${transaction.date.slice(0, 7)}&transaction=${transaction.id}`}
                          className="bg-violet-100 text-violet-900"
                        >
                          {rsge("paymentBadge")} {formatCrmCompactDate(transaction.date, locale)}{" "}
                          {formatGel(transaction.amount, "GEL")} {transaction.counterparty_name}
                        </RsgeChip>
                      ))}
                    </>
                  }
                  onConfirm={null}
                  onReject={null}
                  onClick={() => {
                    supplies.save.reset();
                    setEditing(row);
                  }}
                  details={row.comment !== "" ? <p className="text-sm text-[var(--ink)]">{row.comment}</p> : null}
                  extra={null}
                  columns={columns}
                  rowKeys={row.lines.map((line) => line.id)}
                  rows={row.lines.map((line) => [
                    line.name,
                    formatQuantity(line.quantity),
                    units(line.unit),
                    formatGel(line.total, "GEL"),
                  ])}
                />
              ))}
            </section>
          ))}
        </div>
      </QueryState>
      {editing !== null ? (
        <SupplyEditor supply={editing === "new" ? null : editing} onClose={closeEditing} />
      ) : null}
    </div>
  );
}

export function SuppliesPanel() {
  return (
    <FinanceAuthGate>
      <SuppliesList />
    </FinanceAuthGate>
  );
}
