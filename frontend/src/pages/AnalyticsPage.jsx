import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SafeMarkdown } from "../components/ui/SafeMarkdown";
import { Activity, Cpu, Play, Workflow } from "lucide-react";
import { formatBytes } from "../lib/utils";
import { api } from "../services/api";
import { Badge, Button, Card, Input } from "../components/ui/primitives";

export function AnalyticsPage() {
  const qc = useQueryClient();
  const [wfKind, setWfKind] = useState("research");
  const [wfQuery, setWfQuery] = useState("");
  const [wfCollection, setWfCollection] = useState("");
  const [evalMode, setEvalMode] = useState("fixture");

  const { data: analytics } = useQuery({ queryKey: ["analytics"], queryFn: api.getAnalytics });
  const { data: health } = useQuery({ queryKey: ["health"], queryFn: api.getHealth });
  const { data: modelsData } = useQuery({ queryKey: ["models"], queryFn: api.getModels });
  const { data: collections = [] } = useQuery({ queryKey: ["collections"], queryFn: api.getCollections });
  const { data: evalData } = useQuery({
    queryKey: ["evaluations"],
    queryFn: api.getEvaluations,
    refetchInterval: (q) => (q.state.data?.job?.status === "running" ? 2000 : false),
  });

  const wfMutation = useMutation({
    mutationFn: () =>
      api.runWorkflow({
        kind: wfKind,
        query: wfQuery,
        collection_id: wfCollection || null,
      }),
  });

  const evalMutation = useMutation({
    mutationFn: () => api.runEvaluation({ mode: evalMode, strategy: "compare_all" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["evaluations"] }),
  });

  const latestReport = evalData?.reports?.[0];
  const strategyComparison = latestReport?.summary?.strategy_comparison || {};

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">AI Workflows, Analytics & RAG Evaluation</h1>
          <p className="text-sm text-slate-500">Run multi-step LangGraph workflows, inspect system latency/tokens, and benchmark Dense vs Hybrid vs Reranking.</p>
        </div>

        {modelsData?.models?.length ? (
          <div className="flex items-center gap-2">
            <Cpu className="h-4 w-4 text-slate-400" aria-hidden="true" />
            <select
              value={modelsData.selected}
              onChange={async (e) => {
                await api.chooseModel(e.target.value);
                qc.invalidateQueries({ queryKey: ["models"] });
                qc.invalidateQueries({ queryKey: ["health"] });
              }}
              aria-label="Active Gemini chat model"
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-xs dark:border-slate-700 dark:bg-slate-950"
            >
              {modelsData.models.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </div>
        ) : null}
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="space-y-1">
          <p className="text-xs text-slate-500">Avg Retrieval / Answer Latency</p>
          <p className="text-xl font-bold">
            {analytics?.avg_retrieval_latency_ms ?? 0}ms / {analytics?.avg_answer_latency_ms ?? 0}ms
          </p>
          <p className="text-xs text-slate-500">{analytics?.searches_count ?? 0} searches · {analytics?.questions_asked ?? 0} questions</p>
        </Card>
        <Card className="space-y-1">
          <p className="text-xs text-slate-500">Token Usage & Cost</p>
          <p className="text-xl font-bold">{(analytics?.usage?.total_tokens ?? 0).toLocaleString()} tok</p>
          <p className="text-xs text-slate-500">
            {analytics?.usage?.paid_equivalent_usd != null ? `$${analytics.usage.paid_equivalent_usd.toFixed(4)} est.` : `${analytics?.usage?.calls ?? 0} model calls`}
          </p>
        </Card>
        <Card className="space-y-1">
          <p className="text-xs text-slate-500">User Feedback</p>
          <p className="text-xl font-bold">{analytics?.feedback?.approval_rate != null ? `${analytics.feedback.approval_rate}%` : "No ratings"}</p>
          <p className="text-xs text-slate-500">
            {analytics?.feedback?.helpful ?? 0} helpful · {analytics?.feedback?.unhelpful ?? 0} flagged
          </p>
        </Card>
        <Card className="space-y-1">
          <p className="text-xs text-slate-500">Runtime Stack</p>
          <p className="text-sm font-semibold">{health?.database} · {health?.vector_storage}</p>
          <p className="text-xs text-slate-500">{health?.worker_queue} · {formatBytes(analytics?.storage_bytes ?? 0)}</p>
        </Card>
      </div>

      <Card className="space-y-4">
        <div className="flex items-center gap-2">
          <Workflow className="h-5 w-5 text-indigo-500" aria-hidden="true" />
          <h2 className="text-base font-semibold">AI Knowledge Workflows</h2>
        </div>
        <div className="grid gap-3 sm:grid-cols-12">
          <select
            value={wfKind}
            onChange={(e) => setWfKind(e.target.value)}
            aria-label="Workflow type"
            className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm sm:col-span-3 dark:border-slate-700 dark:bg-slate-950"
          >
            <option value="research">Research Report</option>
            <option value="summarize_collection">Summarize Collection</option>
            <option value="compare">Compare Documents</option>
            <option value="action_items">Extract Action Items</option>
            <option value="contradictions">Find Contradictions</option>
          </select>
          <select
            value={wfCollection}
            onChange={(e) => setWfCollection(e.target.value)}
            aria-label="Workflow collection scope"
            className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm sm:col-span-3 dark:border-slate-700 dark:bg-slate-950"
          >
            <option value="">All Collections</option>
            {collections.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <Input
            value={wfQuery}
            onChange={(e) => setWfQuery(e.target.value)}
            placeholder="Topic, research question, or focus..."
            className="sm:col-span-4"
          />
          <Button onClick={() => wfMutation.mutate()} disabled={wfMutation.isPending} className="sm:col-span-2">
            <Play className="h-4 w-4" aria-hidden="true" />
            {wfMutation.isPending ? "Running…" : "Run"}
          </Button>
        </div>

        {wfMutation.data && (
          <div className="prose prose-sm max-w-none rounded-xl border border-slate-200 bg-slate-50 p-4 dark:prose-invert dark:border-slate-800 dark:bg-slate-950">
            <SafeMarkdown>{wfMutation.data.report}</SafeMarkdown>
          </div>
        )}
      </Card>

      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Activity className="h-5 w-5 text-emerald-500" aria-hidden="true" />
            <div>
              <h2 className="text-base font-semibold">RAG Strategy Evaluation Dashboard</h2>
              <p className="text-xs text-slate-500">Benchmarks Dense vs Hybrid vs Hybrid + Cross-Encoder Rerank</p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <select
              value={evalMode}
              onChange={(e) => setEvalMode(e.target.value)}
              aria-label="Evaluation mode"
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-xs dark:border-slate-700 dark:bg-slate-950"
            >
              <option value="fixture">Smoke Benchmark (Fixture)</option>
              <option value="corpus">Your Indexed Corpus</option>
            </select>
            <Button onClick={() => evalMutation.mutate()} disabled={evalMutation.isPending || evalData?.job?.status === "running"}>
              {evalData?.job?.status === "running" ? "Evaluating…" : "Run Benchmark"}
            </Button>
          </div>
        </div>

        {evalData?.job?.status === "failed" && (
          <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:bg-rose-950/50 dark:text-rose-300">
            Benchmark failed: {evalData.job.error}
          </p>
        )}

        {latestReport?.summary?.used_fallback_cases > 0 && (
          <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
            LLM judge hit rate limit on {latestReport.summary.used_fallback_cases} case(s); retrieval metrics (Precision@5, Recall@5, MRR) and lexical checks were still measured.
          </p>
        )}

        {Object.keys(strategyComparison).length > 0 ? (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between text-xs text-slate-500">
              <span>
                Latest run: <strong>{latestReport.mode}</strong> · {latestReport.summary?.cases || 0} evaluations · Model: {latestReport.model}
              </span>
              <span>Run ID: {latestReport.id}</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-500 dark:border-slate-800 dark:bg-slate-900">
                  <tr>
                    <th className="p-3">Configuration</th>
                    <th className="p-3">Precision@5</th>
                    <th className="p-3">Recall@5</th>
                    <th className="p-3">MRR</th>
                    <th className="p-3">Faithfulness</th>
                    <th className="p-3">Context Precision</th>
                    <th className="p-3">Pass Rate</th>
                    <th className="p-3">Avg Retrieval</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {Object.entries(strategyComparison).map(([strat, metricsObj]) => {
                    const pct = metricsObj.pass_rate != null ? Math.round(metricsObj.pass_rate * 100) : null;
                    const badgeVar = pct == null ? "outline" : pct >= 70 ? "success" : pct > 0 ? "warning" : "danger";
                    return (
                      <tr key={strat}>
                        <td className="p-3 font-semibold">{strat}</td>
                        <td className="p-3">{metricsObj.precision_at_k ?? "—"}</td>
                        <td className="p-3">{metricsObj.recall_at_k ?? "—"}</td>
                        <td className="p-3">{metricsObj.mrr ?? "—"}</td>
                        <td className="p-3">{metricsObj.faithfulness ?? "—"}</td>
                        <td className="p-3">{metricsObj.context_precision ?? "—"}</td>
                        <td className="p-3">
                          <Badge variant={badgeVar}>{pct != null ? `${pct}%` : "—"}</Badge>
                        </td>
                        <td className="p-3">{metricsObj.avg_retrieval_latency_ms ?? 0}ms</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <p className="py-6 text-center text-sm text-slate-500">Run a benchmark to populate Precision@K, Recall@K, MRR, and Faithfulness metrics.</p>
        )}
      </Card>
    </div>
  );
}
