"use client";

import { motion } from "framer-motion";
import SourceCard from "./SourceCard";
import type { AskResponse, Source } from "@/lib/api";

interface ChatMessageProps {
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
  chunksCount?: number;
  mode?: AskResponse["mode"];
  notice?: string | null;
  index: number;
  onViewSource?: (source: Source) => void;
}

export default function ChatMessage({
  role,
  content,
  sources,
  chunksCount,
  mode = "ai",
  notice,
  index,
  onViewSource,
}: ChatMessageProps) {
  if (role === "user") {
    return (
      <motion.div
        initial={{ opacity: 0, x: 20 }}
        animate={{ opacity: 1, x: 0 }}
        transition={{ duration: 0.4, delay: 0.05 * index, ease: "easeOut" }}
        className="ml-[15%] my-4 p-5 px-6 rounded-[24px_24px_6px_24px] text-white text-[0.95rem] leading-relaxed shadow-lg"
        style={{
          background: "linear-gradient(135deg, #6C63FF, #5A52E0)",
          boxShadow: "0 8px 24px rgba(108, 99, 255, 0.2)",
        }}
      >
        {content}
      </motion.div>
    );
  }

  return (
    <motion.div
      initial={{ opacity: 0, x: -20 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ duration: 0.4, delay: 0.05 * index, ease: "easeOut" }}
      className="mr-[5%] my-4 p-6 px-7 rounded-[24px_24px_24px_6px] border border-border/80 text-foreground text-[0.95rem] leading-[1.8] shadow-md backdrop-blur-md"
      style={{ background: "rgba(22, 25, 36, 0.75)" }}
    >
      {/* Who wrote the answer */}
      <div className="flex items-center gap-2 mb-4 text-[0.75rem] text-primary font-bold uppercase tracking-widest">
        <span className="pulse-dot" />
        {mode === "ai" ? "DocuQuery AI" : "Best-matching passages"} <span className="text-border">·</span>{" "}
        {chunksCount ?? 0} {chunksCount === 1 ? "source" : "sources"}
      </div>

      {notice && <p className="mb-4 text-xs leading-relaxed text-yellow-200">{notice}</p>}

      {/* Answer */}
      <div className="whitespace-pre-wrap font-light text-text-muted/90">{content}</div>

      {/* Sources */}
      {sources && sources.length > 0 && (
        <div className="mt-6 pt-4 border-t border-border/40">
          <p className="text-[0.75rem] text-text-dim mb-3 font-medium uppercase tracking-wider">Related Sources</p>
          <div className="flex flex-wrap gap-3">
            {sources.map((src, i) => (
              <SourceCard key={i} source={src} index={i} onClick={() => onViewSource?.(src)} />
            ))}
          </div>
        </div>
      )}
    </motion.div>
  );
}
