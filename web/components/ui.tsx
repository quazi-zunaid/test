"use client";
import {
  createContext,
  useContext,
  useState,
  type ReactNode,
  type ComponentProps,
} from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Slot } from "@radix-ui/react-slot";
import { cva } from "class-variance-authority";
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  Layers3,
  LoaderCircle,
  PackageOpen,
  X,
  HelpCircle,
} from "lucide-react";
import { readable } from "../lib/api";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
const Notice = createContext<(s: string) => void>(() => {});
export const useToast = () => useContext(Notice);
export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: false,
            staleTime: 15000,
            refetchOnWindowFocus: false,
          },
          mutations: { retry: false, gcTime: 0 },
        },
      }),
  );
  const [msg, set] = useState("");
  function notify(s: string) {
    set(s);
    setTimeout(() => set((prev) => (prev === s ? "" : prev)), 4500);
  }
  return (
    <QueryClientProvider client={client}>
      <Notice.Provider value={notify}>
        {children}
        {msg && (
          <div className="toast" role="status">
            <CheckCircle2 />
            {msg}
            <button onClick={() => set("")} aria-label="Dismiss">
              <X />
            </button>
          </div>
        )}
      </Notice.Provider>
    </QueryClientProvider>
  );
}
const button = cva("btn", {
  variants: {
    variant: {
      primary: "primary",
      outline: "outline-btn",
      ghost: "ghost",
      danger: "danger",
    },
  },
  defaultVariants: { variant: "primary" },
});
export function Button({
  variant,
  asChild,
  busy,
  children,
  className,
  disabled,
  ...props
}: ComponentProps<"button"> & {
  asChild?: boolean;
  busy?: boolean;
  variant?: "primary" | "outline" | "ghost" | "danger";
}) {
  const Element = asChild ? Slot : "button";
  return (
    <Element
      disabled={busy || disabled}
      aria-busy={busy}
      className={button({ variant, className })}
      {...props}
    >
      {asChild ? (
        children
      ) : (
        <>
          {busy && <LoaderCircle className="animate-spin" />}
          {children}
        </>
      )}
    </Element>
  );
}
export function Brand() {
  return (
    <div className="brand">
      <span>
        <Layers3 size={23} strokeWidth={2.4} />
      </span>
      <strong>
        StockSense <b>AI</b>
      </strong>
    </div>
  );
}
export function Password({
  label,
  error,
  ...props
}: ComponentProps<"input"> & { label: string; error?: string }) {
  const [show, toggle] = useState(false);
  return (
    <label>
      {label}
      <span className="pwd">
        <input {...props} type={show ? "text" : "password"} />
        <button
          type="button"
          aria-label={show ? "Hide password" : "Show password"}
          onClick={() => toggle(!show)}
        >
          {show ? <EyeOff /> : <Eye />}
        </button>
      </span>
      {error && <small role="alert">{error}</small>}
    </label>
  );
}
export function Modal({
  open,
  close,
  title,
  children,
  drawer = false,
}: {
  open: boolean;
  close: () => void;
  title: string;
  children: ReactNode;
  drawer?: boolean;
}) {
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(v) => {
        if (!v) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="veil" />
        <Dialog.Content
          className={drawer ? "modal drawer" : "modal"}
          aria-describedby={undefined}
        >
          <div className="between">
            <Dialog.Title>{title}</Dialog.Title>
            <Dialog.Close aria-label="Close" className="icon">
              <X />
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
export function Badge({ value }: { value?: string | null }) {
  const s = value || "unavailable";
  return (
    <span className={"badge b-" + s.toLowerCase().replaceAll(" ", "-")}>
      {s.replaceAll("_", " ")}
    </span>
  );
}
export function Loading() {
  return (
    <div role="status" aria-label="Loading" className="skeleton">
      <div />
      <div />
      <div />
    </div>
  );
}
export function Issue({
  error,
  retry,
}: {
  error: unknown;
  retry?: () => void;
}) {
  return error ? (
    <div className="issue" role="alert">
      <AlertCircle />
      {readable(error)}
      {retry && <button onClick={retry}>Retry</button>}
    </div>
  ) : null;
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="empty">
      <PackageOpen />
      {children}
    </div>
  );
}
export function Head({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="between heading">
      <div>
        <h1>{title}</h1>
        {subtitle && <p>{subtitle}</p>}
      </div>
      <div className="row">{children}</div>
    </div>
  );
}
export function Panel({
  title,
  action,
  children,
  className = "",
}: {
  title?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={"panel " + className}>
      {title && (
        <div className="between panel-head">
          <h2>{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}
export function Metric({
  title,
  value,
  icon,
  tone = "indigo",
  help,
}: {
  title: string;
  value: ReactNode;
  icon: ReactNode;
  tone?: string;
  help?: string;
}) {
  return (
    <div className="metric panel">
      <div className="between">
        <span>
          {title}{" "}
          {help && (
            <button className="hint" data-tip={help} aria-label={help}>
              <HelpCircle size={14} />
            </button>
          )}
        </span>
        <i className={"tile " + tone}>{icon}</i>
      </div>
      <strong>{value ?? "Unavailable"}</strong>
    </div>
  );
}
export function Info({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl>
      {rows.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v ?? "Unavailable"}</dd>
        </div>
      ))}
    </dl>
  );
}
export const num = (n?: number | null) =>
  n == null ? "Unavailable" : n.toLocaleString("en-US");
export const money = (n?: string | null, currency = "USD") =>
  n == null
    ? "Unavailable"
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency,
        minimumFractionDigits: 0,
        maximumFractionDigits: 2,
      }).format(Number(n));
export const date = (s?: string | null) =>
  s
    ? new Date(s).toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "UTC",
      })
    : "Unavailable";
export const stamp = (s?: string | null) =>
  s
    ? date(s) + " · " + new Date(s).toISOString().slice(11, 16) + " UTC"
    : "Unavailable";
