import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";

import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Skycar analysis",
  description: "Private driving analysis for Skycar trips.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full bg-[#10140f] text-stone-100">
        <header className="border-b border-white/10">
          <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-4">
            <Link href="/" className="text-sm font-semibold tracking-[0.18em] text-amber-200 uppercase">
              Skycar analysis
            </Link>
            <p className="text-xs text-stone-400">Private review. Footage stays on the owner’s machine.</p>
          </div>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-5 py-8">{children}</main>
        <footer className="mx-auto max-w-6xl px-5 py-6 text-xs text-stone-500">
          Addresses and speed limits © OpenStreetMap contributors.
        </footer>
      </body>
    </html>
  );
}
