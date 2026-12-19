import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import remarkGfm from "remark-gfm";
import { SafeMarkdown } from "../components/ui/SafeMarkdown";
import {
  BookOpen,
  Check,
  Copy,
  MessageSquarePlus,
  PanelRightClose,
  PanelRightOpen,
  Pencil,
  RotateCcw,
  Send,
  ShieldCheck,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import { api } from "../services/api";
import { Badge, Button, Card } from "../components/ui/primitives";

export function ChatPage({ initialConversationId, initialCollectionId, onOpenViewer }) {
  const qc = useQueryClient();
  const [activeConvId, setActiveConvId] = useState(initialConversationId || null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState("ask");
  const [useGeneralKnowledge, setUseGeneralKnowledge] = useState(false);
  const [collectionId, setCollectionId] = useState(initialCollectionId || "");
  const [busy, setBusy] = useState(false);
  const [selectedCitations, setSelectedCitations] = useState([]);
  const [showSources, setShowSources] = useState(false);
  const [copiedId, setCopiedId] = useState(null);
  const [renamingConvId, setRenamingConvId] = useState(null);
  const [renameConvTitle, setRenameConvTitle] = useState("");
  const abortRef = useRef(null);
  const bottomRef = useRef(null);
  const skipLoadIdRef = useRef(null);

  const { data: conversations = [] } = useQuery({ queryKey: ["conversations"], queryFn: api.getConversations });
  const { data: collections = [] } = useQuery({ queryKey: ["collections"], queryFn: api.getCollections });
  const { data: documents = [] } = useQuery({ queryKey: ["documents"], queryFn: () => api.getDocuments() });

  useEffect(() => {
    if (initialConversationId !== undefined) setActiveConvId(initialConversationId || null);
  }, [initialConversationId]);

  useEffect(() => {
    if (initialCollectionId !== undefined) setCollectionId(initialCollectionId || "");
  }, [initialCollectionId]);

  useEffect(() => {
    if (!activeConvId) return;
    if (skipLoadIdRef.current === activeConvId) {
      skipLoadIdRef.current = null;
      return;
    }
    api.getConversation(activeConvId).then((conv) => {
      setMessages(conv.messages || []);
      setMode(conv.mode || "ask");
      setUseGeneralKnowledge(!!conv.use_general_knowledge);
      setCollectionId(conv.collection_id || "");
      const lastWithCites = [...(conv.messages || [])].reverse().find((m) => m.citations?.length);
      if (lastWithCites?.citations) {
        setSelectedCitations(lastWithCites.citations);
        setShowSources(true);
      } else {
        setSelectedCitations([]);
      }
    });
  }, [activeConvId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length]);

  const sendMessage = async (questionText) => {
    const q = (questionText ?? input).trim();
    if (!q || busy) return;
    if (!questionText) setInput("");
    setBusy(true);

    const tempAiId = `temp-${Date.now()}`;
    const userMsg = { id: `u-${Date.now()}`, role: "user", content: q };
    const aiMsg = { id: tempAiId, role: "assistant", content: "", steps: [], citations: [], live: true };
    setMessages((prev) => [...prev, userMsg, aiMsg]);

    const patchAi = (fn) => setMessages((prev) => prev.map((m) => (m.id === tempAiId ? fn(m) : m)));

    const ctrl = new AbortController();
    abortRef.current = ctrl;

    try {
      const history = messages
        .filter((m) => m.content && !m.error)
        .slice(-10)
        .map((m) => ({ role: m.role, content: m.content }));

      await api.streamChat(
        {
          question: q,
          conversation_id: activeConvId,
          history,
          collection_id: collectionId || null,
          mode,
          use_general_knowledge: useGeneralKnowledge,
        },
        (event, data) => {
          if (event === "start" && data.conversation_id && !activeConvId) {
            skipLoadIdRef.current = data.conversation_id;
            setActiveConvId(data.conversation_id);
            qc.invalidateQueries({ queryKey: ["conversations"] });
          }
          if (event === "step") {
            patchAi((m) => {
              const steps = [...(m.steps || [])];
              const idx = steps.findIndex((s) => s.node === data.node && s.attempt === data.attempt);
              if (idx >= 0) steps[idx] = { ...steps[idx], ...data };
              else steps.push(data);
              return { ...m, steps };
            });
          }
          if (event === "token") {
            patchAi((m) => ({ ...m, content: m.content + (data.text || "") }));
          }
          if (event === "done") {
            patchAi((m) => ({
              ...m,
              id: data.message_id || m.id,
              content: data.answer,
              citations: data.citations || [],
              verification: data.verification,
              usage: data.usage,
              abstained: data.abstained,
              latency_ms: data.latency_ms,
              live: false,
            }));
            if (data.citations?.length) {
              setSelectedCitations(data.citations);
              setShowSources(true);
            }
            qc.invalidateQueries({ queryKey: ["conversations"] });
            qc.invalidateQueries({ queryKey: ["analytics"] });
          }
          if (event === "error") {
            patchAi((m) => ({ ...m, content: data.message, error: true, live: false }));
          }
        },
        ctrl.signal,
      );
    } catch (err) {
      if (err.name === "AbortError") {
        patchAi((m) => ({ ...m, live: false, content: m.content || "Generation stopped." }));
      } else {
        patchAi((m) => ({ ...m, live: false, error: true, content: err.message || "Request failed." }));
      }
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  };

  const readyDocsCount = documents.filter((d) => d.status === "completed" && (!collectionId || d.collection_id === collectionId)).length;

  return (
    <div
      className={`grid h-[calc(100dvh-5.25rem)] grid-cols-1 gap-3 lg:h-[calc(100dvh-2rem)] ${
        showSources ? "lg:grid-cols-[220px_minmax(0,1fr)_310px]" : "lg:grid-cols-[220px_minmax(0,1fr)]"
      }`}
    >
      <Card className="hidden flex-col gap-3 overflow-hidden p-3 lg:flex">
        <Button
          onClick={() => {
            setActiveConvId(null);
            setMessages([]);
            setSelectedCitations([]);
          }}
          className="w-full"
        >
          <MessageSquarePlus className="h-4 w-4" aria-hidden="true" />
          New Conversation
        </Button>

        <div className="flex-1 space-y-1 overflow-y-auto">
          {conversations.map((c) => (
            <div
              key={c.id}
              className={`group flex items-center justify-between gap-1 rounded-lg px-2.5 py-2 text-sm transition ${
                activeConvId === c.id
                  ? "bg-indigo-50 font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                  : "hover:bg-slate-100 dark:hover:bg-slate-800"
              }`}
            >
              {renamingConvId === c.id ? (
                <form
                  className="flex flex-1 gap-1"
                  onSubmit={async (e) => {
                    e.preventDefault();
                    if (renameConvTitle.trim()) {
                      await api.renameConversation(c.id, renameConvTitle.trim());
                      qc.invalidateQueries({ queryKey: ["conversations"] });
                    }
                    setRenamingConvId(null);
                  }}
                >
                  <input
                    value={renameConvTitle}
                    onChange={(e) => setRenameConvTitle(e.target.value)}
                    className="h-7 w-full rounded border border-indigo-400 bg-white px-2 text-xs dark:bg-slate-900"
                    autoFocus
                  />
                </form>
              ) : (
                <>
                  <button className="min-w-0 flex-1 truncate text-left" onClick={() => setActiveConvId(c.id)}>
                    {c.title}
                  </button>
                  <button
                    aria-label={`Rename ${c.title}`}
                    onClick={() => {
                      setRenamingConvId(c.id);
                      setRenameConvTitle(c.title);
                    }}
                    className="text-slate-400 opacity-0 hover:text-indigo-600 group-hover:opacity-100"
                  >
                    <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                  <button
                    aria-label={`Delete ${c.title}`}
                    onClick={async () => {
                      await api.deleteConversation(c.id);
                      if (activeConvId === c.id) {
                        setActiveConvId(null);
                        setMessages([]);
                      }
                      qc.invalidateQueries({ queryKey: ["conversations"] });
                    }}
                    className="text-slate-400 opacity-0 hover:text-rose-500 group-hover:opacity-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </>
              )}
            </div>
          ))}
        </div>
      </Card>

      <Card className="flex flex-col overflow-hidden p-0">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2.5 dark:border-slate-800">
          <div className="flex items-center gap-1.5 rounded-lg bg-slate-100 p-0.5 dark:bg-slate-800">
            {["ask", "research", "summarize"].map((m) => (
              <button
                key={m}
                onClick={() => setMode(m)}
                className={`rounded-md px-2.5 py-1 text-xs font-medium capitalize transition ${
                  mode === m ? "bg-white text-indigo-600 shadow-xs dark:bg-slate-900 dark:text-indigo-300" : "text-slate-600 dark:text-slate-400"
                }`}
              >
                {m}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={collectionId}
              onChange={(e) => setCollectionId(e.target.value)}
              aria-label="Scope to collection"
              className="h-8 rounded-lg border border-slate-200 bg-white px-2.5 text-xs dark:border-slate-700 dark:bg-slate-950"
            >
              <option value="">All Documents ({readyDocsCount})</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>

            <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-slate-600 dark:text-slate-300">
              <input
                type="checkbox"
                checked={useGeneralKnowledge}
                onChange={(e) => setUseGeneralKnowledge(e.target.checked)}
                className="accent-indigo-600"
              />
              General knowledge
            </label>

            <Button
              type="button"
              variant="outline"
              size="sm"
              className="hidden h-8 px-2.5 text-xs lg:inline-flex"
              onClick={() => setShowSources((v) => !v)}
              aria-label={showSources ? "Hide sources panel" : "Show sources panel"}
            >
              {showSources ? <PanelRightClose className="h-3.5 w-3.5" /> : <PanelRightOpen className="h-3.5 w-3.5" />}
              Sources ({selectedCitations.length})
            </Button>
          </div>
        </div>

        <div className="flex flex-1 flex-col space-y-4 overflow-y-auto p-4">
          {messages.length === 0 ? (
            <div className="my-auto flex flex-col items-center justify-center space-y-4 text-center">
              <div className="rounded-2xl bg-indigo-50 p-4 text-indigo-600 dark:bg-indigo-950/60 dark:text-indigo-300">
                <ShieldCheck className="h-8 w-8" aria-hidden="true" />
              </div>
              <div className="max-w-md space-y-1">
                <h2 className="text-lg font-semibold">Ask Contextly anything</h2>
                <p className="text-sm text-slate-500">
                  Answers are grounded in your {readyDocsCount} ready document(s) using hybrid retrieval, reranking, and claim verification.
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-2">
                {[
                  "Summarize key findings across my documents",
                  "Compare the main concepts in my collection",
                  "What action items or limitations are mentioned?",
                ].map((prompt) => (
                  <button
                    key={prompt}
                    onClick={() => sendMessage(prompt)}
                    className="rounded-full border border-slate-200 px-3 py-1.5 text-xs text-slate-600 hover:border-indigo-400 hover:text-indigo-600 dark:border-slate-700 dark:text-slate-300"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m, msgIdx) => (
              <div key={m.id} className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}>
                <div
                  className={`max-w-[92%] rounded-2xl px-4 py-3 text-sm ${
                    m.role === "user"
                      ? "bg-indigo-600 text-white"
                      : m.error
                        ? "border border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-200"
                        : "border border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-900"
                  }`}
                >
                  {m.steps && m.steps.length > 0 && (
                    <details className="mb-2 rounded-lg bg-white/70 px-3 py-1.5 text-xs dark:bg-slate-950/60" open={m.live}>
                      <summary className="cursor-pointer font-medium text-slate-600 dark:text-slate-300">
                        {m.live ? `${m.steps[m.steps.length - 1].label}…` : `RAG pipeline (${m.steps.length} stages)`}
                      </summary>
                      <ul className="mt-1.5 space-y-1 text-slate-500">
                        {m.steps.map((s, idx) => (
                          <li key={idx}>
                            • {s.label} {s.duration_ms != null ? `(${s.duration_ms}ms)` : ""} {s.query ? `— “${s.query}”` : ""}
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}

                  {m.role === "user" ? (
                    <p className="whitespace-pre-wrap">{m.content}</p>
                  ) : m.live && !m.content ? (
                    <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                      <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-indigo-500" />
                      <span>
                        {m.steps?.length ? `${m.steps[m.steps.length - 1].label}…` : "Starting RAG pipeline…"}
                      </span>
                    </div>
                  ) : (
                    <div className="prose prose-sm max-w-none dark:prose-invert">
                      <SafeMarkdown remarkPlugins={[remarkGfm]}>{m.content}</SafeMarkdown>
                    </div>
                  )}

                  {m.role === "assistant" && !m.live && m.content && (
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-200/70 pt-2 text-xs text-slate-500 dark:border-slate-700">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {m.verification?.status === "passed" && <Badge variant="success">Verified</Badge>}
                        {m.verification?.status === "general_knowledge" && <Badge variant="warning">General Knowledge</Badge>}
                        {m.citations && m.citations.length > 0 && (
                          <button
                            onClick={() => {
                              setSelectedCitations(m.citations);
                              setShowSources(true);
                            }}
                            className="font-medium text-indigo-600 hover:underline dark:text-indigo-400"
                          >
                            {m.citations.length} source(s)
                          </button>
                        )}
                        {m.latency_ms ? <span>· {m.latency_ms}ms</span> : null}
                      </div>

                      <div className="flex items-center gap-1">
                        {msgIdx === messages.length - 1 && !busy && (
                          <button
                            aria-label="Regenerate answer"
                            onClick={() => {
                              const prevUser = [...messages].slice(0, msgIdx).reverse().find((x) => x.role === "user");
                              if (prevUser) sendMessage(prevUser.content);
                            }}
                            className="rounded p-1 hover:bg-slate-200 dark:hover:bg-slate-800"
                          >
                            <RotateCcw className="h-3.5 w-3.5" />
                          </button>
                        )}
                        <button
                          aria-label="Copy answer"
                          onClick={() => {
                            navigator.clipboard?.writeText(m.content);
                            setCopiedId(m.id);
                            setTimeout(() => setCopiedId(null), 1500);
                          }}
                          className="rounded p-1 hover:bg-slate-200 dark:hover:bg-slate-800"
                        >
                          {copiedId === m.id ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
                        </button>
                        <button
                          aria-label="Helpful"
                          onClick={() => api.sendFeedback({ message_id: m.id, rating: 1, citation_relevant: true })}
                          className="rounded p-1 hover:bg-slate-200 dark:hover:bg-slate-800"
                        >
                          <ThumbsUp className="h-3.5 w-3.5" />
                        </button>
                        <button
                          aria-label="Not helpful"
                          onClick={() => api.sendFeedback({ message_id: m.id, rating: -1, missing_answer: true })}
                          className="rounded p-1 hover:bg-slate-200 dark:hover:bg-slate-800"
                        >
                          <ThumbsDown className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  )}
                  {m.role === "assistant" && !m.live && m.citations && m.citations.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5 lg:hidden">
                      {m.citations.map((c) => (
                        <button
                          key={c.n}
                          onClick={() =>
                            c.document_id &&
                            onOpenViewer({ id: c.document_id, title: c.title, page: c.page_number, quote: c.quotes?.[0] })
                          }
                          className="rounded-md border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700 dark:border-indigo-800 dark:bg-indigo-950/60 dark:text-indigo-300"
                        >
                          [{c.n}] {c.title} · p.{c.page_number || 1}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))
          )}
          <div ref={bottomRef} />
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendMessage();
          }}
          className="flex items-end gap-2 border-t border-slate-200 p-3 dark:border-slate-800"
        >
          <textarea
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                sendMessage();
              }
            }}
            placeholder="Ask a question across your documents… (Enter to send, Shift+Enter for newline)"
            className="flex-1 resize-none rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm dark:border-slate-700 dark:bg-slate-950"
          />
          {busy ? (
            <Button type="button" variant="destructive" onClick={() => abortRef.current?.abort()} aria-label="Stop generation">
              <Square className="h-4 w-4" aria-hidden="true" />
            </Button>
          ) : (
            <Button type="submit" disabled={!input.trim()} aria-label="Send message">
              <Send className="h-4 w-4" aria-hidden="true" />
            </Button>
          )}
        </form>
      </Card>

      {showSources && (
        <Card className="hidden flex-col gap-3 overflow-hidden p-4 lg:flex">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">Sources & Citations</h2>
          <Badge variant="outline">{selectedCitations.length}</Badge>
        </div>
        <div className="flex-1 space-y-3 overflow-y-auto">
          {selectedCitations.length === 0 ? (
            <p className="py-8 text-center text-xs text-slate-500">Citations from answers will appear here with page numbers and verbatim quotes.</p>
          ) : (
            selectedCitations.map((c) => (
              <div key={c.n} className="space-y-2 rounded-xl border border-slate-200 p-3 text-xs dark:border-slate-800">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-indigo-600 dark:text-indigo-400">[{c.n}] {c.title}</span>
                  <Badge variant="outline">p.{c.page_number || 1}</Badge>
                </div>
                {c.section && <p className="text-slate-500">{c.section}</p>}
                {c.quotes?.[0] && <blockquote className="border-l-2 border-indigo-400 pl-2 italic text-slate-600 dark:text-slate-300">“{c.quotes[0]}”</blockquote>}
                {c.document_id && (
                  <Button
                    variant="outline"
                    size="sm"
                    className="w-full"
                    onClick={() =>
                      onOpenViewer({
                        id: c.document_id,
                        title: c.title,
                        page: c.page_number,
                        quote: c.quotes?.[0],
                      })
                    }
                  >
                    <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
                    Open at Page {c.page_number || 1}
                  </Button>
                )}
              </div>
            ))
          )}
        </div>
      </Card>
      )}
    </div>
  );
}
