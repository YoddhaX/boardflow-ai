"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  PlusCircle,
  Sliders,
  Video,
  Sparkles,
  Menu,
  X,
} from "lucide-react";

const navItems = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/create", label: "Create New Video", icon: PlusCircle },
];

export function Sidebar() {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  const sidebarContent = (
    <div className="flex flex-col justify-between h-full">
      <div>
        <div className="px-5 py-5 border-b border-slate-800/80 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-lg bg-sky-500/20 border border-sky-400/30 flex items-center justify-center text-sky-400 shrink-0">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-semibold text-slate-100 tracking-tight">
                BoardFlow AI
              </p>
              <p className="text-[11px] text-slate-400">
                Automated Annotation
              </p>
            </div>
          </div>
          <button
            onClick={() => setMobileOpen(false)}
            className="lg:hidden p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800"
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="p-3 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={`flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  active
                    ? "bg-sky-500/15 text-sky-300 border border-sky-500/30"
                    : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </Link>
            );
          })}

          <div className="pt-4 px-3">
            <p className="text-[11px] uppercase tracking-wider text-slate-500 font-semibold mb-2">
              Project Workspace
            </p>
            <div className="space-y-1 text-xs text-slate-400">
              <div
                className={`flex items-center gap-2.5 px-2.5 py-2 rounded-md ${
                  pathname.includes("/editor")
                    ? "bg-slate-800/80 text-sky-300"
                    : "text-slate-500"
                }`}
              >
                <Sliders className="h-3.5 w-3.5 shrink-0" />
                <span>Annotation Editor</span>
              </div>
              <div
                className={`flex items-center gap-2.5 px-2.5 py-2 rounded-md ${
                  pathname.includes("/preview")
                    ? "bg-slate-800/80 text-emerald-300"
                    : "text-slate-500"
                }`}
              >
                <Video className="h-3.5 w-3.5 shrink-0" />
                <span>Video Preview</span>
              </div>
            </div>
          </div>
        </nav>
      </div>

      <div className="p-4 border-t border-slate-800/80 text-xs text-slate-500">
        <p className="font-medium text-slate-400">Physics Wallah</p>
        <p>Screening Assignment 2026–27</p>
      </div>
    </div>
  );

  return (
    <>
      {/* Mobile / Tablet Top Bar */}
      <div className="lg:hidden sticky top-0 z-30 flex items-center justify-between px-4 py-3 border-b border-slate-800/80 bg-[#0d1322]/95 backdrop-blur">
        <div className="flex items-center gap-2.5">
          <div className="h-8 w-8 rounded-lg bg-sky-500/20 border border-sky-400/30 flex items-center justify-center text-sky-400">
            <Sparkles className="h-4 w-4" />
          </div>
          <span className="text-sm font-semibold text-slate-100">
            BoardFlow AI
          </span>
        </div>
        <button
          onClick={() => setMobileOpen(true)}
          className="p-2 rounded-lg border border-slate-800 bg-slate-900 text-slate-300 hover:bg-slate-800"
          aria-label="Open navigation"
        >
          <Menu className="h-4 w-4" />
        </button>
      </div>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="lg:hidden fixed inset-0 z-40 flex">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-50 w-64 max-w-[80vw] bg-[#0d1322] border-r border-slate-800/80 h-full">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Desktop Fixed Sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 border-r border-slate-800/80 bg-[#0d1322] sticky top-0 h-screen">
        {sidebarContent}
      </aside>
    </>
  );
}
