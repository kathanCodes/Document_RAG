import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "DocuQuery AI — Intelligent Document Q&A",
  description:
    "Upload a PDF, DOCX or TXT document and get source-backed answers powered by retrieval-augmented generation.",
  openGraph: {
    title: "DocuQuery AI — Intelligent Document Q&A",
    description: "Ask questions about your documents and see the exact passages each answer comes from.",
    type: "website",
  },
  icons: { icon: "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>⚡</text></svg>" },
};

export const viewport: Viewport = {
  themeColor: "#0A0A10",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
