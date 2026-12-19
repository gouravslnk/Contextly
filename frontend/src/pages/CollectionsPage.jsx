import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderPlus, MessageSquare, Trash2 } from "lucide-react";
import { api } from "../services/api";
import { Badge, Button, Card, Input } from "../components/ui/primitives";

const COLORS = ["#6366f1", "#10b981", "#f59e0b", "#ec4899", "#06b6d4", "#8b5cf6"];

export function CollectionsPage({ onOpenCollectionInLibrary, onChatWithCollection }) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [color, setColor] = useState(COLORS[0]);

  const { data: collections = [] } = useQuery({ queryKey: ["collections"], queryFn: api.getCollections });

  const createMutation = useMutation({
    mutationFn: () => api.createCollection({ name, description, color }),
    onSuccess: () => {
      setName("");
      setDescription("");
      qc.invalidateQueries({ queryKey: ["collections"] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: api.deleteCollection,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["collections"] });
      qc.invalidateQueries({ queryKey: ["documents"] });
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Collections</h1>
        <p className="text-sm text-slate-500">Group documents into focused workspaces for scoped retrieval and chat.</p>
      </div>

      <Card>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) createMutation.mutate();
          }}
          className="grid gap-3 sm:grid-cols-12 sm:items-end"
        >
          <div className="space-y-1 sm:col-span-4">
            <label htmlFor="col-name" className="text-xs font-medium">
              Collection Name
            </label>
            <Input id="col-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g., System Design, Research Papers" required />
          </div>
          <div className="space-y-1 sm:col-span-5">
            <label htmlFor="col-desc" className="text-xs font-medium">
              Description
            </label>
            <Input id="col-desc" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Optional scope description" />
          </div>
          <div className="flex items-center gap-1.5 sm:col-span-1">
            {COLORS.map((c) => (
              <button
                key={c}
                type="button"
                aria-label={`Select color ${c}`}
                onClick={() => setColor(c)}
                className={`h-5 w-5 rounded-full transition ${color === c ? "ring-2 ring-slate-900 ring-offset-2 dark:ring-white" : ""}`}
                style={{ backgroundColor: c }}
              />
            ))}
          </div>
          <Button type="submit" disabled={createMutation.isPending} className="sm:col-span-2">
            <FolderPlus className="h-4 w-4" aria-hidden="true" />
            Create
          </Button>
        </form>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {collections.map((col) => (
          <Card key={col.id} className="flex flex-col justify-between gap-4">
            <div className="space-y-2">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span className="h-3.5 w-3.5 rounded-full" style={{ backgroundColor: col.color }} />
                  <h2 className="text-base font-semibold">{col.name}</h2>
                </div>
                <Badge variant="outline">{col.document_count} docs</Badge>
              </div>
              <p className="text-xs text-slate-500">{col.description || "No description provided."}</p>
            </div>
            <div className="flex items-center justify-between border-t border-slate-100 pt-3 dark:border-slate-800">
              <div className="flex gap-2">
                <Button variant="outline" size="sm" onClick={() => onOpenCollectionInLibrary(col.id)}>
                  Documents
                </Button>
                <Button size="sm" onClick={() => onChatWithCollection(col.id)}>
                  <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
                  Chat
                </Button>
              </div>
              <Button variant="ghost" size="icon" aria-label={`Delete ${col.name}`} onClick={() => deleteMutation.mutate(col.id)}>
                <Trash2 className="h-4 w-4 text-rose-500" aria-hidden="true" />
              </Button>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
