// Only the Stage 1A additions missing from generated OpenAPI. Replace on regeneration.
import type { components } from "./types";
export type S = components["schemas"];
export type User = {
  userId: string;
  email: string;
  platformRole: "platform_admin" | null;
  memberships: { clientId: string; role: "client_admin" }[];
  mustChangePassword: boolean;
};
export type Tenant = {
  clientId: string;
  name: string;
  adapterType: string;
  status: string;
  integrationStatus: string;
  region?: string;
  timezone?: string;
  currency?: string;
  industry?: string;
  createdAt?: string;
  lastSyncAt?: string;
  lastAnalysisAt?: string;
};
export type Settings = {
  region: string;
  timezone: string;
  currency: string;
  forecastHorizonDays: number;
  analysisFrequency: string;
};
export type Adapter = {
  adapterType: string;
  displayName: string;
  available: boolean;
  reason?: string;
};
export type Descriptor = {
  adapterType: string;
  displayName: string;
  schemaVersion: number;
  fields: {
    key: string;
    label: string;
    type: string;
    secret?: boolean;
    required?: boolean;
    min?: number;
    max?: number;
    minimum?: number;
    maximum?: number;
    options?: (string | { label: string; value: string })[];
    default?: string | number | boolean;
  }[];
};
export type Integration = Partial<Omit<S["Integration"], "status">> & {
  adapterType: string;
  status: string;
  configRevision: number;
  validatedRevision: number | null;
  config: Record<string, string | number | boolean>;
  secretConfigured: Record<string, boolean>;
};
export type Validation = {
  clientId: string;
  configRevision: number;
  status: string;
  canActivate: boolean;
  checks: {
    name: string;
    status: string;
    message?: string;
    sampleCount?: number;
  }[];
};
export type Stats = {
  totalClients: number;
  activeClients: number;
  connectedIntegrations: number;
  analysisRuns: number | null;
  successfulRuns?: number;
  failedRuns?: number;
};
export function destination(user: User) {
  if (user.mustChangePassword) return "/change-password";
  if (user.platformRole === "platform_admin") return "/admin/dashboard";
  const m = user.memberships[0];
  return m
    ? "/app/" + encodeURIComponent(m.clientId) + "/dashboard"
    : "/denied";
}
