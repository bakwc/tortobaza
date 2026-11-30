"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronDown, Pencil, Send, Trash2 } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { ErrorText } from "@/components/menu/ui";
import { useCurrentUser } from "@/hooks/useAuth";
import { useTasks } from "@/hooks/useTasks";
import { formatCrmDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Task, TaskAssignee, TaskBody, TaskStatus } from "@/lib/api/types";

const STATUSES = ["todo", "in_progress", "done"] as const;

const STATUS_LABEL = {
  todo: "statusTodo",
  in_progress: "statusInProgress",
  done: "statusDone",
} as const;

const STATUS_DOT = {
  todo: "bg-[var(--ink)]/35",
  in_progress: "bg-[var(--brand)]",
  done: "bg-emerald-500",
} as const;

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter((part) => part !== "");
  if (parts.length === 0) return "?";
  return parts
    .slice(0, 2)
    .map((part) => part.slice(0, 1).toUpperCase())
    .join("");
}

function Avatar({ name, size }: { name: string; size: "sm" | "md" }) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-full bg-[var(--brand)]/15 font-semibold text-[var(--brand)]",
        size === "sm" ? "h-7 w-7 text-[10px]" : "h-8 w-8 text-xs",
      )}
    >
      {initials(name)}
    </span>
  );
}

function sameBody(left: TaskBody, right: TaskBody): boolean {
  return (
    left.title === right.title &&
    left.description === right.description &&
    left.status === right.status &&
    left.assignee === right.assignee
  );
}

function Property({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 py-2.5">
      <span className="shrink-0 text-xs text-[var(--ink)]/50">{label}</span>
      <div className="flex min-w-0 items-center justify-end gap-2 text-sm text-[var(--ink)]">{children}</div>
    </div>
  );
}

function TaskSidebar({
  task,
  status,
  assignee,
  assignees,
  canEdit,
  deletePending,
  locale,
  onStatus,
  onAssignee,
  onDelete,
}: {
  task: Task | null;
  status: TaskStatus;
  assignee: string;
  assignees: TaskAssignee[];
  canEdit: boolean;
  deletePending: boolean;
  locale: string;
  onStatus: (status: TaskStatus) => void;
  onAssignee: (assignee: string) => void;
  onDelete: () => void;
}) {
  const t = useTranslations("wishlist");
  const assigneeName =
    assignees.find((person) => String(person.id) === assignee)?.name ?? (task === null ? "" : task.assignee_name);
  return (
    <div className="flex h-full flex-col overflow-y-auto px-5 py-5">
      <div className="text-xs text-[var(--ink)]/50">{t("status")}</div>
      <div className="mt-2 flex flex-col gap-1">
        {STATUSES.map((item) => (
          <button
            key={item}
            type="button"
            disabled={!canEdit}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => onStatus(item)}
            className={cn(
              "flex items-center gap-2 rounded-full px-3 py-2 text-left text-sm transition-colors disabled:cursor-default",
              status === item
                ? "bg-white font-medium text-[var(--ink)] shadow-sm"
                : "text-[var(--ink)]/70 hover:bg-white/80",
            )}
          >
            <span className={cn("h-2 w-2 rounded-full", STATUS_DOT[item])} />
            {t(STATUS_LABEL[item])}
          </button>
        ))}
      </div>
      <div className="mt-5 border-t border-[var(--line)]">
        <Property label={t("assignee")}>
          {assigneeName === "" ? null : <Avatar name={assigneeName} size="sm" />}
          <div className="relative">
            <select
              required
              disabled={!canEdit}
              value={assignee}
              onChange={(event) => onAssignee(event.target.value)}
              className="max-w-[150px] cursor-pointer appearance-none bg-transparent py-1 pr-5 text-right text-sm font-medium text-[var(--ink)] focus:outline-none disabled:cursor-default"
            >
              {task === null ? <option value="">—</option> : null}
              {assignees.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </select>
            {canEdit ? (
              <ChevronDown className="pointer-events-none absolute right-0 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ink)]/40" />
            ) : null}
          </div>
        </Property>
        {task !== null ? (
          <>
            <Property label={t("author")}>
              <Avatar name={task.author_name} size="sm" />
              <span className="truncate font-medium">{task.author_name}</span>
            </Property>
            <Property label={t("createdAt")}>
              <span className="text-right">{formatCrmDateTime(task.created_at, locale)}</span>
            </Property>
            {task.completed_at !== null ? (
              <Property label={t("completedAt")}>
                <span className="text-right">{formatCrmDateTime(task.completed_at, locale)}</span>
              </Property>
            ) : null}
          </>
        ) : null}
      </div>
      {task !== null && canEdit ? (
        <Button
          type="button"
          variant="outline"
          className="mt-auto text-[var(--danger)]"
          disabled={deletePending}
          onClick={onDelete}
        >
          {deletePending ? <Spinner className="h-4 w-4" /> : t("deleteTask")}
        </Button>
      ) : null}
    </div>
  );
}

export function TaskDialog({
  task,
  assignees,
  canEdit,
  items,
  onClose,
}: {
  task: Task | null;
  assignees: TaskAssignee[];
  canEdit: boolean;
  items: ReturnType<typeof useTasks>;
  onClose: () => void;
}) {
  const t = useTranslations("wishlist");
  const stock = useTranslations("stock");
  const locale = useLocale();
  const currentUser = useCurrentUser();
  const me = currentUser.data;
  const myName = me === undefined ? "" : me.internal_name !== "" ? me.internal_name : me.username;
  const [title, setTitle] = useState(task === null ? "" : task.title);
  const [description, setDescription] = useState(task === null ? "" : task.description);
  const [status, setStatus] = useState<TaskStatus>(task === null ? "todo" : task.status);
  const [assignee, setAssignee] = useState(task === null ? "" : String(task.assignee));
  const [commentText, setCommentText] = useState("");
  const [editingCommentId, setEditingCommentId] = useState<number | null>(null);
  const [editingCommentText, setEditingCommentText] = useState("");
  const titleRef = useRef(title);
  const descriptionRef = useRef(description);
  const statusRef = useRef(status);
  const assigneeRef = useRef(assignee);
  const lastSent = useRef<TaskBody | null>(null);
  const titleEl = useRef<HTMLTextAreaElement>(null);
  const descriptionEl = useRef<HTMLTextAreaElement>(null);
  titleRef.current = title;
  descriptionRef.current = description;
  statusRef.current = status;
  assigneeRef.current = assignee;

  useEffect(() => {
    for (const el of [titleEl.current, descriptionEl.current]) {
      if (el === null) continue;
      el.style.height = "auto";
      el.style.height = `${el.scrollHeight}px`;
    }
  }, [title, description]);

  const persist = () => {
    if (task === null || !canEdit) return;
    const trimmedTitle = titleRef.current.trim();
    const nextTitle = trimmedTitle === "" ? task.title : trimmedTitle;
    if (trimmedTitle === "") setTitle(task.title);
    const body: TaskBody = {
      title: nextTitle,
      description: descriptionRef.current.trim(),
      status: statusRef.current,
      assignee: Number(assigneeRef.current),
    };
    const saved: TaskBody = {
      title: task.title,
      description: task.description,
      status: task.status,
      assignee: task.assignee,
    };
    if (sameBody(body, saved)) return;
    if (lastSent.current !== null && sameBody(body, lastSent.current)) return;
    lastSent.current = body;
    items.save.mutate(
      { id: task.id, body },
      {
        onError: () => {
          if (lastSent.current !== null && sameBody(lastSent.current, body)) lastSent.current = null;
        },
      },
    );
  };

  const close = () => {
    persist();
    onClose();
  };

  const create = () => {
    if (title.trim() === "" || assignee === "") return;
    items.save.mutate(
      {
        id: null,
        body: {
          title: title.trim(),
          description: description.trim(),
          status,
          assignee: Number(assignee),
        },
      },
      { onSuccess: onClose },
    );
  };

  const sendComment = () => {
    if (task === null || commentText.trim() === "") return;
    items.saveComment.mutate(
      { taskId: task.id, commentId: null, body: { body: commentText.trim() } },
      { onSuccess: () => setCommentText("") },
    );
  };

  const sidebar = (
    <TaskSidebar
      task={task}
      status={status}
      assignee={assignee}
      assignees={assignees}
      canEdit={canEdit}
      deletePending={items.remove.isPending}
      locale={locale}
      onStatus={(next) => {
        statusRef.current = next;
        setStatus(next);
        persist();
      }}
      onAssignee={(next) => {
        assigneeRef.current = next;
        setAssignee(next);
        persist();
      }}
      onDelete={() => {
        if (task === null) return;
        items.remove.mutate(task.id, { onSuccess: onClose });
      }}
    />
  );

  return (
    <Dialog open onOpenChange={(next) => (next ? null : close())}>
      <DialogContent className="flex h-[min(860px,calc(100vh-1.5rem))] w-[min(1040px,calc(100vw-1.5rem))] flex-col p-0">
        <div className="flex items-center gap-3 border-b border-[var(--line)] px-6 py-4 pr-16">
          <DialogTitle className="text-sm font-medium text-[var(--ink)]/50">
            {task === null ? t("newTask") : t("taskNumber", { id: task.id })}
          </DialogTitle>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--cream)] px-2.5 py-1 text-xs font-medium text-[var(--ink)]">
            <span className={cn("h-1.5 w-1.5 rounded-full", STATUS_DOT[status])} />
            {t(STATUS_LABEL[status])}
          </span>
          <span className="ml-auto text-xs text-[var(--ink)]/40">
            {items.save.isPending ? t("saving") : items.save.isSuccess ? t("saved") : ""}
          </span>
        </div>
        <DialogDescription className="hidden">
          {task === null ? t("newTask") : task.title}
        </DialogDescription>
        {items.save.error !== null || items.remove.error !== null ? (
          <div className="px-6 pt-3">
            <ErrorText error={items.save.error ?? items.remove.error} />
          </div>
        ) : null}
        <div className="grid min-h-0 flex-1 md:grid-cols-[minmax(0,1fr)_300px]">
          <div className="flex min-h-0 flex-col">
            <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
              <textarea
                ref={titleEl}
                readOnly={!canEdit}
                rows={1}
                value={title}
                placeholder={t("titlePlaceholder")}
                onChange={(event) => {
                  titleRef.current = event.target.value;
                  setTitle(event.target.value);
                }}
                onBlur={() => window.setTimeout(persist, 0)}
                className="w-full resize-none bg-transparent text-2xl font-semibold leading-tight text-[var(--ink)] placeholder:text-[var(--ink)]/30 focus:outline-none"
              />
              <textarea
                ref={descriptionEl}
                readOnly={!canEdit}
                rows={2}
                value={description}
                placeholder={t("descriptionPlaceholder")}
                onChange={(event) => {
                  descriptionRef.current = event.target.value;
                  setDescription(event.target.value);
                }}
                onBlur={() => window.setTimeout(persist, 0)}
                className="mt-3 w-full resize-none bg-transparent text-sm leading-relaxed text-[var(--ink)] placeholder:text-[var(--ink)]/35 focus:outline-none"
              />
              <div className="mt-5 border-t border-[var(--line)] md:hidden">{sidebar}</div>
              {task !== null ? (
                <div className="mt-8">
                  <div className="text-xs font-semibold uppercase tracking-wide text-[var(--ink)]/40">
                    {t("comments")}
                  </div>
                  {task.comments.length === 0 ? (
                    <p className="mt-3 text-sm text-[var(--muted-2)]">{t("noComments")}</p>
                  ) : (
                    <div className="mt-4 flex flex-col gap-5">
                      {task.comments.map((comment) => (
                        <div key={comment.id} className="group flex gap-3">
                          <Avatar name={comment.author_name} size="md" />
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <span className="text-sm font-semibold text-[var(--ink)]">{comment.author_name}</span>
                              <span className="text-xs text-[var(--ink)]/40">
                                {formatCrmDateTime(comment.created_at, locale)}
                              </span>
                              {canEdit && editingCommentId !== comment.id ? (
                                <span className="ml-auto flex gap-0.5 opacity-100 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100">
                                  <button
                                    type="button"
                                    aria-label={t("editComment")}
                                    onClick={() => {
                                      setEditingCommentId(comment.id);
                                      setEditingCommentText(comment.body);
                                    }}
                                    className="inline-flex h-7 w-7 items-center justify-center rounded-full text-[var(--ink)]/50 hover:bg-[var(--cream)] hover:text-[var(--ink)]"
                                  >
                                    <Pencil className="h-3.5 w-3.5" />
                                  </button>
                                  <button
                                    type="button"
                                    aria-label={t("deleteComment")}
                                    disabled={items.removeComment.isPending}
                                    onClick={() =>
                                      items.removeComment.mutate({ taskId: task.id, commentId: comment.id })
                                    }
                                    className="inline-flex h-7 w-7 items-center justify-center rounded-full text-[var(--ink)]/50 hover:bg-[var(--cream)] hover:text-[var(--danger)]"
                                  >
                                    <Trash2 className="h-3.5 w-3.5" />
                                  </button>
                                </span>
                              ) : null}
                            </div>
                            {editingCommentId === comment.id ? (
                              <div className="mt-2 grid gap-2">
                                <Textarea
                                  value={editingCommentText}
                                  onChange={(event) => setEditingCommentText(event.target.value)}
                                />
                                <div className="flex gap-2">
                                  <Button
                                    type="button"
                                    size="sm"
                                    disabled={items.saveComment.isPending || editingCommentText.trim() === ""}
                                    onClick={() =>
                                      items.saveComment.mutate(
                                        {
                                          taskId: task.id,
                                          commentId: comment.id,
                                          body: { body: editingCommentText.trim() },
                                        },
                                        { onSuccess: () => setEditingCommentId(null) },
                                      )
                                    }
                                  >
                                    {t("saveComment")}
                                  </Button>
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    onClick={() => setEditingCommentId(null)}
                                  >
                                    {stock("cancel")}
                                  </Button>
                                </div>
                              </div>
                            ) : (
                              <p className="mt-1 whitespace-pre-wrap text-sm leading-relaxed text-[var(--ink)]">
                                {comment.body}
                              </p>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                  <ErrorText error={items.saveComment.error ?? items.removeComment.error} />
                </div>
              ) : null}
            </div>
            {task !== null && canEdit ? (
              <div className="flex items-end gap-3 border-t border-[var(--line)] px-6 py-4">
                <Avatar name={myName} size="md" />
                <Textarea
                  value={commentText}
                  placeholder={t("commentPlaceholder")}
                  rows={2}
                  className="min-h-[72px]"
                  onChange={(event) => setCommentText(event.target.value)}
                  onKeyDown={(event) => {
                    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                      event.preventDefault();
                      sendComment();
                    }
                  }}
                />
                <Button
                  type="button"
                  size="icon"
                  aria-label={t("addComment")}
                  disabled={items.saveComment.isPending || commentText.trim() === ""}
                  onClick={sendComment}
                >
                  {items.saveComment.isPending ? <Spinner className="h-4 w-4" /> : <Send className="h-4 w-4" />}
                </Button>
              </div>
            ) : null}
            {task === null ? (
              <div className="border-t border-[var(--line)] px-6 py-4">
                <Button
                  type="button"
                  disabled={items.save.isPending || title.trim() === "" || assignee === ""}
                  onClick={create}
                >
                  {items.save.isPending ? <Spinner className="h-4 w-4" /> : t("createTask")}
                </Button>
              </div>
            ) : null}
          </div>
          <div className="hidden h-full border-l border-[var(--line)] bg-[var(--cream-soft)] md:block">{sidebar}</div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
