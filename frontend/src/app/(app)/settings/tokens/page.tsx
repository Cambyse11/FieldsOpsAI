"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { z } from "zod";

import {
  Empty,
  Forbidden,
  Loading,
  PageHeader,
  QueryError,
  StatusBadge,
} from "@/components/common";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
import { api, apiVoid, ApiError } from "@/lib/api/client";
import { apiTokenSchema, issuedTokenSchema } from "@/lib/api/schemas";
import { formatDateTime, formatRelative } from "@/lib/format";
import { useSession } from "@/lib/session";

export default function TokensPage() {
  const { can } = useSession();
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [days, setDays] = useState(90);
  const [secret, setSecret] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const tokens = useQuery({
    queryKey: ["api-tokens"],
    queryFn: () => api("/users/me/api-tokens", z.array(apiTokenSchema)),
    enabled: can("mcp:use"),
  });
  const create = useMutation({
    mutationFn: () =>
      api("/users/me/api-tokens", issuedTokenSchema, {
        body: { name: name.trim(), expires_in_days: days },
      }),
    onSuccess: (issued) => {
      setSecret(issued.token);
      setCopied(false);
      setName("");
      void client.invalidateQueries({ queryKey: ["api-tokens"] });
    },
  });
  const revoke = useMutation({
    mutationFn: (id: string) => apiVoid(`/users/me/api-tokens/${id}`, { method: "DELETE" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["api-tokens"] }),
  });

  if (!can("mcp:use")) return <Forbidden what="API tokens require the MCP permission." />;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (name.trim()) create.mutate();
  }

  return (
    <>
      <PageHeader
        title="API tokens"
        description="Personal tokens for MCP clients (Claude Desktop, IDEs). They act with your role and are audited."
      />
      <Card className="mb-6">
        <CardHeader>
          <CardTitle className="text-base">New token</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <form onSubmit={submit} className="flex flex-wrap items-end gap-4">
            <div className="space-y-1">
              <Label htmlFor="token-name">Name</Label>
              <Input
                id="token-name"
                className="w-64"
                maxLength={80}
                placeholder="Claude Desktop on laptop"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="token-days">Expires in (days)</Label>
              <Input
                id="token-days"
                type="number"
                className="w-28"
                min={1}
                max={365}
                value={days}
                onChange={(e) => setDays(Number(e.target.value))}
              />
            </div>
            <Button type="submit" disabled={create.isPending || !name.trim()}>
              <KeyRound aria-hidden />
              Create token
            </Button>
          </form>
          {create.isError && (
            <Alert variant="destructive" role="alert">
              <AlertDescription>
                {create.error instanceof ApiError ? create.error.detail : "Creation failed."}
              </AlertDescription>
            </Alert>
          )}
          {secret && (
            <Alert>
              <KeyRound aria-hidden />
              <AlertTitle>Copy your token now — it will not be shown again</AlertTitle>
              <AlertDescription className="space-y-2">
                <code className="bg-muted block rounded p-2 font-mono text-xs break-all">
                  {secret}
                </code>
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      void navigator.clipboard.writeText(secret).then(() => setCopied(true))
                    }
                  >
                    <Copy aria-hidden />
                    {copied ? "Copied" : "Copy"}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setSecret(null)}>
                    Done
                  </Button>
                </div>
              </AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent>
          {tokens.isPending ? (
            <Loading />
          ) : tokens.isError ? (
            <QueryError error={tokens.error} />
          ) : tokens.data.length === 0 ? (
            <Empty>No token.</Empty>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Created</TableHead>
                  <TableHead>Expires</TableHead>
                  <TableHead>Last used</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {tokens.data.map((t) => {
                  const expired = t.expires_at !== null && new Date(t.expires_at) < new Date();
                  const state = t.revoked_at ? "REVOKED" : expired ? "EXPIRED" : "ACTIVE";
                  return (
                    <TableRow key={t.id}>
                      <TableCell>{t.name}</TableCell>
                      <TableCell>{formatDateTime(t.created_at)}</TableCell>
                      <TableCell>{formatDateTime(t.expires_at)}</TableCell>
                      <TableCell>{formatRelative(t.last_used_at)}</TableCell>
                      <TableCell>
                        <StatusBadge
                          value={state === "ACTIVE" ? "OPERATIONAL" : "CLOSED"}
                          label={state.toLowerCase()}
                        />
                      </TableCell>
                      <TableCell className="text-right">
                        {state === "ACTIVE" && (
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={revoke.isPending}
                            onClick={() => revoke.mutate(t.id)}
                          >
                            Revoke
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </>
  );
}
