import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Eye,
  FileUp,
  Grid,
  Link as LinkIcon,
  List,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import { formatBytes, formatDate } from "../lib/utils";
import { api } from "../services/api";
import { Badge, Button, Card, Input } from "../components/ui/primitives";

export function LibraryPage({ onOpenViewer, initialCollectionId }) {
  const qc = useQueryClient();
  const fileRef = useRef(null);
  const versionFileRef = useRef(null);
  const [versionTargetId, setVersionTargetId] = useState(null);
  const [viewMode, setViewMode] = useState("grid");
  const [search, setSearch] = useState("");
  const [collectionId, setCollectionId] = useState(initialCollectionId || "");
  const [fileType, setFileType] = useState("");
  const [sort, setSort] = useState("newest");
  const [urlInput, setUrlInput] = useState("");
  const [dragging, setDragging] = useState(false);
  const [uploadStatus, setUploadStatus] = useState("");
  const [error, setError] = useState("");
  const [renamingId, setRenamingId] = useState(null);
  const [renameValue, setRenameValue] = useState("");

  const { data: collections = [] } = useQuery({ queryKey: ["collections"], queryFn: api.getCollections });
  const { data: documents = [], isLoading } = useQuery({
    queryKey: ["documents", collectionId, fileType, search, sort],
    queryFn: () =>
      api.getDocuments({
        collection_id: collectionId || undefined,
        file_type: fileType || undefined,
        search: search || undefined,
        sort,
      }),
    refetchInterval: (query) => {
      const rows = query.state.data;
      return Array.isArray(rows) && rows.some((d) => d.status === "indexing") ? 2000 : false;
    },
  });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["documents"] });
    qc.invalidateQueries({ queryKey: ["collections"] });
    qc.invalidateQueries({ queryKey: ["analytics"] });
  };

  const uploadMutation = useMutation({
    mutationFn: async (files) => {
      const list = Array.from(files || []);
      if (!list.length) throw new Error("No file selected.");
      const errors = [];
      for (let i = 0; i < list.length; i += 1) {
        const file = list[i];
        setUploadStatus(`Uploading ${i + 1} of ${list.length}: ${file.name}…`);
        try {
          await api.uploadDocument(file, collectionId || null);
        } catch (err) {
          errors.push(`${file.name}: ${err.message}`);
        }
      }
      setUploadStatus("");
      if (errors.length) throw new Error(errors.join(" | "));
    },
    onSuccess: () => {
      setError("");
      invalidate();
    },
    onError: (err) => {
      setUploadStatus("");
      setError(err.message);
      invalidate();
    },
  });

  const urlMutation = useMutation({
    mutationFn: (url) => api.addUrlDocument(url, collectionId || null),
    onSuccess: () => {
      setUrlInput("");
      setError("");
      invalidate();
    },
    onError: (err) => setError(err.message),
  });

  const handleDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    const dropped = Array.from(e.dataTransfer?.files || []);
    if (dropped.length) uploadMutation.mutate(dropped);
  };

  const statusBadge = (doc) => {
    if (doc.status === "completed") return <Badge variant="success">Completed</Badge>;
    if (doc.status === "failed") return <Badge variant="danger">Failed</Badge>;
    return <Badge variant="warning">Processing</Badge>;
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Knowledge Library</h1>
          <p className="text-sm text-slate-500">Upload PDF, DOCX, PPTX, Markdown, TXT, CSV, Images (OCR), or web links.</p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant={viewMode === "grid" ? "default" : "outline"} size="icon" onClick={() => setViewMode("grid")} aria-label="Grid view">
            <Grid className="h-4 w-4" aria-hidden="true" />
          </Button>
          <Button variant={viewMode === "list" ? "default" : "outline"} size="icon" onClick={() => setViewMode("list")} aria-label="List view">
            <List className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>
      </div>

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`rounded-2xl border-2 border-dashed p-6 transition ${
          dragging
            ? "border-indigo-500 bg-indigo-50/70 dark:bg-indigo-950/30"
            : "border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900/50"
        }`}
      >
        <input
          ref={fileRef}
          type="file"
          multiple
          hidden
          onChange={(e) => {
            const picked = Array.from(e.target.files || []);
            e.target.value = "";
            if (picked.length) uploadMutation.mutate(picked);
          }}
        />
        <input
          ref={versionFileRef}
          type="file"
          hidden
          onChange={async (e) => {
            const f = e.target.files?.[0];
            if (f && versionTargetId) {
              try {
                await api.uploadDocumentVersion(versionTargetId, f);
                invalidate();
              } catch (err) {
                setError(err.message);
              }
            }
            setVersionTargetId(null);
            e.target.value = "";
          }}
        />

        <div className="flex flex-col items-center justify-between gap-4 lg:flex-row">
          <div className="flex items-center gap-4">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600 dark:bg-indigo-950 dark:text-indigo-300">
              <FileUp className="h-6 w-6" aria-hidden="true" />
            </div>
            <div>
              <p className="text-sm font-semibold">Drag and drop files here, or browse from your computer</p>
              <p className="text-xs text-slate-500">Supports PDF, DOCX, PPTX, MD, TXT, CSV, PNG/JPG (OCR) up to 50 MB</p>
            </div>
          </div>
          <Button onClick={() => fileRef.current?.click()} disabled={uploadMutation.isPending}>
            <Upload className="h-4 w-4" aria-hidden="true" />
            {uploadMutation.isPending ? uploadStatus || "Uploading…" : "Select Files"}
          </Button>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (urlInput.trim()) urlMutation.mutate(urlInput.trim());
          }}
          className="mt-4 flex flex-col gap-2 border-t border-slate-100 pt-4 dark:border-slate-800 sm:flex-row"
        >
          <div className="relative flex-1">
            <LinkIcon className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" aria-hidden="true" />
            <Input
              type="url"
              value={urlInput}
              onChange={(e) => setUrlInput(e.target.value)}
              placeholder="Or paste an https:// article, documentation page, or YouTube URL..."
              className="pl-9"
            />
          </div>
          <Button type="submit" variant="outline" disabled={urlMutation.isPending}>
            {urlMutation.isPending ? "Adding…" : "Import URL"}
          </Button>
        </form>
      </div>

      {error && (
        <p role="alert" className="rounded-lg bg-rose-50 px-4 py-2.5 text-sm text-rose-700 dark:bg-rose-950/50 dark:text-rose-300">
          {error}
        </p>
      )}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" aria-hidden="true" />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Filter documents..." className="pl-9" />
        </div>
        <select
          value={collectionId}
          onChange={(e) => setCollectionId(e.target.value)}
          aria-label="Filter by collection"
          className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm dark:border-slate-700 dark:bg-slate-950"
        >
          <option value="">All Collections</option>
          {collections.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} ({c.document_count})
            </option>
          ))}
        </select>
        <select
          value={fileType}
          onChange={(e) => setFileType(e.target.value)}
          aria-label="Filter by file type"
          className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm dark:border-slate-700 dark:bg-slate-950"
        >
          <option value="">All File Types</option>
          {["pdf", "docx", "pptx", "md", "txt", "csv", "png", "jpg", "url"].map((t) => (
            <option key={t} value={t}>
              {t.toUpperCase()}
            </option>
          ))}
        </select>
        <select
          value={sort}
          onChange={(e) => setSort(e.target.value)}
          aria-label="Sort documents"
          className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm dark:border-slate-700 dark:bg-slate-950"
        >
          <option value="newest">Newest First</option>
          <option value="oldest">Oldest First</option>
          <option value="name">Name (A–Z)</option>
          <option value="size">File Size</option>
        </select>
      </div>

      {isLoading ? (
        <p className="py-12 text-center text-sm text-slate-500">Loading documents…</p>
      ) : documents.length === 0 ? (
        <Card className="py-12 text-center">
          <p className="text-sm text-slate-500">No documents match your current filters.</p>
        </Card>
      ) : viewMode === "grid" ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {documents.map((doc) => {
            const col = collections.find((c) => c.id === doc.collection_id);
            return (
              <Card key={doc.id} className="flex flex-col justify-between gap-4">
                <div className="space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      {renamingId === doc.id ? (
                        <form
                          className="flex gap-1"
                          onSubmit={async (e) => {
                            e.preventDefault();
                            await api.patchDocument(doc.id, { title: renameValue });
                            setRenamingId(null);
                            invalidate();
                          }}
                        >
                          <Input value={renameValue} onChange={(e) => setRenameValue(e.target.value)} className="h-8 text-xs" autoFocus />
                          <Button type="submit" size="sm">
                            Save
                          </Button>
                        </form>
                      ) : (
                        <h3
                          className="cursor-pointer truncate text-sm font-semibold hover:text-indigo-600"
                          title={doc.title}
                          onClick={() => {
                            setRenamingId(doc.id);
                            setRenameValue(doc.title);
                          }}
                        >
                          {doc.title}
                        </h3>
                      )}
                      <p className="text-xs text-slate-500">
                        {doc.file_type.toUpperCase()} · {formatBytes(doc.file_size)} · v{doc.current_version} · {formatDate(doc.created_at)}
                      </p>
                    </div>
                    {statusBadge(doc)}
                  </div>

                  <p className="text-xs font-medium text-slate-600 dark:text-slate-300">
                    {doc.status === "completed" ? (
                      <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400">
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        {doc.chunks_count} chunks · {doc.page_count} page(s)
                      </span>
                    ) : doc.status === "failed" ? (
                      <span className="text-rose-600">{doc.error || "Processing failed."}</span>
                    ) : (
                      doc.progress
                    )}
                  </p>

                  {doc.short_summary && <p className="line-clamp-2 text-xs text-slate-500">{doc.short_summary}</p>}

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <select
                      value={doc.collection_id || ""}
                      onChange={async (e) => {
                        await api.patchDocument(doc.id, { collection_id: e.target.value });
                        invalidate();
                      }}
                      aria-label={`Assign collection for ${doc.title}`}
                      className="h-7 rounded-md border border-slate-200 bg-slate-50 px-2 text-xs dark:border-slate-700 dark:bg-slate-800"
                    >
                      <option value="">No collection</option>
                      {collections.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                    {col && <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: col.color }} title={col.name} />}
                    <label className="ml-auto inline-flex cursor-pointer items-center gap-1 text-xs text-slate-500">
                      <input
                        type="checkbox"
                        checked={doc.enabled}
                        onChange={async (e) => {
                          await api.patchDocument(doc.id, { enabled: e.target.checked });
                          invalidate();
                        }}
                        className="accent-indigo-600"
                      />
                      Active
                    </label>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3 dark:border-slate-800">
                  <div className="flex items-center gap-1.5">
                    <Button variant="outline" size="sm" onClick={() => onOpenViewer({ id: doc.id, title: doc.title })} disabled={doc.status !== "completed"}>
                      <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                      Preview
                    </Button>
                    {doc.kind === "file" && (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => {
                          setVersionTargetId(doc.id);
                          versionFileRef.current?.click();
                        }}
                      >
                        New Ver
                      </Button>
                    )}
                    {doc.status === "failed" && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={async () => {
                          await api.retryDocument(doc.id);
                          invalidate();
                        }}
                      >
                        <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                        Retry
                      </Button>
                    )}
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Delete ${doc.title}`}
                    onClick={async () => {
                      await api.deleteDocument(doc.id);
                      invalidate();
                    }}
                  >
                    <Trash2 className="h-4 w-4 text-rose-500" aria-hidden="true" />
                  </Button>
                </div>
              </Card>
            );
          })}
        </div>
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-900">
              <tr>
                <th className="px-4 py-3">Document</th>
                <th className="px-4 py-3">Type</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Chunks</th>
                <th className="px-4 py-3">Uploaded</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {documents.map((doc) => (
                <tr key={doc.id}>
                  <td className="max-w-xs truncate px-4 py-3 font-medium">{doc.title}</td>
                  <td className="px-4 py-3 text-xs uppercase text-slate-500">{doc.file_type}</td>
                  <td className="px-4 py-3">{statusBadge(doc)}</td>
                  <td className="px-4 py-3 text-xs text-slate-500">{doc.chunks_count}</td>
                  <td className="px-4 py-3 text-xs text-slate-500">{formatDate(doc.created_at)}</td>
                  <td className="px-4 py-3 text-right">
                    <div className="inline-flex gap-1">
                      <Button variant="ghost" size="sm" onClick={() => onOpenViewer({ id: doc.id, title: doc.title })} disabled={doc.status !== "completed"}>
                        Preview
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={async () => {
                          await api.deleteDocument(doc.id);
                          invalidate();
                        }}
                      >
                        Delete
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
