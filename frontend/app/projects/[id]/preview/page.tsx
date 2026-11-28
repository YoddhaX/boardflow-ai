"use client";

import { useMemo } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import {
  Download,
  Sliders,
  ArrowLeft,
  CheckCircle2,
  Film,
  FileText,
} from "lucide-react";
import { api } from "@/services/api";
import { useProject } from "@/services/projectStore";

export default function VideoPreviewPage() {
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const { project, loading, error } = useProject(projectId);
  const videoSrc = useMemo(() => api.videoUrl(projectId), [projectId]);
  const downloadSrc = useMemo(() => api.videoUrl(projectId, true), [projectId]);

  if (loading) {
    return <div className="p-8 text-sm text-slate-400">Loading preview...</div>;
  }

  if (!project) {
    return (
      <div className="p-8 text-sm text-rose-400">
        {error || "Project not found"}
      </div>
    );
  }

  const stats = (project.processing_info?.render_stats ?? {}) as Record<
    string,
    number | string
  >;

  return (
    <div className="max-w-5xl mx-auto space-y-6">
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
              {project.title}
            </h1>
            <p className="text-xs text-slate-400">
              Rendered Educational Whiteboard Video
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <Link
            href={`/projects/${projectId}/editor`}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 text-sm text-slate-200 transition"
          >
            <Sliders className="h-4 w-4 text-sky-400" />
            Edit Annotations
          </Link>
          {project.status === "COMPLETED" && (
            <a
              href={downloadSrc}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-sm transition"
            >
              <Download className="h-4 w-4" />
              Download MP4
            </a>
          )}
        </div>
      </div>

      {/* Video Player */}
      <div className="rounded-xl border border-slate-800 bg-black overflow-hidden">
        {project.status === "COMPLETED" ? (
          <video
            controls
            playsInline
            preload="metadata"
            src={videoSrc}
            className="w-full aspect-video"
          />
        ) : (
          <div className="aspect-video flex flex-col items-center justify-center text-slate-400 text-sm space-y-2">
            <Film className="h-8 w-8 text-slate-600" />
            <p>Video not rendered yet. Open the Annotation Editor to render.</p>
          </div>
        )}
      </div>

      {/* Processing Info + Transcript */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="rounded-xl border border-slate-800 bg-[#0e1526] p-5 space-y-3">
          <h2 className="font-semibold text-slate-200 text-sm flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
            Processing Information
          </h2>
          <dl className="grid grid-cols-2 gap-y-2 text-xs">
            <dt className="text-slate-400">Status</dt>
            <dd className="text-slate-200 capitalize">{project.status}</dd>
            <dt className="text-slate-400">Resolution</dt>
            <dd className="text-slate-200">
              {stats.width ? `${stats.width}×${stats.height}` : "1920×1080"} @{" "}
              {stats.fps ?? 24}fps
            </dd>
            <dt className="text-slate-400">Duration</dt>
            <dd className="text-slate-200">
              {project.audio_duration.toFixed(2)}s
            </dd>
            <dt className="text-slate-400">Annotations</dt>
            <dd className="text-slate-200">
              {project.annotation_plan?.annotations.length ?? 0}
            </dd>
            <dt className="text-slate-400">Transcription Time</dt>
            <dd className="text-slate-200">
              {String(project.processing_info?.transcription_sec ?? "—")}s
            </dd>
            <dt className="text-slate-400">Render Time</dt>
            <dd className="text-slate-200">
              {String(project.processing_info?.render_sec ?? "—")}s
            </dd>
          </dl>
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#0e1526] p-5 space-y-3">
          <h2 className="font-semibold text-slate-200 text-sm flex items-center gap-2">
            <FileText className="h-4 w-4 text-sky-400" />
            Narration Transcript
          </h2>
          <p className="text-xs text-slate-300 leading-relaxed max-h-40 overflow-y-auto">
            {project.transcript?.full_text || "No transcript available."}
          </p>
        </div>
      </div>
    </div>
  );
}
