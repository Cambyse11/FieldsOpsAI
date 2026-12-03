"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search, Upload } from "lucide-react";
import { useState, type FormEvent } from "react";
import { z } from "zod";

import {
  Empty,
  FilterSelect,
  Loading,
  PageHeader,
  Pager,
  QueryError,
  StatusBadge,
} from "@/components/common";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { api, ApiError, query } from "@/lib/api/client";
import {
  documentSummarySchema,
  page,
  searchResponseSchema,
  type Citation,
} from "@/lib/api/schemas";
import { formatDateTime, humanize } from "@/lib/format";
import { useSession } from "@/lib/session";

const LIMIT = 20;
const DOC_TYPES = ["MANUAL", "PROCEDURE", "TROUBLESHOOTING", "BULLETIN"] as const;

function citationText(c: Citation) {
  const pageText = c.page_number ? `, p. ${c.page_number}` : "";
  return `${c.document_reference} v${c.version_number} — ${c.section}${pageText}`;
}

function SearchPanel() {
  const [text, setText] = useState("");
  const search = useMutation({
    mutationFn: (q: string) =>
      api("/search", searchResponseSchema, { body: { query: q, top_k: 8 } }),
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    if (text.trim().length >= 2) search.mutate(text.trim());
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Search the documentation</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <form onSubmit={submit} className="flex gap-2" role="search">
          <Input
            aria-label="Search query"
            placeholder="e.g. modem reboot procedure after firmware update"
            value={text}
            maxLength={500}
            onChange={(e) => setText(e.target.value)}
          />
          <Button type="submit" disabled={search.isPending}>
            <Search aria-hidden />
            Search
          </Button>
        </form>
        {search.isError && <QueryError error={search.error} />}
        {search.data &&
          (search.data.hits.length === 0 ? (
            <Empty>No passage found.</Empty>
          ) : (
            <ol className="space-y-3" aria-label="Search results">
              {search.data.hits.map((hit) => (
                <li key={hit.chunk_id} className="rounded-md border p-3 text-sm">
                  <div className="mb-1 flex flex-wrap items-center gap-2">
                    <span className="font-medium">{hit.citation.document_title}</span>
                    <Badge variant="outline">{humanize(hit.doc_type)}</Badge>
                  </div>
                  <p className="text-muted-foreground line-clamp-4 whitespace-pre-line">
                    {hit.content}
                  </p>
                  <p className="mt-2 font-mono text-xs">{citationText(hit.citation)}</p>
                </li>
              ))}
            </ol>
          ))}
        {search.data && (
          <p className="text-muted-foreground text-xs">
            Mode {search.data.mode} · embeddings {search.data.embedding_model}
            {search.data.reranker_model ? ` · reranker ${search.data.reranker_model}` : ""}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

function UploadDialog() {
  const client = useQueryClient();
  const { user } = useSession();
  const [open, setOpen] = useState(false);
  const upload = useMutation({
    mutationFn: (form: FormData) =>
      api("/documents", z.object({ id: z.string() }).loose(), { body: form }),
    onSuccess: () => {
      setOpen(false);
      void client.invalidateQueries({ queryKey: ["documents"] });
    },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    upload.mutate(new FormData(event.currentTarget));
  }
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button>
          <Upload aria-hidden />
          Upload document
        </Button>
      </DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>Upload a document</DialogTitle>
            <DialogDescription>
              PDF, Markdown or text. It is parsed, chunked and embedded in the background.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2">
            <Label htmlFor="file">File</Label>
            <Input id="file" name="file" type="file" required accept=".pdf,.md,.txt" />
          </div>
          <div className="space-y-2">
            <Label htmlFor="title">Title</Label>
            <Input id="title" name="title" required minLength={3} maxLength={200} />
          </div>
          <div className="space-y-2">
            <Label htmlFor="doc_type">Type</Label>
            <select
              id="doc_type"
              name="doc_type"
              className="bg-background h-9 w-full rounded-md border px-2 text-sm"
              defaultValue="PROCEDURE"
            >
              {DOC_TYPES.map((t) => (
                <option key={t} value={t}>
                  {humanize(t)}
                </option>
              ))}
            </select>
          </div>
          {user.clearance === "RESTRICTED" && (
            <div className="space-y-2">
              <Label htmlFor="classification">Classification</Label>
              <select
                id="classification"
                name="classification"
                className="bg-background h-9 w-full rounded-md border px-2 text-sm"
                defaultValue="INTERNAL"
              >
                <option value="INTERNAL">Internal</option>
                <option value="RESTRICTED">Restricted</option>
              </select>
            </div>
          )}
          {upload.isError && (
            <Alert variant="destructive" role="alert">
              <AlertDescription>
                {upload.error instanceof ApiError ? upload.error.detail : "Upload failed."}
              </AlertDescription>
            </Alert>
          )}
          <DialogFooter>
            <Button type="submit" disabled={upload.isPending}>
              {upload.isPending ? "Uploading…" : "Upload"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default function KnowledgePage() {
  const { can } = useSession();
  const [type, setType] = useState("");
  const [offset, setOffset] = useState(0);
  const filters = { type, offset, limit: LIMIT };
  const documents = useQuery({
    queryKey: ["documents", filters],
    queryFn: () => api(`/documents${query(filters)}`, page(documentSummarySchema)),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <PageHeader
        title="Knowledge base"
        description="Manuals, procedures, troubleshooting guides and bulletins the assistant cites."
        actions={can("documents:upload") ? <UploadDialog /> : null}
      />
      <div className="space-y-6">
        <SearchPanel />
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-base">Documents</CardTitle>
            <FilterSelect
              label="Type"
              value={type}
              options={DOC_TYPES}
              onChange={(v) => {
                setType(v);
                setOffset(0);
              }}
            />
          </CardHeader>
          <CardContent>
            {documents.isPending ? (
              <Loading rows={6} />
            ) : documents.isError ? (
              <QueryError error={documents.error} />
            ) : documents.data.items.length === 0 ? (
              <Empty>No document.</Empty>
            ) : (
              <>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Reference</TableHead>
                      <TableHead>Title</TableHead>
                      <TableHead>Type</TableHead>
                      <TableHead>Models</TableHead>
                      <TableHead>Version</TableHead>
                      <TableHead>Updated</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {documents.data.items.map((d) => (
                      <TableRow key={d.id}>
                        <TableCell className="font-mono text-xs">{d.reference}</TableCell>
                        <TableCell>
                          {d.title}
                          {d.classification === "RESTRICTED" && (
                            <StatusBadge className="ml-2" value="RESTRICTED" label="Restricted" />
                          )}
                          {d.archived && (
                            <StatusBadge className="ml-2" value="ARCHIVED" label="Archived" />
                          )}
                        </TableCell>
                        <TableCell>{humanize(d.doc_type)}</TableCell>
                        <TableCell className="text-xs">{d.model_codes.join(", ") || "—"}</TableCell>
                        <TableCell>{d.active_version ? `v${d.active_version}` : "—"}</TableCell>
                        <TableCell className="text-muted-foreground">
                          {formatDateTime(d.updated_at)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                <Pager
                  total={documents.data.total}
                  limit={LIMIT}
                  offset={offset}
                  onChange={setOffset}
                />
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </>
  );
}
