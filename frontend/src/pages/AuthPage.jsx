import { useState } from "react";
import { BookOpenCheck, Eye, EyeOff, Lock, Sparkles } from "lucide-react";
import { ContextlyLogo } from "../components/common/ContextlyLogo";
import { useAuth } from "../contexts/AuthContext";
import { Button, Card, Input } from "../components/ui/primitives";

export function AuthPage() {
  const { login, register } = useAuth();
  const [mode, setMode] = useState("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (mode === "login") await login(email, password);
      else await register(name, email, password);
    } catch (err) {
      setError(err.message || "Authentication failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="grid min-h-dvh grid-cols-1 bg-slate-50 dark:bg-slate-950 lg:grid-cols-2">
      <section className="hidden flex-col justify-between bg-gradient-to-br from-indigo-600 via-violet-600 to-slate-900 p-12 text-white lg:flex">
        <div className="flex items-center gap-3 text-xl font-bold tracking-tight">
          <ContextlyLogo className="h-10 w-10" />
          Contextly
        </div>
        <div className="max-w-md space-y-6">
          <h1 className="text-4xl font-bold leading-tight">Your Personal AI Knowledge Intelligence Platform</h1>
          <p className="text-base text-indigo-100">
            Store documents in collections, run hybrid vector + BM25 search with cross-encoder reranking, chat with verified page-level
            citations, explore knowledge graphs, and study with AI flashcards and quizzes.
          </p>
          <div className="grid gap-3 text-sm text-indigo-100">
            <div className="flex items-center gap-2.5">
              <Sparkles className="h-4 w-4 text-amber-300" aria-hidden="true" />
              <span>Multi-tenant isolated RAG workspaces</span>
            </div>
            <div className="flex items-center gap-2.5">
              <BookOpenCheck className="h-4 w-4 text-emerald-300" aria-hidden="true" />
              <span>Verified citations with exact quotes & page references</span>
            </div>
            <div className="flex items-center gap-2.5">
              <Lock className="h-4 w-4 text-sky-300" aria-hidden="true" />
              <span>Argon2 + JWT authentication & prompt-injection defense</span>
            </div>
          </div>
        </div>
        <p className="text-xs text-indigo-200/80">Contextly v2.0 · FastAPI + LangGraph + Qdrant + React 19</p>
      </section>

      <section className="flex items-center justify-center p-6 sm:p-12">
        <Card className="w-full max-w-md space-y-6 p-8">
          <div className="space-y-1.5">
            <div className="mb-3 flex items-center gap-2.5 lg:hidden">
              <ContextlyLogo className="h-8 w-8" />
              <span className="text-lg font-bold tracking-tight">Contextly</span>
            </div>
            <h2 className="text-2xl font-bold tracking-tight">{mode === "login" ? "Welcome back" : "Create your workspace"}</h2>
            <p className="text-sm text-slate-500">
              {mode === "login" ? "Sign in to access your Contextly knowledge base." : "Register a private workspace for your documents and AI chats."}
            </p>
          </div>

          <div className="grid grid-cols-2 rounded-lg bg-slate-100 p-1 dark:bg-slate-800">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError("");
              }}
              className={`rounded-md py-1.5 text-sm font-medium transition ${
                mode === "login" ? "bg-white shadow-xs dark:bg-slate-900" : "text-slate-600 dark:text-slate-400"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError("");
              }}
              className={`rounded-md py-1.5 text-sm font-medium transition ${
                mode === "register" ? "bg-white shadow-xs dark:bg-slate-900" : "text-slate-600 dark:text-slate-400"
              }`}
            >
              Register
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "register" && (
              <div className="space-y-1.5">
                <label htmlFor="auth-name" className="block text-sm font-medium">
                  Full Name
                </label>
                <Input id="auth-name" value={name} onChange={(e) => setName(e.target.value)} required placeholder="Alex Rivera" />
              </div>
            )}
            <div className="space-y-1.5">
              <label htmlFor="auth-email" className="block text-sm font-medium">
                Email
              </label>
              <Input
                id="auth-email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                placeholder="you@example.com"
              />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="auth-password" className="block text-sm font-medium">
                Password
              </label>
              <div className="relative">
                <Input
                  id="auth-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  placeholder="Minimum 6 characters"
                  className="pr-10"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  className="absolute inset-y-0 right-0 flex items-center px-3 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 cursor-pointer"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" aria-hidden="true" /> : <Eye className="h-4 w-4" aria-hidden="true" />}
                </button>
              </div>
            </div>

            {error && (
              <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700 dark:bg-rose-950/50 dark:text-rose-300">
                {error}
              </p>
            )}

            <Button type="submit" disabled={busy} className="h-10 w-full">
              {busy ? "Please wait…" : mode === "login" ? "Sign In to Contextly" : "Create Account"}
            </Button>
          </form>
        </Card>
      </section>
    </main>
  );
}
