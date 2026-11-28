"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Video,
  CheckCircle2,
  Clock,
  AlertCircle,
  PlusCircle,
  Sliders,
  Play,
  RefreshCw,
  RotateCcw,
  Download,
  Loader2,
  Trash2,
  X,
  AlertTriangle,
} from "lucide-react";
import { api, ProjectMetadata } from "@/services/api";
import { invalidateProjectCache, useProjects } from "@/services/projectStore";

type TabKey = "my" | "all";

const STATUS_BADGE: Record<string, string> = {
  CREATED: "bg-slate-700/60 text-slate-300 border-slate-600/50",
  PROCESSING: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  COMPLETED: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  FAILED: "bg-rose-500/15 text-rose-300 border-rose-500/30",
};

export default function DashboardPage() {
  const { projects, setProjects, loading, error, setError, refresh } =
    useProjects();
  const [activeTab, setActiveTab] = useState<TabKey>("my");
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<ProjectMetadata | null>(
    null
  );
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const load = () => refresh(true);

  const visibleProjects = projects;

  const handleRetry = async (projectId: string) => {
    setRetryingId(projectId);
    setError(null);
    setSuccessMsg(null);
    try {
      invalidateProjectCache(projectId);
      await api.retryProject(projectId);
      await refresh(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Retry failed");
      await refresh(true);
    } finally {
      setRetryingId(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget || deletingId) return;

    const targetId = deleteTarget.project_id;
    const targetTitle = deleteTarget.title;
    const needsCancel = deleteTarget.status === "PROCESSING";
    setDeletingId(targetId);
    setError(null);
    setSuccessMsg(null);

    try {
      if (needsCancel) {
        await api.cancelProject(targetId);
      }
      await api.deleteProject(targetId);
      invalidateProjectCache(targetId);
      setProjects((prev) => prev.filter((p) => p.project_id !== targetId));
      setDeleteTarget(null);
      setSuccessMsg(`Deleted project "${targetTitle}" (${targetId}).`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to delete project");
      setDeleteTarget(null);
      await refresh(true);
    } finally {
      setDeletingId(null);
    }
  };

  const completedCount = projects.filter(
    (p) => p.status === "COMPLETED"
  ).length;
  const processingCount = projects.filter(
    (p) => p.status === "CREATED" || p.status === "PROCESSING"
  ).length;
  const failedCount = projects.filter((p) => p.status === "FAILED").length;

  return (
    <div className="max-w-7xl mx-auto space-y-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-bold tracking-tight text-slate-100">
            Dashboard
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Monitor automated annotation projects, retry failed jobs, and preview completed videos.
          </p>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          <button
            onClick={load}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-slate-700 bg-slate-800/60 hover:bg-slate-800 text-sm text-slate-300 transition"
          >
            <RefreshCw className="h-4 w-4" />
            Refresh
          </button>
          <Link
            href="/create"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-sm transition"
          >
            <PlusCircle className="h-4 w-4" />
            Create New Video
          </Link>
        </div>
      </div>

      {/* Dynamic Statistics */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="rounded-xl border border-slate-800 bg-[#0e1526] p-5">
          <div className="flex items-center justify-between text-slate-400 text-sm">
            <span>Completed Videos</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
          </div>
          <p className="text-3xl font-bold text-slate-100 mt-2">
            {completedCount}
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-[#0e1526] p-5">
          <div className="flex items-center justify-between text-slate-400 text-sm">
            <span>Created / Processing</span>
            <Clock className="h-4 w-4 text-sky-400 shrink-0" />
          </div>
          <p className="text-3xl font-bold text-slate-100 mt-2">
            {processingCount}
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-[#0e1526] p-5">
          <div className="flex items-center justify-between text-slate-400 text-sm">
            <span>Total Projects</span>
            <Video className="h-4 w-4 text-indigo-400 shrink-0" />
          </div>
          <p className="text-3xl font-bold text-slate-100 mt-2">
            {projects.length}
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-[#0e1526] p-5">
          <div className="flex items-center justify-between text-slate-400 text-sm">
            <span>Failed Projects</span>
            <AlertTriangle className="h-4 w-4 text-rose-400 shrink-0" />
          </div>
          <p className="text-3xl font-bold text-slate-100 mt-2">
            {failedCount}
          </p>
        </div>
      </div>

      {successMsg && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4 flex items-center justify-between gap-3 text-sm text-emerald-300">
          <div className="flex items-center gap-3 min-w-0">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span className="truncate">{successMsg}</span>
          </div>
          <button
            onClick={() => setSuccessMsg(null)}
            className="text-emerald-400 hover:text-emerald-200 shrink-0"
            aria-label="Dismiss"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 flex items-center justify-between gap-3 text-sm text-rose-300">
          <div className="flex items-center gap-3 min-w-0">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span className="break-words">{error}</span>
          </div>
          <button
            onClick={() => setError(null)}
            className="text-rose-400 hover:text-rose-200 shrink-0"
            aria-label="Dismiss"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Project List */}
      <div className="rounded-xl border border-slate-800 bg-[#0e1526] overflow-hidden">
        <div className="px-5 sm:px-6 py-3.5 border-b border-slate-800 flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-2">
            {(
              [
                { key: "my", label: "My Projects", count: projects.length },
                { key: "all", label: "All Projects", count: projects.length },
              ] as const
            ).map((tab) => {
              const active = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  onClick={() => setActiveTab(tab.key)}
                  className={`inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-medium transition ${
                    active
                      ? "bg-sky-500/20 text-sky-300 border border-sky-500/40"
                      : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/60 border border-transparent"
                  }`}
                >
                  <span>{tab.label}</span>
                  <span className="px-1.5 py-0.5 rounded-full bg-slate-800 text-[11px] text-slate-300">
                    {tab.count}
                  </span>
                </button>
              );
            })}
          </div>
          <span className="text-xs text-slate-500">
            {visibleProjects.length} project{visibleProjects.length === 1 ? "" : "s"}
          </span>
        </div>

        {loading ? (
          <div className="p-10 text-center text-sm text-slate-400 flex items-center justify-center gap-2">
            <Loader2 className="h-4 w-4 animate-spin text-sky-400" />
            Loading projects...
          </div>
        ) : visibleProjects.length === 0 ? (
          <div className="p-12 text-center space-y-3">
            <p className="text-slate-400 text-sm">
              No projects yet. Upload a question image and teacher narration to get started.
            </p>
            <Link
              href="/create"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-sky-500/15 border border-sky-500/30 text-sky-300 text-sm font-medium hover:bg-sky-500/25 transition"
            >
              <PlusCircle className="h-4 w-4" />
              Create First Video
            </Link>
          </div>
        ) : (
          <div className="divide-y divide-slate-800/80">
            {visibleProjects.map((p) => {
              const stats = (p.processing_info?.render_stats ?? {}) as Record<
                string,
                unknown
              >;
              const outRes = stats.width
                ? `${stats.width}×${stats.height}`
                : `${p.image_width}×${p.image_height}`;
              const errText = p.error_message || p.error;

              return (
                <div
                  key={p.project_id}
                  className="px-5 sm:px-6 py-4 space-y-2.5 hover:bg-slate-800/30 transition"
                >
                  <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <div className="flex items-center gap-2.5 flex-wrap">
                        <span className="font-semibold text-slate-100 truncate max-w-full">
                          {p.title}
                        </span>
                        <span
                          className={`inline-flex items-center justify-center text-[11px] px-2.5 py-0.5 rounded-full border font-semibold tracking-wide shrink-0 ${
                            STATUS_BADGE[p.status] || STATUS_BADGE.CREATED
                          }`}
                        >
                          {p.status}
                        </span>
                      </div>
                      <p className="text-xs text-slate-400 flex flex-wrap items-center gap-x-2 gap-y-0.5">
                        <span>{outRes}</span>
                        <span>•</span>
                        <span>{p.audio_duration.toFixed(1)}s audio</span>
                        <span>•</span>
                        <span>
                          {p.annotation_plan?.annotations.length ?? 0} annotations
                        </span>
                        <span>•</span>
                        <span>
                          ID:{" "}
                          <code className="text-slate-300">{p.project_id}</code>
                        </span>
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      <Link
                        href={`/projects/${p.project_id}/editor`}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-800/70 hover:bg-slate-800 text-xs font-medium text-slate-200 transition"
                      >
                        <Sliders className="h-3.5 w-3.5 text-sky-400" />
                        Editor
                      </Link>
                      {p.status === "FAILED" && (
                        <button
                          onClick={() => handleRetry(p.project_id)}
                          disabled={retryingId === p.project_id}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/15 border border-amber-500/30 hover:bg-amber-500/25 text-xs font-medium text-amber-300 transition disabled:opacity-50"
                        >
                          {retryingId === p.project_id ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <RotateCcw className="h-3.5 w-3.5" />
                          )}
                          Retry
                        </button>
                      )}
                      {p.status === "COMPLETED" && (
                        <>
                          <Link
                            href={`/projects/${p.project_id}/preview`}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 border border-emerald-500/30 hover:bg-emerald-500/25 text-xs font-medium text-emerald-300 transition"
                          >
                            <Play className="h-3.5 w-3.5" />
                            Preview
                          </Link>
                          <a
                            href={api.videoUrl(p.project_id, true)}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-800/70 hover:bg-slate-800 text-xs font-medium text-slate-200 transition"
                          >
                            <Download className="h-3.5 w-3.5 text-sky-400" />
                            MP4
                          </a>
                        </>
                      )}
                      <button
                        onClick={() => setDeleteTarget(p)}
                        disabled={deletingId === p.project_id}
                        title={
                          p.status === "PROCESSING"
                            ? "Cancel render & delete project"
                            : "Delete project"
                        }
                        aria-label={`Delete ${p.title}`}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-rose-500/30 bg-rose-500/10 hover:bg-rose-500/20 text-xs font-medium text-rose-400 transition disabled:opacity-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        <span className="hidden sm:inline">Delete</span>
                      </button>
                    </div>
                  </div>

                  {p.status === "FAILED" && errText && (
                    <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-300 flex items-start gap-2">
                      <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
                      <div className="min-w-0 break-words">
                        {p.failed_stage && (
                          <span className="font-semibold uppercase mr-2 text-rose-200">
                            [{p.failed_stage}]
                          </span>
                        )}
                        <span>{errText}</span>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Delete Confirmation Modal */}
      {deleteTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-modal-title"
        >
          <div className="w-full max-w-md rounded-xl border border-slate-800 bg-[#0e1526] p-6 shadow-2xl space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3 min-w-0">
                <div className="h-10 w-10 rounded-lg bg-rose-500/15 border border-rose-500/30 flex items-center justify-center text-rose-400 shrink-0">
                  <Trash2 className="h-5 w-5" />
                </div>
                <div className="min-w-0">
                  <h3
                    id="delete-modal-title"
                    className="text-base font-semibold text-slate-100"
                  >
                    Delete Project?
                  </h3>
                  <p className="text-xs text-slate-400 mt-0.5 truncate">
                    {deleteTarget.title} ({deleteTarget.project_id})
                  </p>
                </div>
              </div>
              <button
                onClick={() => setDeleteTarget(null)}
                disabled={Boolean(deletingId)}
                className="text-slate-400 hover:text-slate-200 shrink-0"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <p className="text-sm text-slate-300 leading-relaxed">
              Are you sure you want to permanently delete this project? This
              action cannot be undone.
            </p>

            {deleteTarget.status === "PROCESSING" && (
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
                This project is currently marked as processing. Confirming will
                safely cancel any active render before deleting.
              </div>
            )}

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                onClick={() => setDeleteTarget(null)}
                disabled={Boolean(deletingId)}
                className="px-4 py-2 rounded-lg border border-slate-700 bg-slate-800/70 hover:bg-slate-800 text-sm font-medium text-slate-200 transition disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                onClick={handleConfirmDelete}
                disabled={Boolean(deletingId)}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-rose-600 hover:bg-rose-500 text-sm font-semibold text-white transition disabled:opacity-50"
              >
                {deletingId ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Trash2 className="h-4 w-4" />
                )}
                {deletingId
                  ? "Deleting..."
                  : deleteTarget.status === "PROCESSING"
                  ? "Cancel Render & Delete"
                  : "Delete Project"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
