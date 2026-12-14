"use client";

import { RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge, type StatusTone } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { apiClient } from "@/lib/api";
import type { components } from "@/lib/api.schema";
import { useAuth } from "@/lib/auth";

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

  const [tasks, setTasks] = useState<HospitalTaskRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [taskType, setTaskType] = useState<"cleaning" | "transport">("cleaning");
  const [priority, setPriority] = useState<"normal" | "urgent" | "stat">("urgent");
  const [sourceLoc, setSourceLoc] = useState("");
  const [destLoc, setDestLoc] = useState("");

  const loadTasks = useCallback(async () => {
    setLoading(true);
    const { data } = await apiClient.GET("/api/v1/tasks");
    setTasks(data ?? []);
    setLoading(false);
  }, []);

  useEffect(() => {
    void loadTasks();
  }, [loadTasks]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    const { error } = await apiClient.POST("/api/v1/tasks", {
      body: {
        task_type: taskType,
        priority,
        source_location: sourceLoc.trim() || undefined,
        destination_location: destLoc.trim() || undefined
      }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    setSourceLoc("");
    setDestLoc("");
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadTasks();
  };

  const handleStatus = async (taskId: string, status: "in_progress" | "done" | "verified") => {
    const { error } = await apiClient.PUT("/api/v1/tasks/{task_id}/status", {
      params: { path: { task_id: taskId } },
      body: { status }
    });
    if (error) {
      pushToast({ title: tCommon("errorGeneric"), variant: "error" });
      return;
    }
    pushToast({ title: t("savedMsg"), variant: "success" });
    await loadTasks();
  };

  const canVerify = hasPermission("beds:manage") || hasPermission("icu:write");

  return (
    <div className="space-y-6">
      <PageHeader
        title={tMod("title")}
        description={tMod("description")}
        actions={
          <button
            type="button"
            onClick={() => void loadTasks()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" />
            {tCommon("refresh")}
          </button>
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={(e) => void handleCreate(e)}
          className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm lg:col-span-4"
        >
          <h2 className="text-sm font-semibold text-slate-900">{t("newTaskTitle")}</h2>
          <FormField id="hk-type" label={t("taskType")}>
            <select
              id="hk-type"
              value={taskType}
              onChange={(e) => setTaskType(e.target.value as "cleaning" | "transport")}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="cleaning">cleaning</option>
              <option value="transport">transport</option>
            </select>
          </FormField>
          <FormField id="hk-prio" label={t("priority")}>
            <select
              id="hk-prio"
              value={priority}
              onChange={(e) => setPriority(e.target.value as "normal" | "urgent" | "stat")}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="normal">normal</option>
              <option value="urgent">urgent</option>
              <option value="stat">stat</option>
            </select>
          </FormField>
          <FormField id="hk-src" label={t("sourceLoc")}>
            <input
              id="hk-src"
              value={sourceLoc}
              onChange={(e) => setSourceLoc(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </FormField>
          <FormField id="hk-dest" label={t("destLoc")}>
            <input
              id="hk-dest"
              value={destLoc}
              onChange={(e) => setDestLoc(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              required
            />
          </FormField>
          <button
            type="submit"
            className="w-full rounded-lg bg-teal-600 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-700"
          >
            {t("createTaskBtn")}
          </button>
        </form>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm lg:col-span-8">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">{t("tasksTitle")}</h2>
          {loading ? (
            <p className="text-sm text-slate-500">{tCommon("loading")}</p>
          ) : tasks.length === 0 ? (
            <p className="text-sm text-slate-500">{t("noTasks")}</p>
          ) : (
            <ul className="space-y-2">
              {tasks.map((task) => (
                <li
                  key={task.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-3 text-xs"
                >
                  <div>
                    <span className="font-semibold uppercase text-slate-900">
                      {task.task_type} ({task.priority})
                    </span>
                    <p className="text-slate-600">
                      {task.source_location ? `${task.source_location} → ` : ""}
                      {task.destination_location ?? "—"}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge label={task.status} tone={taskTone(task.status)} />
                    {task.status === "pending" || task.status === "in_progress" ? (
                      <button
                        type="button"
                        onClick={() => void handleStatus(task.id, "done")}
                        className="rounded bg-slate-900 px-2.5 py-1 font-semibold text-white"
                      >
                        {t("markDoneBtn")}
                      </button>
                    ) : null}
                    {task.status === "done" && canVerify ? (
                      <button
                        type="button"
                        onClick={() => void handleStatus(task.id, "verified")}
                        className="rounded bg-emerald-600 px-2.5 py-1 font-semibold text-white"
                      >
                        {t("verifyTaskBtn")}
                      </button>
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
