/** Settings › Members (instance owner): everyone on this Scrollback, their devices/tokens/vaults, invite links. */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { LogOut, UserPlus } from "lucide-react";
import { confirmDialog, Empty, ErrorState, NotFound, SectionLabel, toast, TopBar, useApi } from "@/components/kit";
import { ShareLink } from "@/components/ShareLink";
import { Avatar, useMe } from "@/components/vaults";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { errorText } from "@/lib/query";
import { timeAgo } from "@/lib/util";
import { expiresIn, joinUrl, membersApi, ROLE_LABEL, type AdminUser, type Invite } from "@/lib/vaults";
import { Badge } from "./rows";

const ITEM = "flex min-h-16 items-center gap-3.5 border-b border-border py-2.5";
const STATUS: Record<Invite["status"], { tone: "ok" | "idle" | "bad"; label: string }> = {
  active: { tone: "ok", label: "Waiting" }, used: { tone: "idle", label: "Used" }, expired: { tone: "idle", label: "Expired" }, revoked: { tone: "bad", label: "Turned off" },
};

export default function MembersSettings() {
  const me = useMe();
  if (me.data && me.data.user.role !== "owner") {
    return <><TopBar back title="Members" /><NotFound title="Only the owner manages members">Vault owners invite people from the vault's own page.</NotFound></>;
  }
  return (
    <>
      <TopBar back title="Members" />
      <p className="mt-2 max-w-[52ch] text-[15px] text-muted-foreground text-pretty">
        Everyone with an account here. Each person has their own library, notes and Recall; they only see the vaults they're in — and so do you.
      </p>
      <Users myId={me.data?.user.id} />
      <ServerInvite />
      <InviteList />
    </>
  );
}

function Users({ myId }: { myId?: number }) {
  const qc = useQueryClient();
  const u = useApi(["admin-users"], () => membersApi.adminUsers());
  async function disable(x: AdminUser, on: boolean) {
    if (on && !await confirmDialog({ title: `Turn off ${x.name}'s account?`, body: "They're signed out everywhere and their tokens stop working. Their saves stay where they are. You can turn it back on.", confirm: "Turn off", danger: true })) return;
    try { await membersApi.adminPatch(x.id, { disabled: on }); qc.invalidateQueries({ queryKey: ["admin-users"] }); toast(on ? `${x.name} is turned off` : `${x.name} can sign in again`); }
    catch (e) { toast(errorText(e) ?? "Couldn't change it"); }
  }
  async function signOut(x: AdminUser) {
    if (!await confirmDialog({ title: `Sign ${x.name} out everywhere?`, body: "Every device and access token they have stops working. They'll need a new sign-in link.", confirm: "Sign out", danger: true })) return;
    try { await membersApi.adminSignOut(x.id); qc.invalidateQueries({ queryKey: ["admin-users"] }); toast(`${x.name} is signed out everywhere`); }
    catch (e) { toast(errorText(e) ?? "Couldn't sign them out"); }
  }
  return (
    <section aria-labelledby="users-h">
      <SectionLabel count={u.data?.length}><span id="users-h">People</span></SectionLabel>
      {u.isPending ? <Skeleton className="h-16 w-full" /> : u.error && !u.data ? <ErrorState error={u.error} onRetry={() => u.refetch()} className="py-6" /> : (
        <ul className="border-t border-border">
          {u.data!.map((x) => (
            <li key={x.id} className={ITEM}>
              <Avatar name={x.name} id={x.id} className={x.disabled ? "opacity-50" : undefined} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[15.5px] font-semibold">{x.name}{x.id === myId && <span className="font-normal text-muted-foreground"> (you)</span>}</span>
                <span className="block truncate text-meta text-muted-foreground">
                  {x.role === "owner" ? "Owner" : x.disabled ? "Turned off" : "Member"} · {x.vaults} vault{x.vaults === 1 ? "" : "s"} · {x.sessions} device{x.sessions === 1 ? "" : "s"} · {x.tokens} token{x.tokens === 1 ? "" : "s"}
                </span>
              </span>
              {x.role !== "owner" && <>
                {!x.disabled && (x.sessions > 0 || x.tokens > 0) && <Button size="icon-sm" variant="ghost" aria-label={`Sign ${x.name} out everywhere`} onClick={() => signOut(x)}><LogOut /></Button>}
                {/* a text action, not a switch: a list of coral switches would shout (one coral per screen) */}
                <Button size="sm" variant="ghost" className={x.disabled ? undefined : "text-destructive hover:text-destructive"}
                  aria-label={x.disabled ? `Turn ${x.name}'s account back on` : `Turn off ${x.name}'s account`} onClick={() => disable(x, !x.disabled)}>
                  {x.disabled ? "Turn on" : "Turn off"}
                </Button>
              </>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function ServerInvite() {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [made, setMade] = useState<Invite | null>(null);
  const [busy, setBusy] = useState(false);
  async function create() {
    setBusy(true);
    try { setMade(await membersApi.invite({ name: name.trim() || null })); setName(""); qc.invalidateQueries({ queryKey: ["invites"] }); }
    catch (e) { toast(errorText(e) ?? "Couldn't make a link"); } finally { setBusy(false); }
  }
  return (
    <section aria-labelledby="sinv-h">
      <SectionLabel><span id="sinv-h">Invite someone to this Scrollback</span></SectionLabel>
      <p className="-mt-1 mb-3 text-sm text-muted-foreground text-pretty">They get an account and a personal vault — nothing else until someone adds them to a vault. To invite straight into a vault, use that vault's page.</p>
      {made?.path ? (
        <div className="animate-rise">
          <ShareLink url={joinUrl(made.path)} label="Invite link" shareText="Join me on Scrollback" note={`Works once, ${expiresIn(made.expires_at)}.`} />
          <Button size="sm" variant="ghost" className="mt-2 -ml-3" onClick={() => setMade(null)}>Make another</Button>
        </div>
      ) : (
        <div className="flex flex-col gap-2 sm:flex-row">
          <label htmlFor="sinv-name" className="sr-only">Their name (optional)</label>
          <Input id="sinv-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="Their name (optional)" className="sm:flex-1" />
          <Button className="h-12" disabled={busy} onClick={create}><UserPlus />Create invite link</Button>
        </div>
      )}
    </section>
  );
}

function InviteList() {
  const qc = useQueryClient();
  const inv = useApi(["invites"], () => membersApi.invites());
  async function revoke(i: Invite) {
    try { await membersApi.revokeInvite(i.id); qc.invalidateQueries({ queryKey: ["invites"] }); toast("Link turned off"); }
    catch (e) { toast(errorText(e) ?? "Couldn't turn it off"); }
  }
  const list = inv.data ?? [];
  return (
    <section aria-labelledby="invl-h">
      <SectionLabel count={list.length || undefined}><span id="invl-h">Invite links</span></SectionLabel>
      {inv.isPending ? <Skeleton className="h-14 w-full" /> : inv.error && !inv.data ? <ErrorState error={inv.error} onRetry={() => inv.refetch()} className="py-6" />
        : !list.length ? <Empty title="No invites yet" className="py-8"><p>Links you make show up here until they're used or expire.</p></Empty> : (
        <ul className="border-t border-border">
          {list.map((i) => {
            const st = STATUS[i.status];
            return (
              <li key={i.id} className={ITEM}>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[15px] font-semibold">{i.name || "Anyone with the link"}{i.vault_name && <span className="font-normal text-muted-foreground"> → {i.vault_name}</span>}</span>
                  <span className="block truncate text-meta text-muted-foreground">
                    {i.vault_name ? ROLE_LABEL[i.role ?? "viewer"] : "Server invite"} · made {timeAgo(i.created_at)}{i.status === "active" ? ` · expires ${expiresIn(i.expires_at)}` : ""}
                  </span>
                </span>
                <Badge tone={st.tone}>{st.label}</Badge>
                {i.status === "active" && <Button size="sm" variant="ghost" onClick={() => revoke(i)}>Turn off</Button>}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
