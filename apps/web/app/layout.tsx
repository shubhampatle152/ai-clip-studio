import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Clip Studio",
  description: "Turn long videos into short, shareable clips with AI.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
