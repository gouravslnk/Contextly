import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Background, Controls, ReactFlow } from "@xyflow/react";
import { SafeMarkdown } from "../components/ui/SafeMarkdown";
import { GitCompare, Network, Sparkles, Tags } from "lucide-react";
import { api } from "../services/api";
import { Badge, Button, Card, Input } from "../components/ui/primitives";

export function InsightsPage() {
  const [tab, setTab] = useState("summaries");
  const [collectionId, setCollectionId] = useState("");
  const [selectedDocs, setSelectedDocs] = useState([]);
  const [compareFocus, setCompareFocus] = useState("methodology, architecture, key findings, and limitations");

  const { data: collections = [] } = useQuery({ queryKey: ["collections"], queryFn: api.getCollections });
  const { data: documents = [] } = useQuery({ queryKey: ["documents"], queryFn: () => api.getDocuments() });
  const { data: summaries = [] } = useQuery({
    queryKey: ["insights-summaries", collectionId],
    queryFn: () => api.getSummaries(collectionId || null),
  });
  const { data: topics = [] } = useQuery({
    queryKey: ["insights-topics", collectionId],
    queryFn: () => api.getTopics(collectionId || null),
  });
  const { data: graphData } = useQuery({
    queryKey: ["insights-graph", collectionId],
    queryFn: () => api.getGraph(collectionId || null),
  });

  const compareMutation = useMutation({
    mutationFn: () => api.compareDocuments(selectedDocs, compareFocus),
  });

  const flowNodes = useMemo(() => {
    const raw = graphData?.nodes || [];
    const cols = Math.max(1, Math.ceil(Math.sqrt(raw.length)));
    return raw.map((n, i) => ({
      id: n.id,
      position: { x: (i % cols) * 230 + 40, y: Math.floor(i / cols) * 130 + 40 },
      data: { label: `${n.label} (${n.category})` },
      style: {
        borderRadius: 12,
        padding: "8px 12px",
        fontSize: 12,
        fontWeight: 600,
        border: "1px solid #6366f1",
        background: "#eef2ff",
        color: "#1e1b4b",
      },
    }));
  }, [graphData]);

  const flowEdges = useMemo(
    () =>
      (graphData?.edges || []).map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.relation,
        animated: true,
        style: { stroke: "#6366f1" },
      })),
    [graphData],
  );

  const completedDocs = documents.filter((d) => d.status === "completed");

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Knowledge Insights</h1>
          <p className="text-sm text-slate-500">Summaries, extracted topics, concept knowledge graph, and cross-document comparisons.</p>
        </div>

        <select
          value={collectionId}
          onChange={(e) => setCollectionId(e.target.value)}
          aria-label="Filter insights by collection"
          className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm dark:border-slate-700 dark:bg-slate-950"
        >
          <option value="">All Collections</option>
          {collections.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3 dark:border-slate-800">
        {[
          ["summaries", "Document Summaries", Sparkles],
          ["topics", "Topic Cards", Tags],
          ["graph", "Knowledge Graph", Network],
          ["compare", "Compare Documents", GitCompare],
        ].map(([id, label, Icon]) => (
          <Button key={id} variant={tab === id ? "default" : "outline"} size="sm" onClick={() => setTab(id)}>
            <Icon className="h-4 w-4" aria-hidden="true" />
            {label}
          </Button>
        ))}
      </div>

      {tab === "summaries" && (
        <div className="grid gap-4 lg:grid-cols-2">
          {summaries.length === 0 ? (
            <Card className="col-span-full py-12 text-center text-sm text-slate-500">Upload and index documents to generate structured summaries.</Card>
          ) : (
            summaries.map((s) => (
              <Card key={s.document_id} className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <h2 className="text-base font-semibold">{s.title}</h2>
                  <Badge variant="outline">{s.file_type.toUpperCase()}</Badge>
                </div>
                <p className="text-sm text-slate-700 dark:text-slate-300">{s.short_summary}</p>
                {s.takeaways.length > 0 && (
                  <div>
                    <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Key Takeaways</p>
                    <ul className="list-disc space-y-1 pl-4 text-xs text-slate-600 dark:text-slate-300">
                      {s.takeaways.map((t, idx) => (
                        <li key={idx}>{t}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {s.keywords.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {s.keywords.map((kw) => (
                      <Badge key={kw} variant="default">
                        {kw}
                      </Badge>
                    ))}
                  </div>
                )}
              </Card>
            ))
          )}
        </div>
      )}

      {tab === "topics" && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {topics.length === 0 ? (
            <Card className="col-span-full py-12 text-center text-sm text-slate-500">No topics extracted yet.</Card>
          ) : (
            topics.map((t) => (
              <Card key={t.topic} className="space-y-2">
                <div className="flex items-center justify-between">
                  <h2 className="text-base font-semibold">{t.topic}</h2>
                  <Badge>{t.document_count} doc(s)</Badge>
                </div>
                <ul className="space-y-1 text-xs text-slate-500">
                  {t.documents.map((d) => (
                    <li key={d.document_id} className="truncate">
                      • {d.title}
                    </li>
                  ))}
                </ul>
              </Card>
            ))
          )}
        </div>
      )}

      {tab === "graph" && (
        <Card className="h-[540px] overflow-hidden p-0">
          {flowNodes.length === 0 ? (
            <div className="flex h-full items-center justify-center text-sm text-slate-500">
              No knowledge graph entities yet. Upload documents with a Gemini API key to extract concept relationships.
            </div>
          ) : (
            <ReactFlow nodes={flowNodes} edges={flowEdges} fitView>
              <Background />
              <Controls />
            </ReactFlow>
          )}
        </Card>
      )}

      {tab === "compare" && (
        <div className="space-y-4">
          <Card className="space-y-4">
            <div>
              <h2 className="text-base font-semibold">Select 2 to 8 Documents to Compare</h2>
              <p className="text-xs text-slate-500">Cross-document RAG retrieves passages from each selected document and builds a structured matrix.</p>
            </div>
            <div className="flex flex-wrap gap-2">
              {completedDocs.map((d) => {
                const active = selectedDocs.includes(d.id);
                return (
                  <button
                    key={d.id}
                    type="button"
                    onClick={() => setSelectedDocs((prev) => (active ? prev.filter((x) => x !== d.id) : [...prev, d.id].slice(0, 8)))}
                    className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                      active
                        ? "border-indigo-500 bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                        : "border-slate-200 hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800"
                    }`}
                  >
                    {d.title}
                  </button>
                );
              })}
            </div>
            <div className="flex flex-col gap-2 sm:flex-row">
              <Input value={compareFocus} onChange={(e) => setCompareFocus(e.target.value)} placeholder="Comparison focus (e.g. methodology, dataset, limitations)" />
              <Button disabled={selectedDocs.length < 2 || compareMutation.isPending} onClick={() => compareMutation.mutate()}>
                {compareMutation.isPending ? "Comparing…" : "Compare Selected"}
              </Button>
            </div>
          </Card>

          {compareMutation.data && (
            <Card className="space-y-4">
              <h3 className="text-base font-semibold">Comparison Report</h3>
              <p className="text-sm text-slate-700 dark:text-slate-300">{compareMutation.data.executive_summary}</p>
              {compareMutation.data.rows?.length > 0 && (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-900">
                      <tr>
                        <th className="p-2.5">Dimension</th>
                        {compareMutation.data.documents.map((d) => (
                          <th key={d.id} className="p-2.5">
                            {d.title}
                          </th>
                        ))}
                        <th className="p-2.5">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                      {compareMutation.data.rows.map((row, idx) => (
                        <tr key={idx}>
                          <td className="p-2.5 font-semibold">{row.dimension}</td>
                          {compareMutation.data.documents.map((d) => (
                            <td key={d.id} className="p-2.5">
                              {row.documents?.[d.title] || "—"}
                            </td>
                          ))}
                          <td className="p-2.5">
                            <Badge variant={row.agreement_status === "contradicts" ? "danger" : "outline"}>{row.agreement_status}</Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {compareMutation.data.grounded_synthesis && (
                <div className="prose prose-sm max-w-none border-t border-slate-200 pt-3 dark:prose-invert dark:border-slate-800">
                  <SafeMarkdown>{compareMutation.data.grounded_synthesis}</SafeMarkdown>
                </div>
              )}
            </Card>
          )}
        </div>
      )}
    </div>
  );
}
