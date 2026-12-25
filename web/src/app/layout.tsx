import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = { title: "Job Alert", description: "A calmer way to find jobs that fit your search." };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
