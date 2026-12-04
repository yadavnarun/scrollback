/** /vaults/:id — one vault: what it's for (its context), its people and their roles, invite links, leave / delete. */
import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, LogOut, PencilLine, Trash2, UserMinus, UserPlus } from "lucide-react";
import {
  Aside, Chip, confirmDialog, Dots, ErrorState, IconButton, isNotFound, NotFound, promptDialog, SectionLabel, Sheet, SheetHeading, toast, TopBar, useApi,
} from "@/components/kit";
import { ShareLink } from "@/components/ShareLink";
import { Avatar, AvatarStack, useMe, useVault, VaultDot } from "@/components/vaults";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { errorText } from "@/lib/query";
import { setScope, vaultScope } from "@/lib/scope";
import { timeAgo } from "@/lib/util";
import {
  atLeast, expiresIn, joinUrl, membersApi, ROLE_BLURB, ROLE_LABEL, vaultName, vaultsApi, type Invite, type VaultDetail, type VaultRole,
} from "@/lib/vaults";

const ROLES: VaultRole[] = ["editor", "viewer", "owner"];

export default function VaultPage() {
  const id = Number(useParams().id);
  const [params] = useSearchParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const me = useMe();
  const q = useVault(id);
  const v = q.data;
  const myId = me.data?.user.id;

  if (isNotFound(q.error) || !Number.isInteger(id) || id <= 0) {
    return <><TopBar back /><NotFound title="This vault is gone">It may have been deleted, or you're no longer a member.</NotFound></>;
  }
  if (!v) {
    return <><TopBar back />{q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : <VaultSkeleton />}</>;
  }

  const personal = v.kind === "personal";
  const owner = atLeast(v.role, "owner");
  const editor = atLeast(v.role, "editor");
  const owners = v.members.filter((m) => m.role === "owner").length;
  const set = (d: VaultDetail) => { qc.setQueryData(["vault", id], d); qc.invalidateQueries({ queryKey: ["me"] }); };
  const open = () => { setScope(personal ? "personal" : vaultScope(v.id)); nav("/"); };

  async function rename() {
    const name = await promptDialog({ title: "Rename vault", label: "Vault name", value: v!.name, confirm: "Rename" });
    if (!name || name === v!.name) return;
    try { set(await vaultsApi.patch(id, { name })); toast("Renamed"); } catch (e) { toast(errorText(e) ?? "Couldn't rename it"); }
  }
  async function leave() {
    if (!await confirmDialog({ title: `Leave ${v!.name}?`, body: "Its saves disappear from your library (unless they're also in another of your vaults). Someone will need to invite you again to come back.", confirm: "Leave", danger: true })) return;
    try {
      await vaultsApi.removeMember(id, myId!);
      setScope("all");
      qc.removeQueries({ queryKey: ["vault", id] });
      await qc.invalidateQueries();
      toast(`You left ${v!.name}`);
      nav("/settings/vaults", { replace: true });
    } catch (e) { toast(errorText(e) ?? "Couldn't leave"); }
  }
  async function remove() {
    if (!await confirmDialog({
      title: `Delete ${v!.name} for everyone?`, confirm: "Delete vault", danger: true,
      body: `Its ${v!.item_count ?? 0} saves leave it. A save that's in no other vault is deleted for good, with its key points and notes. Everyone in it loses access.`,
    })) return;
    try {
      await vaultsApi.remove(id);
      setScope("all");
      qc.removeQueries({ queryKey: ["vault", id] });
      await qc.invalidateQueries();
      toast("Vault deleted");
      nav("/settings/vaults", { replace: true });
    } catch (e) { toast(errorText(e) ?? "Couldn't delete it"); }
  }

  return (
    <>
      <TopBar back>{editor && !personal && <IconButton label="Rename vault" onClick={rename}><PencilLine /></IconButton>}</TopBar>
      <header className="pt-2">
        <div className="flex items-center gap-3">
          <span className="grid size-12 flex-none place-items-center rounded-2xl bg-muted"><VaultDot vault={v} className="size-4" /></span>
          <AvatarStack members={v.members} max={5} size="md" className="ml-auto" />
        </div>
        <h1 className="mt-4 font-display text-title font-semibold text-balance">{vaultName(v)}</h1>
        <Dots className="mt-1.5">
          <span className="tabular">{v.item_count ?? 0} {(v.item_count ?? 0) === 1 ? "save" : "saves"}</span>
          {!personal && <span className="tabular">{v.members.length} {v.members.length === 1 ? "person" : "people"}</span>}
          {v.role && !personal && <span>You're {v.role === "owner" ? "an owner" : v.role === "editor" ? "an editor" : "a viewer"}</span>}
        </Dots>
        <div className="mt-5 flex flex-wrap gap-2">
          <Button variant={owner && !personal ? "secondary" : "default"} onClick={open}>Open in your library<ArrowRight /></Button>
        </div>
      </header>

      {personal ? (
        <Aside className="mt-9">Only you can see your personal vault. It can't be shared — make a shared vault for things you keep with other people.</Aside>
      ) : <>
        <Context v={v} editable={editor} onSaved={set} />
        <People v={v} myId={myId} owner={owner} owners={owners} onChange={set} />
        {owner && <Invites v={v} highlight={params.get("created") === "1"} />}

        <SectionLabel>{owner ? "Leave or delete" : "Leave"}</SectionLabel>
        <div className="flex flex-col items-start gap-1">
          {(!owner || owners > 1)
            ? <Button variant="ghost" className="-ml-3 text-destructive hover:text-destructive" onClick={leave}><LogOut />Leave this vault</Button>
            : <p className="text-sm text-muted-foreground text-pretty">You're its only owner. To leave, make someone else an owner first — or delete it.</p>}
          {owner && <Button variant="ghost" className="-ml-3 text-destructive hover:text-destructive" onClick={remove}><Trash2 />Delete for everyone</Button>}
        </div>
      </>}
    </>
  );
}

/* ------------------------------------------------------------------------------------------------ context */

function Context({ v, editable, onSaved }: { v: VaultDetail; editable: boolean; onSaved: (d: VaultDetail) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true);
    try { onSaved(await vaultsApi.patch(v.id, { context: draft ?? "" })); setDraft(null); toast("Saved — new summaries and answers will use it"); }
    catch (e) { toast(errorText(e) ?? "Couldn't save it"); } finally { setBusy(false); }
  }
  return (
    <section aria-labelledby="ctx-h">
      <SectionLabel><span id="ctx-h">What is this vault for?</span></SectionLabel>
      <p id="ctx-help" className="-mt-1 mb-3 text-sm text-muted-foreground text-pretty">
        Scrollback reads this when it writes topic summaries and weekly digests here, and when it answers questions asked in this vault.
      </p>
      {draft !== null ? (
        <>
          <label htmlFor="ctx" className="sr-only">What is this vault for?</label>
          <Textarea id="ctx" autoFocus rows={4} value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={4000} aria-describedby="ctx-help"
            className="font-serif text-[16px] leading-6" placeholder="What you're working on together, and what matters" />
          <div className="mt-3 flex gap-2">
            <Button size="sm" disabled={busy} onClick={save}>Save</Button>
            <Button size="sm" variant="ghost" onClick={() => setDraft(null)}>Cancel</Button>
          </div>
        </>
      ) : v.context ? (
        <div>
          <p className="font-serif text-reading text-foreground text-pretty">“{v.context}”</p>
          {editable && <Button size="sm" variant="ghost" className="mt-2 -ml-3" onClick={() => setDraft(v.context ?? "")}><PencilLine />Edit</Button>}
        </div>
      ) : editable ? (
        <button type="button" onClick={() => setDraft("")}
          className="flex min-h-[56px] w-full items-center gap-3 rounded-2xl border border-dashed border-input px-4 text-left press hover:bg-muted/40">
          <PencilLine className="size-[18px] flex-none text-muted-foreground" />
          <span><span className="block text-[15px] font-semibold">Add a line about it</span>
            <span className="block text-meta text-muted-foreground">“Our B2B startup — pricing, hiring, distribution”</span></span>
        </button>
      ) : <p className="text-sm text-muted-foreground">No context yet.</p>}
    </section>
  );
}

/* ------------------------------------------------------------------------------------------------ people */

function People({ v, myId, owner, owners, onChange }: { v: VaultDetail; myId?: number; owner: boolean; owners: number; onChange: (d: VaultDetail) => void }) {
  const [adding, setAdding] = useState(false);
  async function role(userId: number, r: VaultRole, name: string) {
    try { onChange(await vaultsApi.setRole(v.id, userId, r)); toast(`${name} is now ${r === "owner" ? "an owner" : r === "editor" ? "an editor" : "a viewer"}`); }
    catch (e) { toast(errorText(e) ?? "Couldn't change it"); }
  }
  async function remove(userId: number, name: string) {
    if (!await confirmDialog({ title: `Remove ${name}?`, body: `${name} loses access to ${v.name}. Saves they added stay in the vault.`, confirm: "Remove", danger: true })) return;
    try { await vaultsApi.removeMember(v.id, userId); onChange(await vaultsApi.get(v.id)); toast(`${name} removed`); }
    catch (e) { toast(errorText(e) ?? "Couldn't remove them"); }
  }
  return (
    <section aria-labelledby="people-h">
      <SectionLabel count={v.members.length}><span id="people-h">People</span></SectionLabel>
      <ul className="-mx-(--gutter)">
        {v.members.map((m) => {
          const me = m.user_id === myId;
          const lastOwner = m.role === "owner" && owners <= 1;
          return (
            <li key={m.user_id} className="relative flex min-h-16 items-center gap-3.5 px-(--gutter) py-2.5 [&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) [&+&]:before:left-[calc(var(--gutter)+46px)] [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']">
              <Avatar name={m.name} id={m.user_id} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[15.5px] font-semibold">{m.name}{me && <span className="font-normal text-muted-foreground"> (you)</span>}</span>
                <span className="block truncate text-meta text-muted-foreground">joined {timeAgo(m.joined_at)}</span>
              </span>
              {owner && !(me && lastOwner) ? (
                <select aria-label={`Role for ${m.name}`} value={m.role} onChange={(e) => role(m.user_id, e.target.value as VaultRole, m.name)}
                  disabled={lastOwner}
                  title={lastOwner ? "A vault needs at least one owner" : undefined}
                  className="h-9 flex-none cursor-pointer rounded-full border-0 bg-muted pr-8 pl-3 text-sm font-semibold text-foreground outline-none focus-visible:ring-[3px] focus-visible:ring-ring disabled:cursor-default disabled:opacity-60">
                  {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                </select>
              ) : <span className="flex-none text-sm font-semibold text-muted-foreground">{ROLE_LABEL[m.role]}</span>}
              {owner && !me && <IconButton label={`Remove ${m.name}`} className="-mr-2 [&_svg]:size-[18px]" onClick={() => remove(m.user_id, m.name)}><UserMinus /></IconButton>}
            </li>
          );
        })}
      </ul>
      <dl className="mt-3 grid gap-1 text-meta text-muted-foreground sm:grid-cols-3 sm:gap-3">
        {(["owner", "editor", "viewer"] as const).map((r) => <div key={r}><dt className="inline font-semibold text-foreground/80">{ROLE_LABEL[r]}: </dt><dd className="inline">{ROLE_BLURB[r]}</dd></div>)}
      </dl>
      {owner && <Button size="sm" variant="ghost" className="mt-3 -ml-3" onClick={() => setAdding(true)}><UserPlus />Add someone already here</Button>}
      {adding && <AddExisting v={v} onClose={() => setAdding(false)} onAdded={(d) => { onChange(d); setAdding(false); }} />}
    </section>
  );
}

function AddExisting({ v, onClose, onAdded }: { v: VaultDetail; onClose: () => void; onAdded: (d: VaultDetail) => void }) {
  const users = useApi(["users"], () => membersApi.users());
  const [role, setRole] = useState<VaultRole>("editor");
  const inVault = new Set(v.members.map((m) => m.user_id));
  const others = (users.data ?? []).filter((u) => !inVault.has(u.id));
  async function add(uid: number, name: string) {
    try { onAdded(await vaultsApi.addMember(v.id, uid, role)); toast(`${name} added as ${ROLE_LABEL[role].toLowerCase()}`); }
    catch (e) { toast(errorText(e) ?? "Couldn't add them"); }
  }
  return (
    <Sheet onClose={onClose} label={`Add to ${v.name}`}>
      <SheetHeading>Add to {v.name}</SheetHeading>
      <div className="mb-3 flex gap-2" role="group" aria-label="Their role">
        {ROLES.map((r) => <Chip key={r} size="sm" pressed={role === r} onClick={() => setRole(r)}>{ROLE_LABEL[r]}</Chip>)}
      </div>
      {users.isPending ? <Skeleton className="h-12 w-full" /> : others.length === 0 ? (
        <p className="py-3 text-muted-foreground">Everyone on this Scrollback is already in it. Invite someone new with a link instead.</p>
      ) : others.map((u) => (
        <button key={u.id} type="button" onClick={() => add(u.id, u.name)} className="flex min-h-[56px] w-full items-center gap-3.5 border-border text-left press [&+&]:border-t">
          <Avatar name={u.name} id={u.id} /><span className="min-w-0 flex-1 truncate text-[15.5px] font-semibold">{u.name}</span><UserPlus className="size-[18px] text-muted-foreground" />
        </button>
      ))}
    </Sheet>
  );
}

/* ------------------------------------------------------------------------------------------------ invites */

function Invites({ v, highlight }: { v: VaultDetail; highlight: boolean }) {
  const qc = useQueryClient();
  const invites = useApi(["invites"], () => membersApi.invites());
  const [role, setRole] = useState<VaultRole>("editor");
  const [name, setName] = useState("");
  const [made, setMade] = useState<Invite | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setMade(null); }, [role]);
  const pending = (invites.data ?? []).filter((i) => i.vault_id === v.id && i.status === "active");
  async function create() {
    setBusy(true);
    try {
      const inv = await membersApi.invite({ vault_id: v.id, role, name: name.trim() || null });
      setMade(inv); setName("");
      qc.invalidateQueries({ queryKey: ["invites"] });
    } catch (e) { toast(errorText(e) ?? "Couldn't make a link"); } finally { setBusy(false); }
  }
  async function revoke(i: Invite) {
    try { await membersApi.revokeInvite(i.id); qc.invalidateQueries({ queryKey: ["invites"] }); if (made?.id === i.id) setMade(null); toast("Link turned off"); }
    catch (e) { toast(errorText(e) ?? "Couldn't turn it off"); }
  }
  return (
    <section aria-labelledby="invite-h">
      <SectionLabel><span id="invite-h">Invite someone</span></SectionLabel>
      <p className="-mt-1 mb-3 text-sm text-muted-foreground text-pretty">A link that works once. They choose their name, and they're in — on their own account, with their own notes and Recall.</p>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Invite as">
        {ROLES.map((r) => <Chip key={r} size="sm" pressed={role === r} onClick={() => setRole(r)}>{ROLE_LABEL[r]}</Chip>)}
      </div>
      <p className="mt-2 text-meta text-muted-foreground">{ROLE_BLURB[role]}.</p>
      {made?.path ? (
        <div className="mt-4 animate-rise">
          <ShareLink url={joinUrl(made.path)} label="Invite link" shareText={`Join ${v.name} on Scrollback`}
            note={`Works once, ${expiresIn(made.expires_at)}. Anyone with it can join as ${ROLE_LABEL[role].toLowerCase()}.`} />
          <Button size="sm" variant="ghost" className="mt-2 -ml-3" onClick={() => setMade(null)}>Make another</Button>
        </div>
      ) : (
        <div className="mt-4 flex flex-col gap-2 sm:flex-row">
          <label htmlFor="inv-name" className="sr-only">Their name (optional)</label>
          <Input id="inv-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="Their name (optional)" className="sm:flex-1" />
          <Button className="h-12" disabled={busy} onClick={create} autoFocus={highlight}><UserPlus />Create invite link</Button>
        </div>
      )}
      {pending.length > 0 && (
        <ul className="mt-5 border-t border-border">
          {pending.map((i) => (
            <li key={i.id} className="flex min-h-14 items-center gap-3 border-b border-border py-2">
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[15px] font-semibold">{i.name || "Anyone with the link"}</span>
                <span className="block text-meta text-muted-foreground">{ROLE_LABEL[i.role ?? "viewer"]} · expires {expiresIn(i.expires_at)}</span>
              </span>
              <Button size="sm" variant="ghost" onClick={() => revoke(i)}>Turn off</Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function VaultSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading" className="pt-2">
      <Skeleton className="size-12 rounded-2xl" /><Skeleton className="mt-4 h-7 w-1/2" /><Skeleton className="mt-2 h-3.5 w-1/3" />
      <Skeleton className="mt-10 h-4 w-40" /><Skeleton className="mt-3 h-4 w-4/5" /><Skeleton className="mt-2 h-4 w-3/5" />
    </div>
  );
}
