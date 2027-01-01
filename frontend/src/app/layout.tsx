import type { Metadata, Viewport } from "next";

import { AuthGate } from "@/components/AuthGate";
import { SwRegister } from "@/components/SwRegister";
import { AuthProvider } from "@/lib/auth";
import "./globals.css";

export const metadata: Metadata = {
  title: "AAU Campus Q&A Forum with Reputation",
  description:
    "Verified academic Q&A, official procedures, course resources, and reputation for Addis Ababa University's School of Information Science.",
  manifest: "/manifest.webmanifest",
  icons: { icon: "/icon.svg" },
};

export const viewport: Viewport = {
  themeColor: "#ffffff",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <SwRegister />
        <AuthProvider>
          <AuthGate>{children}</AuthGate>
        </AuthProvider>
      </body>
    </html>
  );
}
