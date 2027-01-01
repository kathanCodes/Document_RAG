"use client";

import { motion } from "framer-motion";
import { useRef } from "react";

interface DocumentBrowserProps {
  documents: string[];
  onUpload: (file: File) => void;
  onClear: () => void;
  isUploading: boolean;
}

export default function DocumentBrowser({ documents, onUpload, onClear, isUploading }: DocumentBrowserProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);

  return (
    <div className="flex flex-col gap-2 w-full h-full p-5 glass rounded-2xl md:rounded-[24px]">
      <h2 className="text-xs font-bold text-text-muted uppercase tracking-widest mb-3 flex items-center gap-2">
        <span className="w-2 h-2 rounded-full bg-primary/80" aria-hidden="true" />
        Available Documents
      </h2>
      {documents.length === 0 ? (
        <div className="flex-1 flex flex-col items-center justify-center opacity-60 py-6">
          <span className="text-2xl mb-2" aria-hidden="true">📁</span>
          <p className="text-sm text-text-dim text-center">No documents uploaded yet.</p>
        </div>
      ) : (
        <ul className="space-y-2 overflow-y-auto custom-scrollbar pr-1 flex-1">
          {documents.map((doc, idx) => (
            <motion.li
              key={doc}
              initial={{ opacity: 0, x: -10 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: idx * 0.05, ease: "easeOut" }}
              className="flex items-center gap-3 p-3 rounded-xl bg-surface/30 border border-border/50"
              title={doc}
            >
              <div
                className="w-8 h-8 shrink-0 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center text-primary"
                aria-hidden="true"
              >
                📄
              </div>
              <span className="text-sm text-foreground truncate font-medium">{doc}</span>
            </motion.li>
          ))}
        </ul>
      )}

      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,.docx,.txt"
        className="hidden"
        aria-hidden="true"
        tabIndex={-1}
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) onUpload(file);
          e.target.value = ""; // allow re-selecting the same file
        }}
      />
      <div className="flex gap-2 pt-2">
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          disabled={isUploading}
          className="flex-1 rounded-xl border border-primary/40 bg-primary/10 px-3 py-2 text-xs font-semibold text-accent hover:bg-primary/20 disabled:opacity-50 cursor-pointer disabled:cursor-wait transition-colors"
        >
          {isUploading ? "Indexing…" : "+ Add document"}
        </button>
        <button
          type="button"
          onClick={onClear}
          disabled={isUploading || documents.length === 0}
          className="rounded-xl border border-border/60 px-3 py-2 text-xs font-semibold text-text-muted hover:text-foreground hover:border-red-400/50 disabled:opacity-50 cursor-pointer disabled:cursor-not-allowed transition-colors"
        >
          Clear all
        </button>
      </div>
    </div>
  );
}
