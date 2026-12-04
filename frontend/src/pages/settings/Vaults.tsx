/** Settings › Vaults: your libraries (personal first) and making a new shared one. */
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { Aside, ErrorState, List, SectionLabel, toast, TopBar } from "@/components/kit";
import { useMe, VaultDot, vaultCounts } from "@/components/vaults";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { errorText } from "@/lib/query";
import { ROLE_LABEL, vaultName, vaultsApi } from "@/lib/vaults";
import { ROW, RowEnd } from "../browse/parts";
import { Link } from "react-router-dom";

export default function VaultsSettings() {
  const me = useMe();
  const [params] = useSearchParams();
  const [creating, setCreating] = useState(params.get("new") === "1");
  const vaults = me.data?.vaults;
  return (
    <>
      <TopBar back title="Vaults" />
      <p className="mt-2 max-w-[52ch] font-serif text-reading text-muted-foreground text-pretty">
        A vault is a library you keep with other people. What's in it — summaries, topics, search and Ask — is shared.
        Your notes, stars and Recall stay yours.
      </p>

      {!vaults ? (me.error ? <ErrorState error={me.error} onRetry={() => me.refetch()} /> : (
        <div className="mt-9 space-y-5" aria-busy="true" aria-label="Loading">
          {[0, 1].map((i) => <div key={i} className="flex gap-3.5"><Skeleton className="size-10 rounded-[12px]" /><div className="flex-1"><Skeleton className="h-4 w-2/5" /><Skeleton className="mt-2 h-3 w-1/3" /></div></div>)}
        </div>
      )) : (
        <>
          <SectionLabel count={vaults.length}>Your vaults</SectionLabel>
          <List>
            {vaults.map((v) => (
              <Link key={v.id} to={`/vaults/${v.id}`} className={ROW}>
                <span className="grid size-10 flex-none place-items-center rounded-[12px] bg-muted"><VaultDot vault={v} className="size-3.5" /></span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-display text-[17px] leading-[22px] font-semibold tracking-[-0.012em]">{vaultName(v)}</span>
                  <span className="block truncate text-meta text-muted-foreground">{vaultCounts(v)}{v.kind === "shared" && v.role ? ` · ${ROLE_LABEL[v.role]}` : ""}</span>
                </span>
                <RowEnd />
              </Link>
            ))}
          </List>
          {creating ? <NewVault onCancel={() => setCreating(false)} /> : (
            <Button variant="secondary" className="mt-5" onClick={() => setCreating(true)}><Plus />New shared vault</Button>
          )}
        </>
      )}
    </>
  );
}

function NewVault({ onCancel }: { onCancel: () => void }) {
  const [name, setName] = useState("");
  const [context, setContext] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const qc = useQueryClient();
  const nav = useNavigate();
  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) { setError("Give it a name"); return; }
    setBusy(true); setError(null);
    try {
      const v = await vaultsApi.create(name.trim(), context.trim() || null);
      qc.setQueryData(["vault", v.id], v);
      await qc.invalidateQueries({ queryKey: ["me"] });
      toast(`${v.name} is ready — invite people next`);
      nav(`/vaults/${v.id}?created=1`, { replace: true });
    } catch (err) { setError(errorText(err) ?? "Couldn't make it"); setBusy(false); }
  }
  return (
    <form onSubmit={create} className="mt-9 animate-rise" aria-labelledby="new-vault-h">
      <h2 id="new-vault-h" className="font-display text-heading font-semibold">New shared vault</h2>
      <label htmlFor="vault-name" className="mt-4 mb-2 block text-sm font-semibold">Name</label>
      <Input id="vault-name" autoFocus value={name} onChange={(e) => { setName(e.target.value); setError(null); }} maxLength={80}
        placeholder="Startup crew, Family, Thesis…" aria-invalid={!!error || undefined} aria-describedby={error ? "vault-err" : undefined} />
      <label htmlFor="vault-context" className="mt-5 mb-1 block text-sm font-semibold">What is this vault for? <span className="font-normal text-muted-foreground">(optional)</span></label>
      <p id="vault-context-help" className="mb-2 text-meta text-muted-foreground text-pretty">A sentence or two. It steers the summaries and answers for everything in this vault — e.g. “We're building a B2B analytics startup; keep an eye on pricing and hiring.”</p>
      <Textarea id="vault-context" rows={3} value={context} onChange={(e) => setContext(e.target.value)} maxLength={4000} aria-describedby="vault-context-help"
        className="font-serif text-[16px] leading-6" placeholder="What you're working on together, and what matters" />
      {error && <p id="vault-err" role="alert" className="mt-2 text-sm font-medium text-destructive">{error}</p>}
      <Aside className="mt-5">You'll be its owner. Next you can invite people with a link and choose whether they can add saves or only read.</Aside>
      <div className="mt-5 flex gap-2">
        <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
        <Button disabled={busy || !name.trim()}>{busy ? "Making it…" : "Create vault"}</Button>
      </div>
    </form>
  );
}
