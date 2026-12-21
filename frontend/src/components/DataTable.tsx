"use client";

import { ArrowUpDown, Search } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState, type ReactNode } from "react";

import { Button } from "./Button";
import { EmptyState } from "./EmptyState";
import { Input } from "./Input";

export interface ColumnDef<T> {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  sortValue?: (row: T) => string | number;
}

export interface DataTableProps<T> {
  rows: T[];
  columns: ColumnDef<T>[];
  rowKey: (row: T) => string;
  searchFilter?: (row: T, query: string) => boolean;
  pageSize?: number;
}

export function DataTable<T>({
  rows,
  columns,
  rowKey,
  searchFilter,
  pageSize = 10
}: DataTableProps<T>) {
  const t = useTranslations("common");
  const [query, setQuery] = useState("");
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [sortAsc, setSortAsc] = useState(true);
  const [page, setPage] = useState(1);

  const filtered = useMemo(() => {
    if (!query.trim() || !searchFilter) return rows;
    const q = query.trim().toLowerCase();
    return rows.filter((r) => searchFilter(r, q));
  }, [rows, query, searchFilter]);

  const sorted = useMemo(() => {
    if (!sortKey) return filtered;
    const col = columns.find((c) => c.key === sortKey);
    if (!col?.sortValue) return filtered;
    const extractor = col.sortValue;
    return [...filtered].sort((a, b) => {
      const av = extractor(a);
      const bv = extractor(b);
      if (av < bv) return sortAsc ? -1 : 1;
      if (av > bv) return sortAsc ? 1 : -1;
      return 0;
    });
  }, [filtered, sortKey, sortAsc, columns]);

  const totalPages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const pageRows = sorted.slice((safePage - 1) * pageSize, safePage * pageSize);

  return (
    <div className="rounded-lg border border-border bg-card shadow-subtle">
      {searchFilter && (
        <div className="border-b border-border p-3">
          <div className="relative max-w-sm">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              type="search"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(1);
              }}
              placeholder={t("search")}
              className="pl-9"
            />
          </div>
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-border bg-surface-subtle text-xs uppercase text-muted-foreground">
            <tr>
              {columns.map((col) => (
                <th key={col.key} className="px-4 py-2 font-medium">
                  {col.sortValue ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => {
                        if (sortKey === col.key) {
                          setSortAsc((v) => !v);
                        } else {
                          setSortKey(col.key);
                          setSortAsc(true);
                        }
                      }}
                      className="-mx-2 px-2 text-xs font-medium uppercase text-muted-foreground hover:text-foreground"
                    >
                      <span>{col.header}</span>
                      <ArrowUpDown className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                  ) : (
                    <span className="inline-flex min-h-[44px] items-center">
                      {col.header}
                    </span>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {pageRows.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="p-4">
                  <EmptyState
                    title={t("noData")}
                    className="border-0 bg-transparent py-6"
                  />
                </td>
              </tr>
            ) : (
              pageRows.map((row) => (
                <tr
                  key={rowKey(row)}
                  className="transition-colors duration-150 hover:bg-surface-subtle/70"
                >
                  {columns.map((col) => (
                    <td key={col.key} className="px-4 py-3 align-middle text-foreground">
                      {col.render(row)}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {totalPages > 1 && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-3 text-xs text-muted-foreground">
          <span>{t("pageOf", { page: safePage, total: totalPages })}</span>
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={safePage <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              {t("previous")}
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={safePage >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              {t("next")}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
