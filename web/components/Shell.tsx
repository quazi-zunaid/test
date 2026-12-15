"use client";
import { createContext, useContext, useState, type ReactNode } from "react";
import ClientSwitcher from "./ClientSwitcher";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import {
  LayoutDashboard,
  Building2,
  Plug,
  Settings2,
  History,
  CalendarDays,
  ChartNoAxesCombined,
  Boxes,
  ClipboardList,
  Sparkles,
  ChevronRight,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  X,
  ShieldCheck,
  type LucideIcon,
} from "lucide-react";
import { api, endpoint, useApi, readable } from "../lib/api";
import type { User, S } from "../lib/contracts";
import { Brand, useToast } from "./ui";
type Item = [string, string, LucideIcon];
const adminNav: Item[] = [
  ["dashboard", "Overview", LayoutDashboard],
  ["clients", "Clients", Building2],
  ["integrations", "Integrations", Plug],
  ["runs", "Analysis Runs", History],
  ["settings", "Platform Settings", Settings2],
];
const clientNav: Item[] = [
  ["dashboard", "Overview", LayoutDashboard],
  ["events", "Upcoming Events", CalendarDays],
  ["forecasts", "Demand Forecasts", ChartNoAxesCombined],
  ["inventory", "Inventory Intelligence", Boxes],
  ["recommendations", "Recommendations", ClipboardList],
  ["runs", "Analysis History", History],
  ["assistant", "AI Assistant", Sparkles],
  ["integrations", "Integrations", Plug],
  ["settings", "Settings", Settings2],
];
type Workspace = {
  id: string;
  base: string;
  url: string;
  fixture: boolean;
  user: User;
};
const Scope = createContext<Workspace | null>(null);
export function useSpace() {
  return useContext(Scope)!;
}
export function Shell({
  user,
  id = "",
  fixture,
  children,
}: {
  user: User;
  id?: string;
  fixture: boolean;
  children: ReactNode;
}) {
  const path = usePathname(),
    [small, compact] = useState(false),
    [mobile, open] = useState(false);
  const toast = useToast(),
    cache = useQueryClient();
  const base = id ? "/app/" + encodeURIComponent(id) : "/admin";
  const clients = useApi<S["Page_Client_"]>("/clients", !!id);
  const company = clients.data?.items.find((c) => c.id === id);
  const nav = id ? clientNav : adminNav;
  const page = path.slice(base.length + 1).split("/")[0];
  const label = nav.find(([k]) => page === k)?.[1] || "Onboarding";
  const title = id ? company?.name || id : "Platform Admin";
  async function logout() {
    try {
      await api("/auth/logout", "POST", {});
      cache.clear();
      location.replace(id ? "/login" : "/admin/login");
    } catch (e) {
      toast(readable(e));
    }
  }
  return (
    <Scope.Provider value={{ user, id, base, url: endpoint(id), fixture }}>
      <div
        className={
          "frame " + (small ? "compact " : "") + (mobile ? "expanded" : "")
        }
        onKeyDown={(e) => {
          if (e.key === "Escape") open(false);
        }}
      >
        {mobile && (
          <button
            className="veil"
            aria-label="Dismiss menu"
            onClick={() => open(false)}
          />
        )}
        <aside className="sidebar">
          <div className="between">
            <Brand />
            <button
              className="mobile icon"
              aria-label="Close menu"
              onClick={() => open(false)}
            >
              <X />
            </button>
          </div>
          <div className="workspace">
            <i className="tile">{id ? <Building2 /> : <ShieldCheck />}</i>
            <div>
              <strong>{title}</strong>
              <span>{id ? "Client workspace" : "Admin console"}</span>
            </div>
            <ClientSwitcher
              user={user}
              id={id}
              items={clients.data?.items || []}
            />
          </div>
          <nav>
            {nav.map(([route, text, Icon], i) => (
              <div key={route}>
                {(i === 0 || i === nav.length - (id ? 2 : 1)) && (
                  <div className="nav-title">
                    {i === 0
                      ? id
                        ? "Intelligence"
                        : "Management"
                      : "Configuration"}
                  </div>
                )}
                <Link
                  href={base + "/" + route}
                  title={text}
                  aria-current={page === route ? "page" : undefined}
                  onClick={() => open(false)}
                >
                  <Icon />
                  <span>{text}</span>
                </Link>
              </div>
            ))}
          </nav>
          <div className="side-foot">
            <button className="icon" title="Sign out" onClick={logout}>
              <LogOut />
              <span>Sign out</span>
            </button>
          </div>
        </aside>
        <div className="body">
          <header>
            <div className="row">
              <button
                className="mobile icon"
                aria-label="Open menu"
                onClick={() => open(true)}
              >
                <Menu />
              </button>
              <button
                className="desktop icon"
                aria-label="Toggle sidebar"
                onClick={() => compact(!small)}
              >
                {small ? <PanelLeftOpen /> : <PanelLeftClose />}
              </button>
              <span className="crumb">
                {id ? "Workspace" : "Platform"} <ChevronRight />
              </span>
              <Link href={base + "/" + page}>{label}</Link>
            </div>
            <div className="row">
              {fixture && <span className="fixture">Dev fixtures</span>}
              <div className="profile">
                <b>{user.email.slice(0, 2).toUpperCase()}</b>
                <span>
                  {user.email}
                  <small>{id ? "Client admin" : "Platform admin"}</small>
                </span>
              </div>
            </div>
          </header>
          <main className="content" key={path}>
            {children}
          </main>
        </div>
      </div>
    </Scope.Provider>
  );
}
