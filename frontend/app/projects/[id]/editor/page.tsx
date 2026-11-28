"use client";

import { useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import {
  Save,
  Play,
  Loader2,
  Plus,
  Trash2,
  ArrowLeft,
  Clock,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";
import { api, AnnotationItem } from "@/services/api";
import { invalidateProjectCache, useProject } from "@/services/projectStore";

export default function AnnotationEditorPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const projectId = params.id;

  const { project, setProject, loading, error, setError } = useProject(projectId);
  const [annotations, setAnnotations] = useState<AnnotationItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [currentTime, setCurrentTime] = useState<number>(0);
  const [initialized, setInitialized] = useState(false);
  const [saving, setSaving] = useState(false);
  const [rendering, setRendering] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const imageSrc = useMemo(() => api.imageUrl(projectId), [projectId]);

  useEffect(() => {
    if (!project || initialized) return;
    const list = project.annotation_plan?.annotations ?? [];
    setAnnotations(list);
    if (list.length > 0) setSelectedId(list[0].id);
    setCurrentTime(project.audio_duration);
    setInitialized(true);
  }, [project, initialized]);

  const selected = annotations.find((a) => a.id === selectedId) ?? null;

  const updateSelected = (patch: Partial<AnnotationItem>) => {
    if (!selectedId) return;
    setAnnotations((prev) =>
      prev.map((a) => (a.id === selectedId ? { ...a, ...patch } : a))
    );
  };

  const addAnnotation = () => {
    const newId = `ann_${Date.now().toString().slice(-4)}`;
    const item: AnnotationItem = {
      id: newId,
      start_time: Math.max(0, Number((currentTime - 1).toFixed(1))),
      end_time: Number(Math.max(1, currentTime).toFixed(1)),
      type: "handwriting",
      content: "New step",
      position: { x: 100, y: 300 },
      color: "#FFFFFF",
      stroke_width: 3,
      font_size: 34,
      animation: "write",
    };
    setAnnotations((prev) => [...prev, item]);
    setSelectedId(newId);
  };

  const deleteSelected = () => {
    if (!selectedId) return;
    setAnnotations((prev) => prev.filter((a) => a.id !== selectedId));
    setSelectedId(null);
  };

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    setMessage(null);
    try {
      const updated = await api.updateAnnotations(projectId, annotations);
      invalidateProjectCache(projectId);
      setProject(updated);
      setAnnotations(updated.annotation_plan?.annotations ?? []);
      setMessage("Annotations saved & synchronized.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setSaving(false);
    }
  };

  const handleRender = async () => {
    setRendering(true);
    setError(null);
    try {
      await api.updateAnnotations(projectId, annotations);
      await api.renderVideo(projectId);
      invalidateProjectCache(projectId);
      router.push(`/projects/${projectId}/preview`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Render failed");
      setRendering(false);
    }
  };

  const handleCanvasClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!selected || !project) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const rx = (e.clientX - rect.left) / rect.width;
    const ry = (e.clientY - rect.top) / rect.height;
    updateSelected({
      position: {
        x: Math.round(rx * project.image_width),
        y: Math.round(ry * project.image_height),
      },
    });
  };

  if (loading) {
    return <div className="p-8 text-sm text-slate-400">Loading editor...</div>;
  }

  if (!project) {
    return (
      <div className="p-8 text-sm text-rose-400">
        {error || "Project not found"}
      </div>
    );
  }

  const duration = Math.max(1, project.audio_duration);

  return (
    <div className="max-w-7xl mx-auto space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="flex items-center gap-3">
          <Link
            href="/"
            className="p-2 rounded-lg border border-slate-800 bg-slate-900 hover:bg-slate-800 text-slate-400"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div>
            <h1 className="text-xl font-bold text-slate-100">
              Annotation Editor — {project.title}
            </h1>
            <p className="text-xs text-slate-400">
              Click anywhere on the board to reposition the selected annotation, or edit timestamps below.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={handleSave}
            disabled={saving}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 text-sm text-slate-200 transition"
          >
            {saving ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Save className="h-4 w-4" />
            )}
            Save Plan
          </button>
          <button
            onClick={handleRender}
            disabled={rendering}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-sm transition"
          >
            {rendering ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Play className="h-4 w-4" />
            )}
            {rendering ? "Rendering 1080p..." : "Render MP4"}
          </button>
        </div>
      </div>

      {message && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-300 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4" />
          {message}
        </div>
      )}
      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300 flex items-center gap-2">
          <AlertCircle className="h-4 w-4" />
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Canvas + Timeline */}
        <div className="lg:col-span-2 space-y-4">
          <div
            onClick={handleCanvasClick}
            className="relative w-full rounded-xl overflow-hidden border border-slate-800 bg-black cursor-crosshair select-none"
            style={{
              aspectRatio: `${project.image_width} / ${project.image_height}`,
            }}
          >
            <img
              src={imageSrc}
              alt="Question board"
              className="w-full h-full object-contain pointer-events-none"
            />
            {annotations
              .filter((a) => currentTime >= a.start_time)
              .map((a) => {
                const leftPct = (a.position.x / project.image_width) * 100;
                const topPct = (a.position.y / project.image_height) * 100;
                const isSelected = a.id === selectedId;
                return (
                  <div
                    key={a.id}
                    onClick={(ev) => {
                      ev.stopPropagation();
                      setSelectedId(a.id);
                    }}
                    style={{
                      left: `${leftPct}%`,
                      top: `${topPct}%`,
                      color: a.type === "highlight" ? "#000" : a.color,
                      backgroundColor:
                        a.type === "highlight"
                          ? "rgba(255, 255, 0, 0.35)"
                          : "transparent",
                    }}
                    className={`absolute px-1.5 py-0.5 rounded text-xs sm:text-sm font-medium whitespace-nowrap transition ${
                      isSelected
                        ? "ring-2 ring-sky-400 bg-sky-500/10"
                        : "hover:ring-1 hover:ring-slate-400"
                    }`}
                  >
                    {a.type === "arrow"
                      ? `→ ${a.content}`
                      : a.type === "circle"
                      ? `◯ ${a.content}`
                      : a.content}
                  </div>
                );
              })}
          </div>

          {/* Timeline Scrubber */}
          <div className="rounded-xl border border-slate-800 bg-[#0e1526] p-4 space-y-3">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span className="flex items-center gap-1.5 font-medium text-slate-200">
                <Clock className="h-3.5 w-3.5 text-sky-400" />
                Timeline Preview
              </span>
              <span>
                {currentTime.toFixed(2)}s / {duration.toFixed(2)}s
              </span>
            </div>
            <input
              type="range"
              min={0}
              max={duration}
              step={0.05}
              value={currentTime}
              onChange={(e) => setCurrentTime(parseFloat(e.target.value))}
              className="w-full accent-sky-500"
            />
            <div className="space-y-1.5 max-h-36 overflow-y-auto pr-1">
              {annotations.map((a) => {
                const left = (a.start_time / duration) * 100;
                const width = Math.max(
                  2,
                  ((a.end_time - a.start_time) / duration) * 100
                );
                return (
                  <div
                    key={a.id}
                    onClick={() => {
                      setSelectedId(a.id);
                      setCurrentTime(a.end_time);
                    }}
                    className={`relative h-6 rounded bg-slate-900 border cursor-pointer flex items-center px-2 text-[11px] ${
                      a.id === selectedId
                        ? "border-sky-500 text-sky-200"
                        : "border-slate-800 text-slate-400"
                    }`}
                  >
                    <div
                      style={{ left: `${left}%`, width: `${width}%` }}
                      className="absolute top-0 bottom-0 bg-sky-500/25 rounded"
                    />
                    <span className="relative z-10 truncate">
                      [{a.start_time.toFixed(1)}s–{a.end_time.toFixed(1)}s]{" "}
                      {a.type}: {a.content}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* Inspector Panel */}
        <div className="rounded-xl border border-slate-800 bg-[#0e1526] p-5 space-y-5 h-fit">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold text-slate-200 text-sm">
              Annotations ({annotations.length})
            </h2>
            <button
              onClick={addAnnotation}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-sky-500/15 border border-sky-500/30 text-sky-300 text-xs font-medium hover:bg-sky-500/25"
            >
              <Plus className="h-3.5 w-3.5" />
              Add
            </button>
          </div>

          {selected ? (
            <div className="space-y-3.5 text-xs">
              <div>
                <label className="block text-slate-400 mb-1">Content</label>
                <input
                  type="text"
                  value={selected.content}
                  onChange={(e) => updateSelected({ content: e.target.value })}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-slate-100"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-400 mb-1">Type</label>
                  <select
                    value={selected.type}
                    onChange={(e) =>
                      updateSelected({
                        type: e.target.value as AnnotationItem["type"],
                      })
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-2 text-slate-100"
                  >
                    <option value="handwriting">handwriting</option>
                    <option value="highlight">highlight</option>
                    <option value="text">text</option>
                    <option value="circle">circle</option>
                    <option value="arrow">arrow</option>
                    <option value="line">line</option>
                    <option value="diagram">diagram</option>
                  </select>
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">Color</label>
                  <input
                    type="color"
                    value={selected.color}
                    onChange={(e) => updateSelected({ color: e.target.value })}
                    className="w-full h-9 rounded-lg border border-slate-700 bg-slate-900 px-1"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-400 mb-1">
                    Start Time (s)
                  </label>
                  <input
                    type="number"
                    step="0.1"
                    min="0"
                    value={selected.start_time}
                    onChange={(e) =>
                      updateSelected({
                        start_time: parseFloat(e.target.value) || 0,
                      })
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">
                    End Time (s)
                  </label>
                  <input
                    type="number"
                    step="0.1"
                    min="0.1"
                    value={selected.end_time}
                    onChange={(e) =>
                      updateSelected({
                        end_time: parseFloat(e.target.value) || 0.5,
                      })
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-slate-100"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-400 mb-1">X (px)</label>
                  <input
                    type="number"
                    value={selected.position.x}
                    onChange={(e) =>
                      updateSelected({
                        position: {
                          ...selected.position,
                          x: parseInt(e.target.value, 10) || 0,
                        },
                      })
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">Y (px)</label>
                  <input
                    type="number"
                    value={selected.position.y}
                    onChange={(e) =>
                      updateSelected({
                        position: {
                          ...selected.position,
                          y: parseInt(e.target.value, 10) || 0,
                        },
                      })
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-slate-100"
                  />
                </div>
              </div>

              <button
                onClick={deleteSelected}
                className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg border border-rose-500/30 bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 font-medium"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Delete Annotation
              </button>
            </div>
          ) : (
            <p className="text-xs text-slate-500">
              Select an annotation from the timeline or canvas to edit it.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
