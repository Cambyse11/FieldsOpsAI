"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import {
  Empty,
  FilterSelect,
  Loading,
  PageHeader,
  Pager,
  QueryError,
  StatusBadge,
} from "@/components/common";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { api, query } from "@/lib/api/client";
import { equipmentStatusSchema, equipmentSummarySchema, page } from "@/lib/api/schemas";
import { formatRelative, humanize } from "@/lib/format";

const LIMIT = 25;
const CATEGORIES = ["SENSOR", "DAQ", "POWER", "COMMS", "ENVIRONMENTAL"] as const;

function EquipmentList() {
  const params = useSearchParams();
  const [status, setStatus] = useState(params.get("status") ?? "");
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const filters = { status, category, q: search.trim(), offset, limit: LIMIT };

  const equipment = useQuery({
    queryKey: ["equipment", filters],
    queryFn: () => api(`/equipment${query(filters)}`, page(equipmentSummarySchema)),
    placeholderData: keepPreviousData,
  });
  const filter = (set: (v: string) => void) => (value: string) => {
    set(value);
    setOffset(0);
  };

  return (
    <>
      <PageHeader title="Equipment" description="Monitoring assets deployed on site." />
      <div className="mb-4 flex flex-wrap items-center gap-4">
        <Input
          className="w-64"
          aria-label="Search equipment"
          placeholder="Search tag or model"
          value={search}
          onChange={(e) => filter(setSearch)(e.target.value)}
        />
        <FilterSelect
          label="Status"
          value={status}
          options={equipmentStatusSchema.options}
          onChange={filter(setStatus)}
        />
        <FilterSelect
          label="Category"
          value={category}
          options={CATEGORIES}
          onChange={filter(setCategory)}
        />
      </div>
      <Card>
        <CardContent>
          {equipment.isPending ? (
            <Loading rows={8} />
          ) : equipment.isError ? (
            <QueryError error={equipment.error} />
          ) : equipment.data.items.length === 0 ? (
            <Empty>No equipment matches these filters.</Empty>
          ) : (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Tag</TableHead>
                    <TableHead>Model</TableHead>
                    <TableHead>Category</TableHead>
                    <TableHead>Site</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Last seen</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {equipment.data.items.map((e) => (
                    <TableRow key={e.tag}>
                      <TableCell>
                        <Link className="font-mono underline" href={`/equipment/${e.tag}`}>
                          {e.tag}
                        </Link>
                      </TableCell>
                      <TableCell>
                        {e.model_name}{" "}
                        <span className="text-muted-foreground text-xs">{e.model_code}</span>
                      </TableCell>
                      <TableCell>{humanize(e.category)}</TableCell>
                      <TableCell>{e.site_name}</TableCell>
                      <TableCell>
                        <StatusBadge value={e.status} />
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {formatRelative(e.last_seen_at)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <Pager
                total={equipment.data.total}
                limit={LIMIT}
                offset={offset}
                onChange={setOffset}
              />
            </>
          )}
        </CardContent>
      </Card>
    </>
  );
}

export default function EquipmentPage() {
  return (
    <Suspense fallback={<Loading rows={8} />}>
      <EquipmentList />
    </Suspense>
  );
}
