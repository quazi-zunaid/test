"use client";
import { useRouter } from "next/navigation";
import type { S, User } from "../lib/contracts";
import { useQueryClient } from "@tanstack/react-query";
import { ChevronsUpDown } from "lucide-react";
export default function ClientSwitcher({
  user,
  id,
  items,
}: {
  user: User;
  id: string;
  items: S["Client"][];
}) {
  const router = useRouter(),
    cache = useQueryClient();
  if (!id || user.memberships.length < 2) return null;
  return (
    <>
      <ChevronsUpDown />
      <select
        aria-label="Workspace"
        value={id}
        onChange={(e) => {
          cache.clear();
          router.push(
            "/app/" + encodeURIComponent(e.target.value) + "/dashboard",
          );
        }}
      >
        {user.memberships.map((m) => (
          <option value={m.clientId} key={m.clientId}>
            {items.find((c) => c.id === m.clientId)?.name || m.clientId}
          </option>
        ))}
      </select>
    </>
  );
}
