import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, GraduationCap, Layers, RotateCcw, RotateCw, Trash2 } from "lucide-react";
import { api } from "../services/api";
import { Badge, Button, Card } from "../components/ui/primitives";

export function StudyPage() {
  const qc = useQueryClient();
  const [tab, setTab] = useState("flashcards");
  const [documentId, setDocumentId] = useState("");
  const [difficulty, setDifficulty] = useState("medium");
  const [flippedIds, setFlippedIds] = useState({});
  const [activeQuizId, setActiveQuizId] = useState(null);
  const [quizAnswers, setQuizAnswers] = useState({});
  const [quizResult, setQuizResult] = useState(null);

  const { data: documents = [] } = useQuery({ queryKey: ["documents"], queryFn: () => api.getDocuments() });
  const { data: flashcards = [] } = useQuery({
    queryKey: ["flashcards", documentId],
    queryFn: () => api.getFlashcards(documentId || null),
  });
  const { data: quizzes = [] } = useQuery({ queryKey: ["quizzes"], queryFn: api.getQuizzes });

  const completedDocs = documents.filter((d) => d.status === "completed");

  const genCards = useMutation({
    mutationFn: () => api.generateFlashcards({ document_id: documentId || null, count: 6, difficulty }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["flashcards"] }),
  });

  const genQuiz = useMutation({
    mutationFn: () => api.generateQuiz({ document_id: documentId || null, count: 5, difficulty }),
    onSuccess: (quiz) => {
      qc.invalidateQueries({ queryKey: ["quizzes"] });
      setActiveQuizId(quiz.id);
      setQuizAnswers({});
      setQuizResult(null);
    },
  });

  const activeQuiz = quizzes.find((q) => q.id === activeQuizId) || quizzes[0];

  const resetFlashcards = async () => {
    setFlippedIds({});
    const masteredCards = flashcards.filter((fc) => fc.mastered);
    if (masteredCards.length) {
      await Promise.all(masteredCards.map((fc) => api.toggleFlashcardMastered(fc.id, false)));
      qc.invalidateQueries({ queryKey: ["flashcards"] });
    }
  };

  const resetQuiz = () => {
    setQuizAnswers({});
    setQuizResult(null);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Study Assistant</h1>
          <p className="text-sm text-slate-500">Turn your uploaded notes and papers into active-recall flashcards and practice MCQ quizzes.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={documentId}
            onChange={(e) => setDocumentId(e.target.value)}
            aria-label="Select study document"
            className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm dark:border-slate-700 dark:bg-slate-950"
          >
            <option value="">All Completed Documents</option>
            {completedDocs.map((d) => (
              <option key={d.id} value={d.id}>
                {d.title}
              </option>
            ))}
          </select>
          <select
            value={difficulty}
            onChange={(e) => setDifficulty(e.target.value)}
            aria-label="Select difficulty"
            className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm dark:border-slate-700 dark:bg-slate-950"
          >
            <option value="easy">Easy</option>
            <option value="medium">Medium</option>
            <option value="hard">Hard</option>
          </select>
        </div>
      </div>

      <div className="flex gap-2 border-b border-slate-200 pb-3 dark:border-slate-800">
        <Button variant={tab === "flashcards" ? "default" : "outline"} size="sm" onClick={() => setTab("flashcards")}>
          <Layers className="h-4 w-4" aria-hidden="true" />
          Flashcards ({flashcards.length})
        </Button>
        <Button variant={tab === "quizzes" ? "default" : "outline"} size="sm" onClick={() => setTab("quizzes")}>
          <GraduationCap className="h-4 w-4" aria-hidden="true" />
          MCQ Quizzes ({quizzes.length})
        </Button>
      </div>

      {tab === "flashcards" ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-slate-500">
              {flashcards.filter((f) => f.mastered).length} of {flashcards.length} mastered
            </p>
            <div className="flex items-center gap-2">
              {flashcards.length > 0 && (
                <Button variant="outline" size="sm" onClick={resetFlashcards}>
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  Reset Deck
                </Button>
              )}
              <Button onClick={() => genCards.mutate()} disabled={genCards.isPending || completedDocs.length === 0}>
                {genCards.isPending ? "Generating…" : "Generate Flashcards"}
              </Button>
            </div>
          </div>
          {genCards.error && <p className="text-xs text-rose-600">{genCards.error.message}</p>}
          {flashcards.length === 0 ? (
            <Card className="py-12 text-center text-sm text-slate-500">Click “Generate Flashcards” to create study cards from your documents.</Card>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {flashcards.map((fc) => {
                const flipped = !!flippedIds[fc.id];
                return (
                  <Card key={fc.id} className="flex flex-col justify-between gap-4">
                    <div className="space-y-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <Badge variant={fc.difficulty === "hard" ? "danger" : fc.difficulty === "easy" ? "success" : "warning"}>{fc.difficulty}</Badge>
                        <span className="truncate text-xs text-slate-400">{fc.topic}</span>
                      </div>
                      <p className="text-sm font-semibold">{fc.question}</p>
                      {flipped ? (
                        <div className="rounded-lg bg-indigo-50/70 p-3 text-xs leading-relaxed text-slate-800 dark:bg-indigo-950/40 dark:text-slate-200">
                          {fc.answer}
                        </div>
                      ) : (
                        <p className="text-xs italic text-slate-400">Think about the answer, then reveal.</p>
                      )}
                      {fc.source_reference && <p className="text-[11px] text-slate-400">Source: {fc.source_reference}</p>}
                    </div>
                    <div className="flex items-center justify-between border-t border-slate-100 pt-3 dark:border-slate-800">
                      <Button variant="outline" size="sm" onClick={() => setFlippedIds((p) => ({ ...p, [fc.id]: !flipped }))}>
                        <RotateCw className="h-3.5 w-3.5" aria-hidden="true" />
                        {flipped ? "Hide" : "Reveal"}
                      </Button>
                      <div className="flex items-center gap-1">
                        <Button
                          variant={fc.mastered ? "default" : "ghost"}
                          size="sm"
                          onClick={async () => {
                            await api.toggleFlashcardMastered(fc.id, !fc.mastered);
                            qc.invalidateQueries({ queryKey: ["flashcards"] });
                          }}
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                          {fc.mastered ? "Mastered" : "Mark"}
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label="Delete flashcard"
                          onClick={async () => {
                            await api.deleteFlashcard(fc.id);
                            qc.invalidateQueries({ queryKey: ["flashcards"] });
                          }}
                        >
                          <Trash2 className="h-3.5 w-3.5 text-rose-500" />
                        </Button>
                      </div>
                    </div>
                  </Card>
                );
              })}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex flex-wrap gap-2">
              {quizzes.map((q) => (
                <Button
                  key={q.id}
                  variant={activeQuiz?.id === q.id ? "default" : "outline"}
                  size="sm"
                  onClick={() => {
                    setActiveQuizId(q.id);
                    setQuizAnswers({});
                    setQuizResult(null);
                  }}
                >
                  {q.title} {q.last_score != null ? `(${q.last_score}/${q.total_questions})` : ""}
                </Button>
              ))}
            </div>
            <Button onClick={() => genQuiz.mutate()} disabled={genQuiz.isPending || completedDocs.length === 0}>
              {genQuiz.isPending ? "Creating Quiz…" : "Generate MCQ Quiz"}
            </Button>
          </div>

          {!activeQuiz ? (
            <Card className="py-12 text-center text-sm text-slate-500">Click “Generate MCQ Quiz” to test your understanding.</Card>
          ) : (
            <Card className="space-y-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-lg font-semibold">{activeQuiz.title}</h2>
                <div className="flex items-center gap-2">
                  {(quizResult || Object.keys(quizAnswers).length > 0) && (
                    <Button variant="outline" size="sm" onClick={resetQuiz}>
                      <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                      Retake Quiz
                    </Button>
                  )}
                  <Badge>{activeQuiz.questions.length} Questions</Badge>
                </div>
              </div>
              <div className="space-y-5">
                {activeQuiz.questions.map((q, qIdx) => {
                  const fb = quizResult?.breakdown?.find((b) => b.index === qIdx);
                  return (
                    <div key={qIdx} className="space-y-2.5 rounded-xl border border-slate-200 p-4 dark:border-slate-800">
                      <div className="flex items-start justify-between gap-2">
                        <p className="text-sm font-medium">
                          {qIdx + 1}. {q.question}
                        </p>
                        <Badge variant="outline">{q.topic}</Badge>
                      </div>
                      <div className="grid gap-2 sm:grid-cols-2">
                        {q.options.map((opt, optIdx) => {
                          const chosen = quizAnswers[String(qIdx)] === optIdx;
                          const isCorrect = fb && fb.correct_index === optIdx;
                          const isWrongChosen = fb && chosen && !fb.is_correct;
                          return (
                            <button
                              key={optIdx}
                              type="button"
                              disabled={!!quizResult}
                              onClick={() => setQuizAnswers((prev) => ({ ...prev, [String(qIdx)]: optIdx }))}
                              className={`rounded-lg border px-3 py-2 text-left text-xs transition ${
                                isCorrect
                                  ? "border-emerald-500 bg-emerald-50 font-semibold text-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-200"
                                  : isWrongChosen
                                    ? "border-rose-500 bg-rose-50 text-rose-800 dark:bg-rose-950/50 dark:text-rose-200"
                                    : chosen
                                      ? "border-indigo-500 bg-indigo-50 text-indigo-700 dark:bg-indigo-950/50 dark:text-indigo-200"
                                      : "border-slate-200 hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800"
                              }`}
                            >
                              {opt}
                            </button>
                          );
                        })}
                      </div>
                      {fb && (
                        <p className="text-xs text-slate-600 dark:text-slate-300">
                          <strong>Explanation:</strong> {fb.explanation} {fb.source_reference ? `(${fb.source_reference})` : ""}
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                {quizResult ? (
                  <div className="text-sm font-semibold">
                    Score: {quizResult.score} / {quizResult.total} ({quizResult.percentage}%)
                    {quizResult.weak_topics?.length > 0 && (
                      <span className="ml-2 text-xs font-normal text-amber-600">Review: {quizResult.weak_topics.join(", ")}</span>
                    )}
                  </div>
                ) : (
                  <span className="text-xs text-slate-500">Select one option per question and submit.</span>
                )}
                <div className="flex items-center gap-2">
                  {(quizResult || Object.keys(quizAnswers).length > 0) && (
                    <Button variant="outline" onClick={resetQuiz}>
                      <RotateCcw className="h-4 w-4" aria-hidden="true" />
                      Reset & Answer Again
                    </Button>
                  )}
                  {!quizResult && (
                    <Button
                      onClick={async () => {
                        const res = await api.submitQuiz(activeQuiz.id, quizAnswers);
                        setQuizResult(res);
                        qc.invalidateQueries({ queryKey: ["quizzes"] });
                      }}
                    >
                      Submit Quiz
                    </Button>
                  )}
                </div>
              </div>
            </Card>
          )}
        </div>
      )}
    </div>
  );
}
