/** Settings › Account: your name, your signed-in devices (and signing in another one), personal access tokens for
 *  the browser extension and the iOS Shortcut. */
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { KeyRound, Laptop, MonitorSmartphone, Plus, Smartphone } from "lucide-react";
import { Aside, confirmDialog, CopyField, ErrorState, Kbd, SectionLabel, toast, TopBar, useApi } from "@/components/kit";
import { ShareLink } from "@/components/ShareLink";
import { Avatar, useMe } from "@/components/vaults";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { errorText } from "@/lib/query";
import { timeAgo } from "@/lib/util";
import { expiresIn, joinUrl, maskedToken, membersApi, type ApiToken, type Invite } from "@/lib/vaults";
import { Code } from "./rows";

const LIST = "border-t border-border";
const ITEM = "flex min-h-16 items-center gap-3.5 border-b border-border py-2.5";

export default function AccountSettings() {
  const me = useMe();
  return (
    <>
      <TopBar back title="Account" />
      {!me.data ? (me.error ? <ErrorState error={me.error} onRetry={() => me.refetch()} /> : <Skeleton className="mt-6 h-12 w-full" />) : <>
        <Profile />
        <Devices />
        <Tokens />
      </>}
    </>
  );
}

/* ------------------------------------------------------------------------------------------------ name */

function Profile() {
  const me = useMe();
  const qc = useQueryClient();
  const user = me.data!.user;
  const [name, setName] = useState(user.name);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setName(user.name); }, [user.name]);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || name.trim() === user.name) return;
    setBusy(true);
    try { await membersApi.rename(name.trim()); await qc.invalidateQueries({ queryKey: ["me"] }); qc.invalidateQueries({ queryKey: ["vault"] }); toast("Name saved"); }
    catch (err) { toast(errorText(err) ?? "Couldn't save it"); } finally { setBusy(false); }
  }
  return (
    <section aria-labelledby="profile-h">
      <div className="mt-4 flex items-center gap-3.5">
        <Avatar name={user.name} id={user.id} size="lg" />
        <div className="min-w-0">
          <h2 id="profile-h" className="truncate font-display text-heading font-semibold">{user.name}</h2>
          <p className="text-meta text-muted-foreground">{user.role === "owner" ? "Owner of this Scrollback" : "Member"} · since {timeAgo(user.created_at)}</p>
        </div>
      </div>
      <form onSubmit={save} className="mt-5">
        <label htmlFor="my-name" className="mb-2 block text-sm font-semibold">Your name</label>
        <div className="flex gap-2">
          <Input id="my-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} autoComplete="name" />
          <Button variant="secondary" className="h-12" disabled={busy || !name.trim() || name.trim() === user.name}>Save</Button>
        </div>
        <p className="mt-2 text-meta text-muted-foreground">People in your shared vaults see this name.</p>
      </form>
    </section>
  );
}

/* ------------------------------------------------------------------------------------------------ devices */

function Devices() {
  const qc = useQueryClient();
  const s = useApi(["sessions"], () => membersApi.sessions());
  const [link, setLink] = useState<Invite | null>(null);
  const [busy, setBusy] = useState(false);
  async function makeLink() {
    setBusy(true);
    try { setLink(await membersApi.deviceLink()); } catch (e) { toast(errorText(e) ?? "Couldn't make a link"); } finally { setBusy(false); }
  }
  async function revoke(id: number, label: string) {
    if (!await confirmDialog({ title: `Sign out ${label}?`, body: "It'll need a new sign-in link (or the access code) to get back in.", confirm: "Sign out", danger: true })) return;
    try { await membersApi.revokeSession(id); qc.invalidateQueries({ queryKey: ["sessions"] }); toast("Signed out"); }
    catch (e) { toast(errorText(e) ?? "Couldn't sign it out"); }
  }
  const icon = (label: string | null) => /iPhone|Android|iPad/i.test(label ?? "") ? <Smartphone /> : <Laptop />;
  return (
    <section aria-labelledby="devices-h">
      <SectionLabel count={s.data?.length}><span id="devices-h">Signed-in devices</span></SectionLabel>
      {s.isPending ? <Skeleton className="h-16 w-full" /> : s.error && !s.data ? <ErrorState error={s.error} onRetry={() => s.refetch()} className="py-6" /> : (
        <ul className={LIST}>
          {(s.data ?? []).map((d) => (
            <li key={d.id} className={ITEM}>
              <span className="grid size-9 flex-none place-items-center rounded-[10px] bg-muted text-muted-foreground [&_svg]:size-[18px]">{icon(d.label)}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[15.5px] font-semibold">{d.label || "A browser"}</span>
                <span className="block text-meta text-muted-foreground">{d.current ? <b className="font-semibold text-success">This device</b> : <>Last used {timeAgo(d.last_used_at ?? d.created_at)}</>} · signed in {timeAgo(d.created_at)}</span>
              </span>
              {!d.current && <Button size="sm" variant="ghost" onClick={() => revoke(d.id, d.label || "that device")}>Sign out</Button>}
            </li>
          ))}
          {!s.data?.length && <li className="py-3 text-sm text-muted-foreground">This browser uses the access code, so it isn't listed. Devices signed in with a link show up here.</li>}
        </ul>
      )}
      <div className="mt-5">
        {link?.path ? (
          <div className="animate-rise">
            <ShareLink url={joinUrl(link.path)} label="Sign-in link" qr
              note={`Open it on the other device, or scan the code with its camera. Works once, ${expiresIn(link.expires_at)}.`} />
            <Button size="sm" variant="ghost" className="mt-2 -ml-3" onClick={() => setLink(null)}>Done</Button>
          </div>
        ) : (
          <Button variant="secondary" disabled={busy} onClick={makeLink}><MonitorSmartphone />Sign in another device</Button>
        )}
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------------------------------------ tokens */

function Tokens() {
  const qc = useQueryClient();
  const t = useApi(["tokens"], () => membersApi.tokens());
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [fresh, setFresh] = useState<(ApiToken & { token: string }) | null>(null);
  const [busy, setBusy] = useState(false);
  const origin = typeof location !== "undefined" ? location.origin : "";
  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try { const tok = await membersApi.createToken(name.trim()); setFresh(tok); setName(""); setCreating(false); qc.invalidateQueries({ queryKey: ["tokens"] }); }
    catch (err) { toast(errorText(err) ?? "Couldn't make a token"); } finally { setBusy(false); }
  }
  async function revoke(tok: ApiToken) {
    if (!await confirmDialog({ title: `Revoke “${tok.name}”?`, body: "Whatever uses it (the extension, a Shortcut) stops saving until you paste a new token in.", confirm: "Revoke", danger: true })) return;
    try { await membersApi.revokeToken(tok.id); if (fresh?.id === tok.id) setFresh(null); qc.invalidateQueries({ queryKey: ["tokens"] }); toast("Token revoked"); }
    catch (err) { toast(errorText(err) ?? "Couldn't revoke it"); }
  }
  return (
    <section aria-labelledby="tokens-h">
      <SectionLabel count={t.data?.length || undefined}><span id="tokens-h">Access tokens</span></SectionLabel>
      <p className="-mt-1 mb-3 text-sm text-muted-foreground text-pretty">For the browser extension and the iOS Shortcut: they save as you, into your vaults. One per device, so you can revoke one without the others.</p>

      {fresh && (
        <div className="mb-5 animate-rise rounded-2xl bg-muted/70 p-4" role="status">
          <p className="mb-2 text-[15px] font-semibold">Copy “{fresh.name}” now — it's shown only once.</p>
          <CopyField label="Access token" value={fresh.token} />
          <Button size="sm" variant="ghost" className="mt-2 -ml-3" onClick={() => setFresh(null)}>I've copied it</Button>
        </div>
      )}

      {t.isPending ? <Skeleton className="h-16 w-full" /> : t.error && !t.data ? <ErrorState error={t.error} onRetry={() => t.refetch()} className="py-6" /> : (
        (t.data?.length ?? 0) > 0 && (
          <ul className={LIST}>
            {t.data!.map((tok) => (
              <li key={tok.id} className={ITEM}>
                <span className="grid size-9 flex-none place-items-center rounded-[10px] bg-muted text-muted-foreground [&_svg]:size-[18px]"><KeyRound /></span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[15.5px] font-semibold">{tok.name}</span>
                  <span className="block truncate text-meta text-muted-foreground"><span className="font-mono">{maskedToken(tok.prefix)}</span> · {tok.last_used_at ? `used ${timeAgo(tok.last_used_at)}` : "never used"}</span>
                </span>
                <Button size="sm" variant="ghost" className="text-destructive hover:text-destructive" onClick={() => revoke(tok)}>Revoke</Button>
              </li>
            ))}
          </ul>
        )
      )}

      {creating ? (
        <form onSubmit={create} className="mt-4 animate-rise">
          <label htmlFor="tok-name" className="mb-2 block text-sm font-semibold">What's it for?</label>
          <div className="flex gap-2">
            <Input id="tok-name" autoFocus value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="Chrome extension, iPhone Shortcut…" />
            <Button className="h-12" disabled={busy || !name.trim()}>Create</Button>
          </div>
          <Button type="button" size="sm" variant="ghost" className="mt-2 -ml-3" onClick={() => setCreating(false)}>Cancel</Button>
        </form>
      ) : (
        <Button variant="secondary" className="mt-4" onClick={() => setCreating(true)}><Plus />New access token</Button>
      )}

      <div className="mt-8 space-y-6 text-[15px] leading-6 text-muted-foreground [&_b]:font-semibold [&_b]:text-foreground">
        <div>
          <h3 className="mb-1.5 font-display text-base font-semibold text-foreground">Browser extension</h3>
          <p>Open the extension's <b>Options</b>, paste the server address and a token, then <b>Save</b>. Its popup lets you pick which vaults each save goes to.</p>
        </div>
        <div>
          <h3 className="mb-1.5 font-display text-base font-semibold text-foreground">iOS Shortcut</h3>
          <p>In <b>Get Contents of URL</b> (POST to the address below), add the header <b>Authorization</b> = <Code>Bearer</Code> <Kbd>space</Kbd> your token. To save into shared vaults, add a JSON field <b>vaults</b> (an array of names, e.g. <Code>["Personal", "Startup crew"]</Code>).</p>
        </div>
        <CopyField label="Server address" value={origin} />
        <CopyField label="Save endpoint" value={`${origin}/api/reels`} />
        <Aside>Treat a token like a password: anyone with it can save to your vaults. Revoke it here if a device goes missing.</Aside>
      </div>
    </section>
  );
}
