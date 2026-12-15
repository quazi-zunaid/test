import type { Schema } from "../lib/api";

type Props = { clients: Schema["Client"][], selected: string, onChange: (id: string) => void };

export default function ClientSwitcher({ clients, selected, onChange }: Props) {
  return <label className="flex items-center gap-3 text-sm">
    Client
    <select className="rounded-lg border border-slate-300 bg-white px-4 py-3 font-medium"
      value={selected} onChange={event => onChange(event.target.value)}>
      {clients.map(client => <option key={client.id} value={client.id}>{client.name}</option>)}
    </select>
  </label>;
}
