import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BarChart3,
  BookOpen,
  FolderKanban,
  LayoutDashboard,
  Library,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Sparkles,
  Sun,
  X,
} from "lucide-react";
import { ContextlyLogo } from "./components/common/ContextlyLogo";
import { useAuth } from "./contexts/AuthContext";
import { api } from "./services/api";
import { AuthPage } from "./pages/AuthPage";
import { DashboardPage } from "./pages/DashboardPage";
import { LibraryPage } from "./pages/LibraryPage";
import { CollectionsPage } from "./pages/CollectionsPage";
import { ChatPage } from "./pages/ChatPage";
import { SearchPage } from "./pages/SearchPage";
import { InsightsPage } from "./pages/InsightsPage";
import { StudyPage } from "./pages/StudyPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { DocumentViewerModal } from "./components/common/DocumentViewerModal";
import { Button } from "./components/ui/primitives";

const NAV_ITEMS = [
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { id: "chat", label: "AI Chat", icon: MessageSquare },
  { id: "search", label: "Smart Search", icon: Search },
  { id: "library", label: "Knowledge Library", icon: Library },
  { id: "collections", label: "Collections", icon: FolderKanban },
  { id: "insights", label: "Knowledge Insights", icon: Sparkles },
  { id: "study", label: "Study Assistant", icon: BookOpen },
  { id: "analytics", label: "Workflows & Analytics", icon: BarChart3 },
];

export default function App() {
  const { user, loading, theme, toggleTheme, logout } = useAuth();
  const [tab, setTab] = useState("dashboard");
  const [navPayload, setNavPayload] = useState({});
  const [viewerDoc, setViewerDoc] = useState(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const drawerRef = useRef(null);

  const { data: collections = [] } = useQuery({
    queryKey: ["collections"],
    queryFn: api.getCollections,
    enabled: !!user,
  });

  if (loading) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-slate-50 text-sm text-slate-500 dark:bg-slate-950">
        Loading Contextly…
      </div>
    );
  }

  if (!user) return <AuthPage />;

  const navigate = (target, payload = {}) => {
    setNavPayload(payload);
    setTab(target);
    if (drawerRef.current?.open) drawerRef.current.close();
  };

  const SidebarContent = ({ compact = false }) => (
    <div className="flex h-full flex-col justify-between gap-4 p-3">
      <div className="space-y-5">
        <div className="flex items-center justify-between gap-1">
          <div className="flex items-center gap-2 text-base font-bold tracking-tight">
            <ContextlyLogo className="h-8 w-8 shrink-0" />
            {!compact && <span>Contextly</span>}
          </div>
          <div className="flex items-center gap-0.5">
            <Button variant="ghost" size="icon" onClick={toggleTheme} aria-label="Toggle color theme">
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>
            {!compact && (
              <Button variant="ghost" size="icon" className="hidden lg:inline-flex" onClick={() => setSidebarOpen(false)} aria-label="Collapse sidebar">
                <PanelLeftClose className="h-4 w-4" />
              </Button>
            )}
          </div>
        </div>

        <nav aria-label="Primary navigation" className="space-y-1">
          {NAV_ITEMS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => navigate(id)}
              className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                tab === id
                  ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/70 dark:text-indigo-300"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
              }`}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              {label}
            </button>
          ))}
        </nav>

        {collections.length > 0 && (
          <div className="space-y-2 border-t border-slate-200 pt-4 dark:border-slate-800">
            <p className="px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Your Collections</p>
            <div className="space-y-1">
              {collections.slice(0, 6).map((c) => (
                <button
                  key={c.id}
                  onClick={() => navigate("library", { collectionId: c.id })}
                  className="flex w-full items-center justify-between rounded-lg px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
                >
                  <span className="flex items-center gap-2 truncate">
                    <span className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: c.color }} />
                    <span className="truncate">{c.name}</span>
                  </span>
                  <span className="text-slate-400">{c.document_count}</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="flex items-center justify-between border-t border-slate-200 pt-3 dark:border-slate-800">
        <div className="min-w-0">
          <p className="truncate text-xs font-semibold">{user.name}</p>
          <p className="truncate text-[11px] text-slate-400">{user.email}</p>
        </div>
        <Button variant="ghost" size="icon" onClick={logout} aria-label="Sign out">
          <LogOut className="h-4 w-4 text-slate-500" aria-hidden="true" />
        </Button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-dvh bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {sidebarOpen ? (
        <aside className="sticky top-0 hidden h-dvh w-56 shrink-0 border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 lg:block">
          <SidebarContent />
        </aside>
      ) : (
        <div className="sticky top-0 hidden h-dvh w-12 shrink-0 flex-col items-center border-r border-slate-200 bg-white py-3 dark:border-slate-800 dark:bg-slate-900 lg:flex">
          <Button variant="ghost" size="icon" onClick={() => setSidebarOpen(true)} aria-label="Expand sidebar">
            <PanelLeftOpen className="h-4 w-4" />
          </Button>
        </div>
      )}

      <dialog ref={drawerRef} aria-label="Navigation menu" className="m-0 h-dvh max-h-none w-72 border-0 bg-white p-0 backdrop:bg-slate-950/50 dark:bg-slate-900">
        <div className="flex justify-end p-2">
          <Button variant="ghost" size="icon" onClick={() => drawerRef.current?.close()} aria-label="Close navigation menu" autoFocus>
            <X className="h-4 w-4" />
          </Button>
        </div>
        <SidebarContent compact />
      </dialog>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-slate-900 lg:hidden">
          <Button variant="ghost" size="icon" onClick={() => drawerRef.current?.showModal()} aria-label="Open navigation menu">
            <Menu className="h-5 w-5" />
          </Button>
          <span className="inline-flex items-center gap-2 font-bold">
            <ContextlyLogo className="h-6 w-6" />
            Contextly
          </span>
          <Button variant="ghost" size="icon" onClick={toggleTheme} aria-label="Toggle color theme">
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </Button>
        </header>

        <main className={`mx-auto w-full flex-1 ${tab === "chat" ? "p-3 sm:p-4" : "max-w-[1600px] p-4 sm:p-6"}`}>
          {tab === "dashboard" && <DashboardPage onNavigate={navigate} />}
          {tab === "library" && <LibraryPage initialCollectionId={navPayload.collectionId} onOpenViewer={(d) => setViewerDoc(d)} />}
          {tab === "collections" && (
            <CollectionsPage
              onOpenCollectionInLibrary={(cid) => navigate("library", { collectionId: cid })}
              onChatWithCollection={(cid) => navigate("chat", { collectionId: cid })}
            />
          )}
          {tab === "chat" && (
            <ChatPage
              initialConversationId={navPayload.conversationId}
              initialCollectionId={navPayload.collectionId}
              onOpenViewer={(d) => setViewerDoc(d)}
            />
          )}
          {tab === "search" && <SearchPage initialQuery={navPayload.query} onOpenViewer={(d) => setViewerDoc(d)} />}
          {tab === "insights" && <InsightsPage />}
          {tab === "study" && <StudyPage />}
          {tab === "analytics" && <AnalyticsPage />}
        </main>
      </div>

      <DocumentViewerModal
        documentId={viewerDoc?.id || null}
        title={viewerDoc?.title}
        targetPage={viewerDoc?.page}
        highlightQuote={viewerDoc?.quote}
        onClose={() => setViewerDoc(null)}
      />
    </div>
  );
}
