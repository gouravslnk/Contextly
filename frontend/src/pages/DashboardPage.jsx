import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  BookOpen,
  Database,
  FileText,
  FolderKanban,
  MessageSquare,
  Search,
  Sparkles,
  Upload,
} from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { formatBytes, formatDate } from "../lib/utils";
import { api } from "../services/api";
import { Badge, Button, Card, Input } from "../components/ui/primitives";

export function DashboardPage({ onNavigate }) {
  const { user } = useAuth();
  const [quickQuery, setQuickQuery] = useState("");

  const { data: analytics } = useQuery({ queryKey: ["analytics"], queryFn: api.getAnalytics });
  const { data: collections = [] } = useQuery({ queryKey: ["collections"], queryFn: api.getCollections });
  const { data: conversations = [] } = useQuery({ queryKey: ["conversations"], queryFn: api.getConversations });

  const handleQuickSearch = (e) => {
    e.preventDefault();
    if (!quickQuery.trim()) return;
    onNavigate("search", { query: quickQuery.trim() });
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 rounded-2xl bg-gradient-to-r from-indigo-600 to-violet-600 p-6 text-white shadow-sm sm:flex-row sm:items-center">
        <div className="space-y-1">
          <p className="text-xs font-medium uppercase tracking-wider text-indigo-100">{user?.workspace_name}</p>
          <h1 className="text-2xl font-bold tracking-tight">Welcome back, {user?.name}</h1>
          <p className="text-sm text-indigo-100">Search your knowledge base, chat with citations, or explore insights.</p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          <Button variant="secondary" onClick={() => onNavigate("library")} className="bg-white text-indigo-700 hover:bg-indigo-50">
            <Upload className="h-4 w-4" aria-hidden="true" />
            Upload Documents
          </Button>
          <Button onClick={() => onNavigate("chat")} className="bg-indigo-950/50 text-white hover:bg-indigo-950/70">
            <MessageSquare className="h-4 w-4" aria-hidden="true" />
            New AI Chat
          </Button>
        </div>
      </div>

      <form onSubmit={handleQuickSearch} className="flex gap-2">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-slate-400" aria-hidden="true" />
          <Input
            type="search"
            value={quickQuery}
            onChange={(e) => setQuickQuery(e.target.value)}
            placeholder="Search across all your notes, PDFs, papers, and collections..."
            className="h-11 pl-10"
          />
        </div>
        <Button type="submit" size="lg" className="h-11">
          Smart Search
        </Button>
      </form>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Card className="space-y-1">
          <div className="flex items-center justify-between text-slate-500">
            <span className="text-xs font-medium">Total Documents</span>
            <FileText className="h-4 w-4 text-indigo-500" aria-hidden="true" />
          </div>
          <p className="text-2xl font-bold">{analytics?.total_documents ?? 0}</p>
          <p className="text-xs text-slate-500">{analytics?.completed_documents ?? 0} ready & indexed</p>
        </Card>
        <Card className="space-y-1">
          <div className="flex items-center justify-between text-slate-500">
            <span className="text-xs font-medium">Collections</span>
            <FolderKanban className="h-4 w-4 text-violet-500" aria-hidden="true" />
          </div>
          <p className="text-2xl font-bold">{collections.length}</p>
          <p className="text-xs text-slate-500">Organized workspaces</p>
        </Card>
        <Card className="space-y-1">
          <div className="flex items-center justify-between text-slate-500">
            <span className="text-xs font-medium">Indexed Chunks</span>
            <Database className="h-4 w-4 text-emerald-500" aria-hidden="true" />
          </div>
          <p className="text-2xl font-bold">{analytics?.total_chunks ?? 0}</p>
          <p className="text-xs text-slate-500">{formatBytes(analytics?.storage_bytes ?? 0)} stored</p>
        </Card>
        <Card className="space-y-1">
          <div className="flex items-center justify-between text-slate-500">
            <span className="text-xs font-medium">Questions Asked</span>
            <Sparkles className="h-4 w-4 text-amber-500" aria-hidden="true" />
          </div>
          <p className="text-2xl font-bold">{analytics?.questions_asked ?? 0}</p>
          <p className="text-xs text-slate-500">Avg {analytics?.avg_retrieval_latency_ms ?? 0}ms retrieval</p>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Recent Documents</h2>
            <button onClick={() => onNavigate("library")} className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:underline dark:text-indigo-400">
              View all <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
          {!analytics?.recent_documents?.length ? (
            <p className="py-6 text-center text-sm text-slate-500">No documents uploaded yet. Upload PDFs, DOCX, PPTX, CSV, or Markdown notes.</p>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {analytics.recent_documents.map((d) => (
                <div key={d.id} className="flex items-center justify-between py-2.5">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{d.title}</p>
                    <p className="text-xs text-slate-500">
                      {d.file_type.toUpperCase()} · {formatDate(d.created_at)}
                    </p>
                  </div>
                  <Badge variant={d.status === "completed" ? "success" : d.status === "failed" ? "danger" : "warning"}>{d.status}</Badge>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Recent Conversations</h2>
            <button onClick={() => onNavigate("chat")} className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:underline dark:text-indigo-400">
              Open chat <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
          {!conversations.length ? (
            <p className="py-6 text-center text-sm text-slate-500">No conversations yet. Ask Contextly a question about your sources.</p>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {conversations.slice(0, 5).map((c) => (
                <button
                  key={c.id}
                  onClick={() => onNavigate("chat", { conversationId: c.id })}
                  className="flex w-full items-center justify-between py-2.5 text-left hover:bg-slate-50 dark:hover:bg-slate-800/50"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{c.title}</p>
                    <p className="text-xs text-slate-500">
                      {c.mode.toUpperCase()} mode · {c.message_count || 0} messages
                    </p>
                  </div>
                  <span className="text-xs text-slate-400">{formatDate(c.updated_at)}</span>
                </button>
              ))}
            </div>
          )}
        </Card>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <Card className="flex cursor-pointer items-center gap-3 transition hover:border-indigo-300" onClick={() => onNavigate("insights")}>
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600 dark:bg-indigo-950 dark:text-indigo-300">
            <Sparkles className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <p className="text-sm font-semibold">Knowledge Insights</p>
            <p className="text-xs text-slate-500">Summaries, graph & comparison</p>
          </div>
        </Card>
        <Card className="flex cursor-pointer items-center gap-3 transition hover:border-indigo-300" onClick={() => onNavigate("study")}>
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600 dark:bg-emerald-950 dark:text-emerald-300">
            <BookOpen className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <p className="text-sm font-semibold">Study Assistant</p>
            <p className="text-xs text-slate-500">Generate flashcards & quizzes</p>
          </div>
        </Card>
        <Card className="flex cursor-pointer items-center gap-3 transition hover:border-indigo-300" onClick={() => onNavigate("analytics")}>
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-amber-50 text-amber-600 dark:bg-amber-950 dark:text-amber-300">
            <Database className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <p className="text-sm font-semibold">RAG Evaluation & Metrics</p>
            <p className="text-xs text-slate-500">Recall@K, MRR & faithfulness</p>
          </div>
        </Card>
      </div>
    </div>
  );
}
