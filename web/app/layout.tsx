import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource/iosevka/400.css";
import "@fontsource/iosevka/500.css";
import "./globals.css";
import "./site.css";

export const metadata: Metadata = {
  title: "Locksmith",
  description: "Trade tools for Larson Legends.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
