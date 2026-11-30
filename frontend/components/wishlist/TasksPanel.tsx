"use client";

import { useMemo, useState, type ReactNode } from "react";
import { DndContext, PointerSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { useLocale, useTranslations } from "next-intl";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardTitle, CheckboxField, QueryState } from "@/components/menu/ui";
import { TaskDialog } from "@/components/wishlist/TaskDialog";
import { WishlistShell } from "@/components/wishlist/WishlistShell";
import { useCan } from "@/hooks/useAuth";
import { useTasks } from "@/hooks/useTasks";
import { formatCrmDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Task, TaskStatus } from "@/lib/api/types";

const STATUSES = ["todo", "in_progress", "done"] as const;

const STATUS_LABEL = {
  todo: "statusTodo",
  in_progress: "statusInProgress",
  done: "statusDone",
} as const;

function isStatus(value: string): value is TaskStatus {
  return value === "todo" || value === "in_progress" || value === "done";
}

function TaskCard({
  task,
  canDrag,
  locale,
  onOpen,
}: {
  task: Task;
  canDrag: boolean;
  locale: string;
  onOpen: () => void;
}) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: task.id,
    disabled: !canDrag,
  });
  const style = transform === null ? undefined : { transform: `translate3d(${transform.x}px, ${transform.y}px, 0)` };
  return (
    <div
      ref={setNodeRef}
      style={style}
      {...listeners}
      {...attributes}
      onClick={onOpen}
      className={cn(
        "cursor-pointer rounded-xl border border-[var(--line)] bg-white px-3 py-2 text-left shadow-sm",
        isDragging && "opacity-60",
      )}
    >
      <div className="text-sm font-medium">{task.title}</div>
      <div className="mt-1 text-xs text-[var(--ink)]/50">
        {task.author_name}
        {" · "}
        {formatCrmDateTime(task.created_at, locale)}
      </div>
    </div>
  );
}

function StatusCell({ id, children }: { id: string; children: ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id });
  return (
    <div
      ref={setNodeRef}
      className={cn(
        "flex min-h-28 flex-col gap-2 rounded-2xl border border-dashed border-[var(--line)] p-2",
        isOver && "border-[var(--brand)] bg-[var(--cream-soft)]",
      )}
    >
      {children}
    </div>
  );
}

export function TasksPanel() {
  const t = useTranslations("wishlist");
  const locale = useLocale();
  const canEdit = useCan("edit_wishlist");
  const [hideOldDone, setHideOldDone] = useState(true);
  const items = useTasks(hideOldDone);
  const rows = items.list.data ?? [];
  const assignees = items.assignees.data ?? [];
  const [openId, setOpenId] = useState<number | "new" | null>(null);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 8 } }));
  const groups = useMemo(() => {
    const byAssignee = new Map<number, Task[]>();
    for (const row of rows) {
      const current = byAssignee.get(row.assignee) ?? [];
      current.push(row);
      byAssignee.set(row.assignee, current);
    }
    return [...byAssignee.entries()]
      .map(([assignee, tasks]) => ({ assignee, name: tasks[0].assignee_name, tasks }))
      .sort((left, right) => left.name.localeCompare(right.name, "ru"));
  }, [rows]);

  const opened = typeof openId === "number" ? (rows.find((row) => row.id === openId) ?? null) : null;

  const open = (row: Task | null) => {
    items.save.reset();
    items.remove.reset();
    items.saveComment.reset();
    items.removeComment.reset();
    setOpenId(row === null ? "new" : row.id);
  };

  const onDragEnd = (event: DragEndEvent) => {
    if (!canEdit || event.over === null) return;
    const task = rows.find((row) => row.id === event.active.id);
    if (task === undefined) return;
    const [assigneeText, status] = String(event.over.id).split(":");
    if (Number(assigneeText) !== task.assignee || !isStatus(status) || status === task.status) return;
    items.save.mutate({
      id: task.id,
      body: {
        title: task.title,
        description: task.description,
        status,
        assignee: task.assignee,
      },
    });
  };

  return (
    <WishlistShell section="tasks">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <CardTitle>{t("tasks")}</CardTitle>
          <div className="flex flex-wrap items-center gap-4">
            <CheckboxField label={t("hideOldDone")} checked={hideOldDone} onChange={setHideOldDone} />
            {canEdit ? (
              <Button type="button" size="sm" onClick={() => open(null)}>
                <Plus className="mr-1 h-4 w-4" />
                {t("add")}
              </Button>
            ) : null}
          </div>
        </div>
        <QueryState isLoading={items.list.isLoading} isError={items.list.isError}>
          {groups.length === 0 ? (
            <p className="mt-4 text-sm text-[var(--muted-2)]">{t("empty")}</p>
          ) : (
            <DndContext sensors={sensors} onDragEnd={onDragEnd}>
              <div className="mt-4 overflow-x-auto">
                <div className="grid min-w-[720px] grid-cols-3 gap-3">
                  {STATUSES.map((status) => (
                    <div key={status} className="px-1 text-xs font-semibold uppercase tracking-wide text-[var(--ink)]/50">
                      {t(STATUS_LABEL[status])}
                    </div>
                  ))}
                  {groups.map((group) => (
                    <div key={group.assignee} className="col-span-3 grid grid-cols-3 gap-3">
                      <div className="col-span-3 flex items-center gap-3 border-y border-[var(--line)] bg-[var(--cream)] px-3 py-2">
                        <span className="text-sm font-semibold">{group.name}</span>
                        <span className="text-xs text-[var(--ink)]/50">{group.tasks.length}</span>
                      </div>
                      {STATUSES.map((status) => (
                        <StatusCell key={status} id={`${group.assignee}:${status}`}>
                          {group.tasks
                            .filter((task) => task.status === status)
                            .map((task) => (
                              <TaskCard
                                key={task.id}
                                task={task}
                                canDrag={canEdit}
                                locale={locale}
                                onOpen={() => open(task)}
                              />
                            ))}
                        </StatusCell>
                      ))}
                    </div>
                  ))}
                </div>
              </div>
            </DndContext>
          )}
        </QueryState>
      </Card>
      {openId === "new" ? (
        <TaskDialog
          key="new"
          task={null}
          assignees={assignees}
          canEdit={canEdit}
          items={items}
          onClose={() => setOpenId(null)}
        />
      ) : null}
      {opened !== null ? (
        <TaskDialog
          key={opened.id}
          task={opened}
          assignees={assignees}
          canEdit={canEdit}
          items={items}
          onClose={() => setOpenId(null)}
        />
      ) : null}
    </WishlistShell>
  );
}
