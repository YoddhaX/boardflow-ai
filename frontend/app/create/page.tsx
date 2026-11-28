"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  Image as ImageIcon,
  Mic,
  Sparkles,
  Loader2,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";
import { api } from "@/services/api";

type StepKey = "idle" | "uploading" | "transcribing" | "planning" | "rendering" | "done";

export default function CreateVideoPage() {
  const router = useRouter();
  const [title, setTitle] = useState("");
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const [audioPreview, setAudioPreview] = useState<string | null>(null);
  const [step, setStep] = useState<StepKey>("idle");
  const [error, setError] = useState<string | null>(null);
  const [autoRender, setAutoRender] = useState(true);

  const onImageChange = (file: File | null) => {
    setImageFile(file);
    setError(null);
    if (file) {
      setImagePreview(URL.createObjectURL(file));
    } else {
      setImagePreview(null);
    }
  };

  const onAudioChange = (file: File | null) => {
    setAudioFile(file);
    setError(null);
    if (file) {
      setAudioPreview(URL.createObjectURL(file));
    } else {
      setAudioPreview(null);
    }
  };

  const handleStart = async () => {
    if (!imageFile || !audioFile) {
      setError("Please select both a background image and a narration audio file.");
      return;
    }

    setError(null);
    try {
      setStep("uploading");
      const uploaded = await api.uploadProject(imageFile, audioFile, title);

      setStep("transcribing");
      await api.transcribe(uploaded.project_id);

      setStep("planning");
      await api.generateAnnotations(uploaded.project_id, true);

      if (autoRender) {
        setStep("rendering");
        await api.renderVideo(uploaded.project_id);
        setStep("done");
        router.push(`/projects/${uploaded.project_id}/preview`);
      } else {
        setStep("done");
        router.push(`/projects/${uploaded.project_id}/editor`);
      }
    } catch (e) {
      setStep("idle");
      setError(e instanceof Error ? e.message : "Processing failed");
    }
  };

  const isRunning = step !== "idle" && step !== "done";

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-100">
          Create New Annotated Video
        </h1>
        <p className="text-sm text-slate-400 mt-1">
          Upload a question whiteboard image and teacher narration audio to generate a synchronized 1080p explanation video.
        </p>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 flex items-center gap-3 text-sm text-rose-300">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="rounded-xl border border-slate-800 bg-[#0e1526] p-6 space-y-6">
        <div>
          <label className="block text-sm font-medium text-slate-300 mb-2">
            Project Title
          </label>
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g., Kinematics — Projectile Motion Q3"
            className="w-full rounded-lg border border-slate-700 bg-slate-900/80 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
          />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* Image Upload */}
          <div className="space-y-3">
            <label className="block text-sm font-medium text-slate-300">
              Background Question Image (PNG, JPG, JPEG)
            </label>
            <label className="flex flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-700 hover:border-sky-500/60 bg-slate-900/50 p-6 cursor-pointer transition">
              <ImageIcon className="h-8 w-8 text-sky-400 mb-2" />
              <span className="text-sm font-medium text-slate-200">
                {imageFile ? imageFile.name : "Choose question image"}
              </span>
              <span className="text-xs text-slate-500 mt-1">
                PNG or JPG with diagram/solution space
              </span>
              <input
                type="file"
                accept=".png,.jpg,.jpeg"
                className="hidden"
                onChange={(e) => onImageChange(e.target.files?.[0] ?? null)}
              />
            </label>
            {imagePreview && (
              <div className="rounded-lg overflow-hidden border border-slate-800 bg-black">
                <img
                  src={imagePreview}
                  alt="Background preview"
                  className="w-full h-44 object-contain"
                />
              </div>
            )}
          </div>

          {/* Audio Upload */}
          <div className="space-y-3">
            <label className="block text-sm font-medium text-slate-300">
              Teacher Narration Audio (MP3, WAV, M4A)
            </label>
            <label className="flex flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-700 hover:border-emerald-500/60 bg-slate-900/50 p-6 cursor-pointer transition">
              <Mic className="h-8 w-8 text-emerald-400 mb-2" />
              <span className="text-sm font-medium text-slate-200">
                {audioFile ? audioFile.name : "Choose narration audio"}
              </span>
              <span className="text-xs text-slate-500 mt-1">
                MP3, WAV, or M4A explanation
              </span>
              <input
                type="file"
                accept=".mp3,.wav,.m4a,.mpeg"
                className="hidden"
                onChange={(e) => onAudioChange(e.target.files?.[0] ?? null)}
              />
            </label>
            {audioPreview && (
              <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-3">
                <audio controls src={audioPreview} className="w-full" />
              </div>
            )}
          </div>
        </div>

        <div className="flex items-center justify-between pt-2 border-t border-slate-800">
          <label className="flex items-center gap-2.5 text-sm text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={autoRender}
              onChange={(e) => setAutoRender(e.target.checked)}
              className="rounded border-slate-600 bg-slate-800 text-sky-500"
            />
            Automatically render 1080p MP4 after generating annotation plan
          </label>

          <button
            onClick={handleStart}
            disabled={isRunning}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-sky-500 hover:bg-sky-400 disabled:opacity-50 text-slate-950 font-semibold text-sm transition"
          >
            {isRunning ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Sparkles className="h-4 w-4" />
            )}
            {isRunning ? "Processing Pipeline..." : "Start AI Processing"}
          </button>
        </div>

        {step !== "idle" && (
          <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4 space-y-2 text-xs">
            {[
              { key: "uploading", label: "1. Uploading & validating media" },
              { key: "transcribing", label: "2. Transcribing narration with Whisper (word timestamps)" },
              { key: "planning", label: "3. Generating synchronized annotation plan" },
              ...(autoRender
                ? [{ key: "rendering", label: "4. Rendering 1080p animated MP4 video" }]
                : []),
            ].map((s) => {
              const order = ["uploading", "transcribing", "planning", "rendering", "done"];
              const curIdx = order.indexOf(step);
              const sIdx = order.indexOf(s.key);
              const done = curIdx > sIdx;
              const active = curIdx === sIdx;
              return (
                <div key={s.key} className="flex items-center gap-2.5">
                  {done ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  ) : active ? (
                    <Loader2 className="h-4 w-4 text-sky-400 animate-spin" />
                  ) : (
                    <div className="h-4 w-4 rounded-full border border-slate-700" />
                  )}
                  <span
                    className={
                      done
                        ? "text-emerald-300"
                        : active
                        ? "text-sky-300 font-medium"
                        : "text-slate-500"
                    }
                  >
                    {s.label}
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
