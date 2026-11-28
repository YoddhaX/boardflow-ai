import type { Metadata } from "next";
import "./globals.css";
import { Sidebar } from "@/components/Sidebar";

export const metadata: Metadata = {
  title: "BoardFlow AI — Automated Annotation System",
  description:
    "AI-Powered Automated Annotation System for Educational Whiteboard Videos",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen flex flex-col lg:flex-row bg-[#090d16] text-slate-100 antialiased overflow-x-hidden">
        <Sidebar />
        <main className="flex-1 min-w-0 overflow-y-auto p-4 sm:p-6 lg:p-8">
          {children}
        </main>
      </body>
    </html>
  );
}
