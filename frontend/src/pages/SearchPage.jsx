import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, Clock, Eye, FileText, Search, Sparkles } from "lucide-react";
import { api } from "../services/api";
import { Badge, Button, Card, Input } from "../components/ui/primitives";

function buildSnippet(rawText, query, expanded) {
  const cleaned = String(rawText || "")
    .replace(/\r\n/g, "\n")
    .replace(/\s*•\s*/g, "\n• ")
    .replace(/\n{3,}/g, "\n\n")
    .trim();

  if (expanded || cleaned.length <= 380) return { text: cleaned, truncated: false };

  const terms = String(query || "")
    .trim()
    .split(/\s+/)
    .filter((t) => t.length > 1);
  const lower = cleaned.toLowerCase();
  let matchIdx = -1;
  for (const term of terms) {
    const idx = lower.indexOf(term.toLowerCase());
    if (idx !== -1 && (matchIdx === -1 || idx < matchIdx)) matchIdx = idx;
  }

  let start = 0;
  if (matchIdx > 120) {
    start = Math.max(0, matchIdx - 100);
    const nextSpace = cleaned.indexOf(" ", start);
    if (nextSpace !== -1 && nextSpace < matchIdx) start = nextSpace + 1;
  }
  let slice = cleaned.slice(start, start + 360);
  if (start + 360 < cleaned.length) {
    const lastSpace = slice.lastIndexOf(" ");
    if (lastSpace > 200) slice = slice.slice(0, lastSpace);
    slice += "…";
  }
  if (start > 0) slice = "…" + slice;
  return { text: slice, truncated: true };
}

function HighlightedPassage({ text, query }) {
  const terms = Array.from(
    new Set(
      String(query || "")
        .trim()
        .split(/\s+/)
        .filter((t) => t.length > 1),
    ),
  ).slice(0, 8);

  const paragraphs = text.split(/\n+/).filter(Boolean);
  if (!terms.length) {
    return (
      <div className="space-y-2 text-[13.5px] leading-6 text-slate-700 dark:text-slate-300">
        {paragraphs.map((p, i) => (
          <p key={i}>{p}</p>
        ))}
      </div>
    );
  }

  const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const regex = new RegExp(`(${escaped.join("|")})`, "gi");

  return (
    <div className="space-y-2 text-[13.5px] leading-6 text-slate-700 dark:text-slate-300">
      {paragraphs.map((para, pIdx) => {
        const parts = para.split(regex);
        return (
          <p key={pIdx}>
            {parts.map((part, idx) =>
              idx % 2 === 1 ? (
                <mark
                  key={idx}
                  className="rounded bg-amber-200/80 px-1 py-0.5 font-semibold text-slate-900 dark:bg-amber-400/25 dark:text-amber-200"
                >
                  {part}
                </mark>
              ) : (
                <span key={idx}>{part}</span>
              ),
            )}
          </p>
        );
      })}
    </div>
  );
}

export function SearchPage({ initialQuery = "", onOpenViewer }) {
  const qc = useQueryClient();
  const [query, setQuery] = useState(initialQuery);
  const [mode, setMode] = useState("hybrid");
  const [collectionId, setCollectionId] = useState("");
  const [rerank, setRerank] = useState(true);
  const [results, setResults] = useState(null);
  const [expandedIds, setExpandedIds] = useState({});

  const { data: collections = [] } = useQuery({ queryKey: ["collections"], queryFn: api.getCollections });
  const { data: history = [] } = useQuery({ queryKey: ["search-history"], queryFn: api.getSearchHistory });

  const searchMutation = useMutation({
    mutationFn: (q) =>
      api.search({
        query: q,
        mode,
        collection_id: collectionId || null,
        rerank,
      }),
    onSuccess: (data) => {
      setResults(data);
      qc.invalidateQueries({ queryKey: ["search-history"] });
    },
  });

  useEffect(() => {
    if (initialQuery) {
      setQuery(initialQuery);
      searchMutation.mutate(initialQuery);
    }
  }, [initialQuery]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Smart Search</h1>
        <p className="text-sm text-slate-500">Compare Exact (BM25), Semantic (Dense), and Hybrid (RRF + Cross-Encoder Rerank) retrieval.</p>
      </div>

      <Card className="space-y-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (query.trim()) searchMutation.mutate(query.trim());
          }}
          className="flex flex-col gap-3 sm:flex-row"
        >
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-slate-400" aria-hidden="true" />
            <Input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search concepts, exact terms, error codes, or theorems..."
              className="pl-10"
            />
          </div>
          <Button type="submit" disabled={searchMutation.isPending}>
            {searchMutation.isPending ? "Searching…" : "Search"}
          </Button>
        </form>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3 dark:border-slate-800">
          <div className="flex items-center gap-1.5 rounded-lg bg-slate-100 p-1 dark:bg-slate-800">
            {[
              ["exact", "Exact (BM25)"],
              ["semantic", "Semantic (Vector)"],
              ["hybrid", "Hybrid (RRF)"],
            ].map(([val, label]) => (
              <button
                key={val}
                type="button"
                onClick={() => setMode(val)}
                className={`rounded-md px-3 py-1 text-xs font-medium transition ${
                  mode === val ? "bg-white text-indigo-600 shadow-xs dark:bg-slate-900 dark:text-indigo-300" : "text-slate-600 dark:text-slate-400"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <select
              value={collectionId}
              onChange={(e) => setCollectionId(e.target.value)}
              aria-label="Filter search by collection"
              className="h-8 rounded-lg border border-slate-200 bg-white px-2.5 text-xs dark:border-slate-700 dark:bg-slate-950"
            >
              <option value="">All Collections</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>

            <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs">
              <input type="checkbox" checked={rerank} onChange={(e) => setRerank(e.target.checked)} className="accent-indigo-600" />
              Cross-encoder reranking
            </label>
          </div>
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-3 lg:col-span-8">
          {results ? (
            <>
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>
                  {results.total} result(s) in <strong>{results.latency_ms}ms</strong> ({results.mode}
                  {results.reranked ? " + reranked" : ""})
                </span>
              </div>
              {results.results.length === 0 ? (
                <Card className="py-10 text-center text-sm text-slate-500">No matching passages found.</Card>
              ) : (
                results.results.map((r) => {
                  const isExpanded = !!expandedIds[r.chunk_id];
                  const { text: displayText, truncated } = buildSnippet(r.text, results.query, isExpanded);
                  const showSection = r.section && r.section.toLowerCase() !== `page ${r.page_number}`;
                  return (
                    <Card key={r.chunk_id} className="space-y-3 border-slate-200/90 p-4 transition hover:border-indigo-400/50 dark:border-slate-800">
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2.5 dark:border-slate-800/80">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge>#{r.rank}</Badge>
                          <span className="inline-flex items-center gap-1.5 text-sm font-semibold">
                            <FileText className="h-3.5 w-3.5 text-indigo-400" aria-hidden="true" />
                            {r.title}
                          </span>
                          {r.file_type && <Badge variant="outline">{r.file_type.toUpperCase()}</Badge>}
                          <Badge variant="outline">Page {r.page_number}</Badge>
                          {showSection && <span className="text-xs text-slate-500">· {r.section}</span>}
                        </div>
                        <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                          score {r.score.toFixed(3)}
                        </span>
                      </div>

                      <HighlightedPassage text={displayText} query={results.query} />

                      <div className="flex items-center justify-between pt-1">
                        {truncated || isExpanded ? (
                          <button
                            type="button"
                            onClick={() => setExpandedIds((prev) => ({ ...prev, [r.chunk_id]: !isExpanded }))}
                            className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:underline dark:text-indigo-400 cursor-pointer"
                          >
                            {isExpanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                            {isExpanded ? "Show concise snippet" : "Show full passage"}
                          </button>
                        ) : (
                          <span />
                        )}
                        <Button variant="outline" size="sm" onClick={() => onOpenViewer({ id: r.document_id, title: r.title, page: r.page_number })}>
                          <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                          Open Document
                        </Button>
                      </div>
                    </Card>
                  );
                })
              )}
            </>
          ) : (
            <Card className="flex flex-col items-center justify-center gap-2 py-14 text-center">
              <Sparkles className="h-7 w-7 text-indigo-500" aria-hidden="true" />
              <p className="text-sm font-medium">Run a search query across your indexed documents</p>
              <p className="text-xs text-slate-500">Switch between Exact, Semantic, and Hybrid modes to compare retrieval behavior.</p>
            </Card>
          )}
        </div>

        <Card className="h-fit space-y-3 lg:col-span-4">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Clock className="h-4 w-4 text-slate-400" aria-hidden="true" />
            Recent Searches
          </div>
          {history.length === 0 ? (
            <p className="text-xs text-slate-500">No search history yet.</p>
          ) : (
            <div className="space-y-1.5">
              {history.map((h) => (
                <button
                  key={h.id}
                  onClick={() => {
                    setQuery(h.query);
                    searchMutation.mutate(h.query);
                  }}
                  className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs hover:bg-slate-100 dark:hover:bg-slate-800"
                >
                  <span className="truncate font-medium">{h.query}</span>
                  <span className="shrink-0 text-slate-400">{h.mode} · {h.latency_ms}ms</span>
                </button>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
