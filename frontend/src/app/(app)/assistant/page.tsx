"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquarePlus, Send } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { z } from "zod";

import { RunConsole } from "@/components/agent/run-console";
import { Empty, Loading, PageHeader, QueryError, StatusBadge } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { useAgentRun } from "@/lib/agent";
import { api } from "@/lib/api/client";
import { conversationSchema, runSummarySchema } from "@/lib/api/schemas";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

const conversationDetailSchema = conversationSchema.extend({ runs: z.array(runSummarySchema) });

const EXAMPLES = [
  "EQ-104 stopped sending data since this morning. What should I check?",
  "What is the procedure to replace the battery of a data logger?",
  "Why would a vibrating wire sensor report readings out of range?",
];

function Assistant() {
  const params = useSearchParams();
  const router = useRouter();
  const client = useQueryClient();
  const run = useAgentRun();
  const { load, reset } = run;
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const runParam = params.get("run");

  const conversations = useQuery({
    queryKey: ["conversations"],
    queryFn: () => api("/conversations", z.array(conversationSchema)),
  });
  const conversation = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => api(`/conversations/${conversationId}`, conversationDetailSchema),
    enabled: Boolean(conversationId),
  });
  const create = useMutation({
    mutationFn: (title: string) => api("/conversations", conversationSchema, { body: { title } }),
  });

  // Deep link: /assistant?run=<id> reopens a run (from the dashboard, approvals, a report).
  useEffect(() => {
    if (runParam) void load(runParam).catch(() => undefined);
  }, [runParam, load]);

  async function send(event?: FormEvent, text = message) {
    event?.preventDefault();
    const content = text.trim();
    if (content.length < 3) return;
    let id = conversationId;
    if (!id) {
      const created = await create.mutateAsync(content.slice(0, 80));
      id = created.id;
      setConversationId(id);
    }
    setMessage("");
    if (runParam) router.replace("/assistant");
    await run.start(`/conversations/${id}/messages`, { content });
    void client.invalidateQueries({ queryKey: ["conversations"] });
    void client.invalidateQueries({ queryKey: ["conversation", id] });
  }

  function openConversation(id: string | null) {
    setConversationId(id);
    reset();
    if (runParam) router.replace("/assistant");
  }

  const busy = run.state.phase === "streaming" || create.isPending;

  return (
    <>
      <PageHeader
        title="Assistant"
        description="Ask about equipment, incidents and procedures. Answers cite their sources; actions need approval."
      />
      <div className="grid gap-6 lg:grid-cols-[16rem_1fr]">
        <Card className="h-fit">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-sm">Conversations</CardTitle>
            <Button
              size="icon"
              variant="ghost"
              aria-label="New conversation"
              onClick={() => openConversation(null)}
            >
              <MessageSquarePlus aria-hidden />
            </Button>
          </CardHeader>
          <CardContent className="px-2">
            {conversations.isPending ? (
              <Loading />
            ) : conversations.isError ? (
              <QueryError error={conversations.error} />
            ) : conversations.data.length === 0 ? (
              <Empty>None yet.</Empty>
            ) : (
              <ul className="space-y-1">
                {conversations.data.map((c) => (
                  <li key={c.id}>
                    <button
                      type="button"
                      onClick={() => openConversation(c.id)}
                      className={cn(
                        "hover:bg-muted w-full rounded-md px-2 py-1.5 text-left text-sm",
                        c.id === conversationId && "bg-muted font-medium",
                      )}
                    >
                      <span className="line-clamp-1">{c.title}</span>
                      <span className="text-muted-foreground text-xs">
                        {formatRelative(c.updated_at)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <div className="space-y-4">
          {conversation.data && conversation.data.runs.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Earlier in this conversation</CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="space-y-1 text-sm">
                  {conversation.data.runs.map((r) => (
                    <li key={r.id} className="flex items-center gap-2">
                      <StatusBadge value={r.status} />
                      <button
                        type="button"
                        className="line-clamp-1 text-left underline"
                        onClick={() => void load(r.id)}
                      >
                        {r.request}
                      </button>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}

          <form onSubmit={(e) => void send(e)} className="space-y-2">
            <Textarea
              aria-label="Message"
              placeholder="Describe the problem or ask a question…"
              value={message}
              minLength={3}
              maxLength={4000}
              rows={3}
              onChange={(e) => setMessage(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void send();
                }
              }}
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-2">
                {!conversationId &&
                  run.state.phase === "idle" &&
                  EXAMPLES.map((example) => (
                    <Button
                      key={example}
                      type="button"
                      size="sm"
                      variant="outline"
                      className="h-auto max-w-80 text-left text-xs whitespace-normal"
                      onClick={() => void send(undefined, example)}
                    >
                      {example}
                    </Button>
                  ))}
              </div>
              <Button type="submit" disabled={busy || message.trim().length < 3}>
                <Send aria-hidden />
                Send
              </Button>
            </div>
          </form>

          <RunConsole state={run.state} onAnswer={run.answer} onReload={run.load} />
        </div>
      </div>
    </>
  );
}

export default function AssistantPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Assistant />
    </Suspense>
  );
}
