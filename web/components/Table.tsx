"use client";
import { useState, type ReactNode } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Search,
} from "lucide-react";
import { Button, Empty } from "./ui";
type Column<T> = [
  string,
  (row: T) => ReactNode,
  ((row: T) => string | number | null | undefined)?,
];
export function SearchBox({
  value,
  set,
  placeholder,
}: {
  value: string;
  set: (s: string) => void;
  placeholder: string;
}) {
  return (
    <div className="search">
      <Search />
      <input
        type="search"
        aria-label={placeholder}
        value={value}
        placeholder={placeholder}
        onChange={(e) => set(e.target.value)}
      />
    </div>
  );
}
export function Filter({
  label,
  value,
  set,
  options,
}: {
  label: string;
  value: string;
  set: (v: string) => void;
  options: string[];
}) {
  return (
    <select
      aria-label={label}
      value={value}
      onChange={(e) => set(e.target.value)}
    >
      <option value="">{label}</option>
      {Array.from(new Set(options)).map((o) => (
        <option key={o} value={o}>
          {o.replaceAll("_", " ")}
        </option>
      ))}
    </select>
  );
}
export function Table<T>({
  rows,
  columns,
  rowKey,
  size = 10,
  empty = "No matching records.",
}: {
  rows: T[];
  columns: Column<T>[];
  rowKey: (r: T) => string;
  size?: number;
  empty?: string;
}) {
  const [sort, order] = useState(-1),
    [desc, reverse] = useState(false),
    [index, set] = useState(0);
  if (!rows.length) return <Empty>{empty}</Empty>;
  const key = columns[sort]?.[2],
    sorted = key
      ? [...rows].sort(
          (a, b) =>
            String(key(a) ?? "").localeCompare(
              String(key(b) ?? ""),
              undefined,
              { numeric: true },
            ) * (desc ? -1 : 1),
        )
      : rows;
  const last = Math.ceil(rows.length / size) - 1,
    page = Math.min(index, last),
    start = page * size;
  return (
    <>
      <div
        className="table-wrap"
        tabIndex={0}
        role="region"
        aria-label="Results"
      >
        <table>
          <thead>
            <tr>
              {columns.map(([title, , fn], i) => (
                <th
                  key={title}
                  aria-sort={
                    sort === i ? (desc ? "descending" : "ascending") : undefined
                  }
                >
                  {fn ? (
                    <button
                      onClick={() => {
                        reverse(i === sort && !desc);
                        order(i);
                        set(0);
                      }}
                    >
                      {title}
                      {i === sort ? (
                        desc ? (
                          <ArrowDown />
                        ) : (
                          <ArrowUp />
                        )
                      ) : (
                        <ArrowUpDown />
                      )}
                    </button>
                  ) : (
                    title
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.slice(start, start + size).map((r) => (
              <tr key={rowKey(r)}>
                {columns.map(([title, cell]) => (
                  <td key={title}>{cell(r) ?? "—"}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {last > 0 && (
        <div className="between pt-4">
          <small>
            {start + 1}–{Math.min(start + size, rows.length)} of {rows.length}
          </small>
          <div className="row">
            <Button
              variant="outline"
              disabled={page === 0}
              onClick={() => set(page - 1)}
              aria-label="Previous page"
            >
              <ChevronLeft />
            </Button>
            <Button
              variant="outline"
              disabled={page === last}
              onClick={() => set(page + 1)}
              aria-label="Next page"
            >
              <ChevronRight />
            </Button>
          </div>
        </div>
      )}
    </>
  );
}
