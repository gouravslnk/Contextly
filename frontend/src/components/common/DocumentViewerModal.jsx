import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ExternalLink, FileText, X } from "lucide-react";
import { api } from "../../services/api";
import { Badge, Button } from "../ui/primitives";

export function DocumentViewerModal({ documentId, title, targetPage, highlightQuote, onClose }) {
  const dialogRef = useRef(null);
  const [fileError, setFileError] = useState("");

  useEffect(() => {
    const el = dialogRef.current;
    if (!el) return;
    if (documentId && !el.open) el.showModal();
    else if (!documentId && el.open) el.close();
  }, [documentId]);

  useEffect(() => {
    setFileError("");
  }, [documentId]);

  const { data: chunks = [], isLoading } = useQuery({
    queryKey: ["doc-chunks", documentId],
    queryFn: () => api.getDocumentChunks(documentId),
    enabled: !!documentId,
  });

  if (!documentId) return <dialog ref={dialogRef} className="ctx-dialog" />;

  return (
    <dialog
      ref={dialogRef}
      className="ctx-dialog w-full"
      aria-labelledby="doc-viewer-title"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      <div className="flex max-h-[86dvh] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl dark:border-slate-800 dark:bg-slate-900">
        <header className="flex items-center justify-between gap-3 border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <div className="flex min-w-0 items-center gap-2.5">
            <FileText className="h-5 w-5 shrink-0 text-indigo-500" aria-hidden="true" />
            <div className="min-w-0">
              <h1 id="doc-viewer-title" className="truncate text-base font-semibold">
                {title || "Document Reader"}
              </h1>
              {targetPage ? <p className="text-xs text-slate-500">Focused on Page {targetPage}</p> : null}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={async () => {
                setFileError("");
                try {
                  await api.openDocumentFile(documentId);
                } catch (err) {
                  setFileError(err?.message || "Original file unavailable.");
                }
              }}
            >
              <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
              Original
            </Button>
            <Button variant="ghost" size="icon" onClick={onClose} aria-label="Close document preview" autoFocus>
              <X className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </header>

        <div className="flex-1 space-y-3 overflow-y-auto p-5">
          {fileError && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-200">
              {fileError}
            </div>
          )}
          {highlightQuote && (
            <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-3 text-xs dark:border-indigo-900 dark:bg-indigo-950/40">
              <span className="font-semibold text-indigo-700 dark:text-indigo-300">Cited quote: </span>
              <span className="text-slate-700 dark:text-slate-200">“{highlightQuote}”</span>
            </div>
          )}
          {isLoading ? (
            <p className="py-8 text-center text-sm text-slate-500">Loading indexed passages…</p>
          ) : chunks.length === 0 ? (
            <p className="py-8 text-center text-sm text-slate-500">No indexed chunks available for this document yet.</p>
          ) : (
            chunks.map((chunk) => {
              const isTarget = targetPage != null && chunk.page_number === targetPage;
              return (
                <article
                  key={chunk.id}
                  className={`rounded-xl border p-4 text-sm leading-relaxed ${
                    isTarget
                      ? "border-indigo-400 bg-indigo-50/40 dark:border-indigo-600 dark:bg-indigo-950/20"
                      : "border-slate-200 bg-slate-50/50 dark:border-slate-800 dark:bg-slate-950/40"
                  }`}
                >
                  <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                    <Badge variant={isTarget ? "default" : "outline"}>Page {chunk.page_number}</Badge>
                    <span>Chunk #{chunk.chunk_index}</span>
                    {chunk.section && <span className="truncate font-medium text-slate-600 dark:text-slate-300">· {chunk.section}</span>}
                  </div>
                  <p className="whitespace-pre-wrap text-slate-800 dark:text-slate-200">{chunk.text}</p>
                </article>
              );
            })
          )}
        </div>
      </div>
    </dialog>
  );
}
