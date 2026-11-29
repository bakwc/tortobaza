"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { Camera, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { newDraftKey } from "@/components/menu/ComponentLinesEditor";
import { SearchSelect } from "@/components/menu/SearchSelect";
import { EditorDialog } from "@/components/menu/EditorDialog";
import { ErrorText } from "@/components/menu/ui";
import { useInventoryCountBlankRecognize } from "@/hooks/useStock";
import type { MenuUnit, RecognizedCount } from "@/lib/api/types";
import { cn } from "@/lib/utils";

type BlankItem = { key: string; name: string; unit: MenuUnit };

type BlankPhoto = { key: string; url: string };

type BlankLine = {
  key: string;
  printedName: string;
  written: string;
  component: string;
  quantity: string;
};

function lineFrom(line: RecognizedCount["lines"][number]): BlankLine {
  return {
    key: newDraftKey(),
    printedName: line.printed_name,
    written: line.written,
    component: line.component ?? "",
    quantity: line.quantity ?? line.written,
  };
}

function lineHint(line: BlankLine): string {
  if (line.written === "") return line.printedName;
  return `${line.printedName} · ${line.written}`;
}

export function CountBlankDialog({
  items,
  onClose,
  onAdd,
}: {
  items: BlankItem[];
  onClose: () => void;
  onAdd: (quantities: Record<string, string>) => void;
}) {
  const t = useTranslations("stock");
  const tForms = useTranslations("forms");
  const units = useTranslations("stock.units");
  const blankRecognize = useInventoryCountBlankRecognize();
  const fileInput = useRef<HTMLInputElement>(null);
  const photosRef = useRef<BlankPhoto[]>([]);
  const [photos, setPhotos] = useState<BlankPhoto[]>([]);
  const [lines, setLines] = useState<BlankLine[]>([]);
  photosRef.current = photos;

  useEffect(() => {
    return () => {
      for (const photo of photosRef.current) URL.revokeObjectURL(photo.url);
    };
  }, []);

  const updateLine = (key: string, patch: Partial<BlankLine>) =>
    setLines((prev) => prev.map((line) => (line.key === key ? { ...line, ...patch } : line)));

  const uploadFiles = (files: File[]) => {
    const [file, ...rest] = files;
    if (file === undefined) return;
    const url = URL.createObjectURL(file);
    setPhotos((prev) => [...prev, { key: newDraftKey(), url }]);
    blankRecognize.mutate(file, {
      onSuccess: (recognized) => {
        setLines((prev) => [...prev, ...recognized.lines.map(lineFrom)]);
        uploadFiles(rest);
      },
    });
  };

  const options = [...items]
    .sort((left, right) => left.name.localeCompare(right.name))
    .map((item) => ({ value: item.key, label: item.name }));
  const unmatched = lines.some((line) => line.component === "");

  return (
    <EditorDialog
      open
      onOpenChange={(value) => {
        if (!value) onClose();
      }}
      onCancel={onClose}
      title={t("blankDialogTitle")}
      pending={blankRecognize.isPending}
      error={null}
      submitLabel={t("addToCount")}
      onSubmit={() => {
        const quantities: Record<string, string> = {};
        for (const line of lines) quantities[line.component] = line.quantity;
        onAdd(quantities);
      }}
      onDelete={null}
      deletePending={false}
      headerAction={null}
      below={null}
    >
      <div className="flex flex-wrap items-center gap-3">
        <input
          ref={fileInput}
          type="file"
          accept="image/*"
          multiple
          className="hidden"
          onChange={(event) => {
            const files = [...(event.target.files ?? [])];
            event.target.value = "";
            uploadFiles(files);
          }}
        />
        <Button
          type="button"
          variant="outline"
          disabled={blankRecognize.isPending}
          onClick={() => fileInput.current?.click()}
        >
          {blankRecognize.isPending ? <Spinner className="mr-1 h-4 w-4" /> : <Camera className="mr-1 h-4 w-4" />}
          {blankRecognize.isPending ? t("recognizingBlank") : t("recognizeBlank")}
        </Button>
      </div>
      <ErrorText error={blankRecognize.error} />
      {photos.length > 0 ? (
        <div className="flex flex-wrap gap-3">
          {photos.map((photo) => (
            <img key={photo.key} src={photo.url} alt="" className="h-28 w-28 rounded-xl object-cover" />
          ))}
        </div>
      ) : null}
      {lines.length === 0 && photos.length === 0 ? (
        <p className="text-sm text-[var(--muted-2)]">{t("blankEmpty")}</p>
      ) : null}
      {unmatched ? <p className="text-xs text-amber-900/70">{t("unmatchedHint")}</p> : null}
      <div className="grid gap-2">
        {lines.map((line, index) => {
          const selected = items.find((item) => item.key === line.component);
          return (
            <div
              key={line.key}
              data-field-group={tForms("rowNumber", { number: index + 1 })}
              className={cn(
                "grid gap-2 border-t pt-3",
                line.component === "" ? "border-amber-300 bg-amber-50 px-3 pb-3" : "border-[var(--line)]",
              )}
            >
              <div className="grid grid-cols-[1fr_auto] gap-2 sm:grid-cols-[1fr_9rem_auto]">
                <SearchSelect
                  options={options}
                  value={line.component}
                  onChange={(component) => updateLine(line.key, { component })}
                  placeholder={t("chooseComponent")}
                  required={true}
                  name="component"
                  className="col-span-2 sm:col-span-1"
                  onCreate={null}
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
                    {selected ? units(selected.unit) : ""}
                  </span>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label={t("removeLine")}
                  onClick={() => setLines((prev) => prev.filter((row) => row.key !== line.key))}
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              </div>
              <p className="text-xs text-[var(--muted-2)]">{lineHint(line)}</p>
            </div>
          );
        })}
      </div>
    </EditorDialog>
  );
}
