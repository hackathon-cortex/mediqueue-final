"use client";

import { ClipboardList, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/Button";
import { EmptyState } from "@/components/EmptyState";
import { FormField } from "@/components/FormField";
import { Input } from "@/components/Input";
import { PageHeader } from "@/components/PageHeader";
import { Select } from "@/components/Select";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { WsStatusBanner } from "@/components/WsStatusBanner";
import { apiClient, extractApiError } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";
import { useWebSocket } from "@/lib/ws";

type HospitalTaskRead = components["schemas"]["HospitalTaskRead"];

function taskTone(st: string): StatusTone {
  if (st === "verified") return "success";
  if (st === "done" || st === "in_progress") return "warning";
  return "danger";
}

export function HousekeepingConsole() {
  const t = useTranslations("beds");
  const tMod = useTranslations("modules.housekeeping");
  const tCommon = useTranslations("common");
  const { hasPermission } = useAuth();
  const { pushToast } = useToast();

  const canCreateTask =
    hasPermission("housekeeping:tasks") || hasPermission("beds:manage");
  const canCompleteTask =
    hasPermission("housekeeping:tasks") ||
    hasPermission("beds:manage") ||
    hasPermission("icu:write");
  const canVerify = hasPermission("beds:manage") || hasPermission("icu:write");

  const [tasks, setTasks] = useState<HospitalTaskRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [creatingTask, setCreatingTask] = useState(false);
  const [updatingTaskId, setUpdatingTaskId] = useState<string | null>(null);

  const [taskType, setTaskType] = useState<"cleaning" | "transport">("cleaning");
  const [priority, setPriority] = useState<"normal" | "urgent" | "stat">("urgent");
  const [sourceLoc, setSourceLoc] = useState("");
  const [destLoc, setDestLoc] = useState("");

  const loadTasks = useCallback(async () => {
    setLoading(true);
    try {
      const { data, error } = await apiClient.GET("/api/v1/tasks");
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setTasks(data ?? []);
    } catch (err) {
      pushToast({
        title: extractApiError(err, tCommon("errorGeneric")),
        variant: "error"
      });
    } finally {
      setLoading(false);
    }
  }, [pushToast, tCommon]);

  useEffect(() => {
    void loadTasks();
  }, [loadTasks]);

  const { status: wsStatus } = useWebSocket("/ws/beds", {
    onMessage: () => {
      void loadTasks();
    },
    onReconnect: () => {
      void loadTasks();
    }
  });

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!canCreateTask || creatingTask) return;
    setCreatingTask(true);
    try {
      const { error } = await apiClient.POST("/api/v1/tasks", {
        body: {
          task_type: taskType,
          priority,
          source_location: sourceLoc.trim() || undefined,
          destination_location: destLoc.trim() || undefined
        }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      setSourceLoc("");
      setDestLoc("");
      pushToast({ title: t("savedMsg"), variant: "success" });
      await loadTasks();
    } finally {
      setCreatingTask(false);
    }
  };

  const handleStatus = async (
    taskId: string,
    status: "in_progress" | "done" | "verified"
  ) => {
    if (updatingTaskId) return;
    setUpdatingTaskId(taskId);
    try {
      const { error } = await apiClient.PUT("/api/v1/tasks/{task_id}/status", {
        params: { path: { task_id: taskId } },
        body: { status }
      });
      if (error) {
        pushToast({
          title: extractApiError(error, tCommon("errorGeneric")),
          variant: "error"
        });
        return;
      }
      pushToast({ title: t("savedMsg"), variant: "success" });
      await loadTasks();
    } finally {
      setUpdatingTaskId(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <Button
            variant="outline"
            loading={loading}
            leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
            onClick={() => void loadTasks()}
          >
            {tCommon("refresh")}
          </Button>
        }
      />

      <WsStatusBanner status={wsStatus} />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {canCreateTask ? (
          <form
            onSubmit={(e) => void handleCreate(e)}
            className="min-w-0 space-y-3 rounded-xl border border-border bg-card p-4 shadow-subtle lg:col-span-4"
          >
            <h2 className="text-sm font-semibold text-foreground">{t("newTaskTitle")}</h2>
            <FormField id="hk-type" label={t("taskType")}>
              <Select
                id="hk-type"
                value={taskType}
                onChange={(e) => setTaskType(e.target.value as "cleaning" | "transport")}
              >
                <option value="cleaning">cleaning</option>
                <option value="transport">transport</option>
              </Select>
            </FormField>
            <FormField id="hk-prio" label={t("priority")}>
              <Select
                id="hk-prio"
                value={priority}
                onChange={(e) =>
                  setPriority(e.target.value as "normal" | "urgent" | "stat")
                }
              >
                <option value="normal">normal</option>
                <option value="urgent">urgent</option>
                <option value="stat">stat</option>
              </Select>
            </FormField>
            <FormField id="hk-src" label={t("sourceLoc")}>
              <Input
                id="hk-src"
                value={sourceLoc}
                onChange={(e) => setSourceLoc(e.target.value)}
              />
            </FormField>
            <FormField id="hk-dest" label={t("destLoc")} required>
              <Input
                id="hk-dest"
                value={destLoc}
                onChange={(e) => setDestLoc(e.target.value)}
                required
              />
            </FormField>
            <Button type="submit" fullWidth loading={creatingTask}>
              {t("createTaskBtn")}
            </Button>
          </form>
        ) : null}

        <div
          className={`min-w-0 rounded-xl border border-border bg-card p-4 shadow-subtle ${
            canCreateTask ? "lg:col-span-8" : "lg:col-span-12"
          }`}
        >
          <h2 className="mb-3 text-sm font-semibold text-foreground">{t("tasksTitle")}</h2>
          {loading ? (
            <p className="text-sm text-tertiary">{tCommon("loading")}</p>
          ) : tasks.length === 0 ? (
            <EmptyState
              icon={<ClipboardList className="h-5 w-5" aria-hidden="true" />}
              title={t("noTasks")}
            />
          ) : (
            <ul className="space-y-2">
              {tasks.map((task) => (
                <li
                  key={task.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-surface-subtle/40 p-3 text-xs"
                >
                  <div className="min-w-0">
                    <span className="font-semibold uppercase text-foreground">
                      {task.task_type} ({task.priority})
                    </span>
                    <p className="text-muted-foreground">
                      {task.source_location ? `${task.source_location} → ` : ""}
                      {task.destination_location ?? "—"}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge label={task.status} tone={taskTone(task.status)} />
                    {(task.status === "pending" || task.status === "in_progress") &&
                    canCompleteTask ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        loading={updatingTaskId === task.id}
                        disabled={updatingTaskId !== null}
                        onClick={() => void handleStatus(task.id, "done")}
                      >
                        {t("markDoneBtn")}
                      </Button>
                    ) : null}
                    {task.status === "done" && canVerify ? (
                      <Button
                        variant="primary"
                        size="sm"
                        loading={updatingTaskId === task.id}
                        disabled={updatingTaskId !== null}
                        onClick={() => void handleStatus(task.id, "verified")}
                      >
                        {t("verifyTaskBtn")}
                      </Button>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
