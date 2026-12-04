/**
 * /join/:token — an invite or "sign in another device" link. No sign-in needed to open it: it says who invited you
 * and to what, you choose your name, and you're in (this device is signed in). Already signed in here? A vault
 * invite just adds you to the vault.
 */
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Link2Off, MonitorSmartphone } from "lucide-react";
import { Logo } from "@/components/kit";
import { Avatar } from "@/components/vaults";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api";
import { clearPersisted, errorText } from "@/lib/query";
import { setScope, vaultScope } from "@/lib/scope";
import { deviceName, membersApi, nameId, ROLE_BLURB, ROLE_LABEL, type InvitePreview, type Me } from "@/lib/vaults";
import { isOnboarded } from "./onboarding/state";

export default function Join() {
  const { token = "" } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [problem, setProblem] = useState<{ gone: boolean; msg: string } | null>(null);
  const [who, setWho] = useState<Me | null | undefined>(undefined);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { document.title = "Join · Scrollback"; return () => { document.title = "Scrollback"; }; }, []);
  useEffect(() => {
    let live = true;
    membersApi.preview(token).then((p) => { if (live) { setPreview(p); setName(p.name ?? ""); } })
      .catch((e) => { if (live) setProblem({ gone: e instanceof ApiError && e.status === 404, msg: e instanceof ApiError && e.status < 500 ? e.message : errorText(e) ?? "Couldn't open the link." }); });
    membersApi.whoami().then((m) => { if (live) setWho(m); });
    return () => { live = false; };
  }, [token]);

  const device = preview?.kind === "device";
  const intoVault = !!preview?.vault_name;
  // Signed in here already and it's a vault invite: join as yourself (no new account).
  const asMe = !!who && intoVault && !device;

  async function join(e?: React.FormEvent) {
    e?.preventDefault();
    if (!device && !asMe && !name.trim()) { setError("Tell us your name"); return; }
    setBusy(true); setError(null);
    try {
      const r = await membersApi.redeem(token, asMe || device ? undefined : name.trim(), deviceName());
      if (!r.joined_existing) { clearPersisted(); qc.clear(); } // a different person on this device now
      else await qc.invalidateQueries();
      setScope(r.vault_id ? vaultScope(r.vault_id) : "all");
      if (r.joined_existing || device) nav("/", { replace: true });
      else nav(isOnboarded() ? "/" : `/welcome?joined=${r.vault_id ?? ""}`, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError && err.status < 500 ? err.message : errorText(err) ?? "Couldn't join.");
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-[calc(100dvh-32px)] place-items-center pt-[env(safe-area-inset-top)]">
      <div className="w-full max-w-[400px] py-10">
        <Logo size="lg" className="animate-rise" />

        {problem ? (
          <div className="mt-10 animate-rise">
            <span className="mb-4 grid size-12 place-items-center rounded-2xl bg-muted text-muted-foreground"><Link2Off className="size-6" /></span>
            <h1 className="font-display text-title font-semibold text-balance">{problem.gone ? "This link has been used up" : "Couldn't open this link"}</h1>
            <p className="mt-2 font-serif text-reading text-muted-foreground text-pretty">
              {problem.gone ? "Invite links work once and expire after a while. Ask the person who sent it for a fresh one." : problem.msg}
            </p>
            <Button variant="secondary" className="mt-6" onClick={() => nav(who ? "/" : "/login", { replace: true })}>{who ? "Open your library" : "Sign in instead"}</Button>
          </div>
        ) : !preview ? (
          <div className="mt-10" aria-busy="true" aria-label="Loading"><Skeleton className="h-4 w-1/3" /><Skeleton className="mt-4 h-8 w-4/5" /><Skeleton className="mt-6 h-12 w-full" /></div>
        ) : (
          <form onSubmit={join} className="mt-10 animate-rise">
            {preview.inviter && (
              <div className="mb-4 flex items-center gap-2.5 text-sm text-muted-foreground">
                <Avatar name={preview.inviter} id={nameId(preview.inviter)} size="sm" />
                <span><b className="font-semibold text-foreground">{preview.inviter}</b> {device ? "made a sign-in link" : "invited you"}</span>
              </div>
            )}
            <h1 className="font-display text-title font-semibold text-balance">
              {device ? <>Sign in on this device</> : intoVault ? <>Join <span className="whitespace-nowrap">{preview.vault_name}</span></> : <>Join this Scrollback</>}
            </h1>
            <p className="mt-2 font-serif text-reading text-muted-foreground text-pretty">
              {device ? `It signs this ${deviceName().split(" on ")[1] ?? "device"} in as ${preview.inviter ?? "you"}, like the device that made the link.`
                : intoVault ? `A shared library of saves — summaries, topics and answers you keep together. You'll join as ${ROLE_LABEL[preview.role ?? "viewer"].toLowerCase()}: ${ROLE_BLURB[preview.role ?? "viewer"].toLowerCase()}.`
                : "You get your own library on it: what you save is yours unless you put it in a shared vault."}
            </p>

            {device ? null : asMe ? (
              <p className="mt-6 rounded-xl bg-muted px-3.5 py-3 text-sm text-muted-foreground">You're signed in here as <b className="font-semibold text-foreground">{who!.user.name}</b>, so {preview.vault_name} joins your library.</p>
            ) : (
              <div className="mt-7">
                <label htmlFor="join-name" className="mb-2 block text-sm font-semibold">Your name</label>
                <Input id="join-name" autoFocus={!name} value={name} onChange={(e) => { setName(e.target.value); setError(null); }} maxLength={80} autoComplete="name"
                  placeholder="What people here call you" aria-invalid={!!error || undefined} aria-describedby={error ? "join-err" : "join-help"} />
                {!error && <p id="join-help" className="mt-2 text-meta text-muted-foreground">Others in the vault see it. Your notes and Recall stay private.</p>}
                {who && !intoVault && <p className="mt-2 text-meta text-muted-foreground">This makes a new account and signs this device into it (you're signed in as {who.user.name} now).</p>}
              </div>
            )}
            {error && <p id="join-err" role="alert" className="mt-2 text-sm font-medium text-destructive">{error}</p>}

            <Button size="lg" className="mt-7 w-full" disabled={busy || (!device && !asMe && !name.trim())}>
              {busy ? "Joining…" : device ? <><MonitorSmartphone />Sign in</> : asMe ? <>Join {preview.vault_name}<ArrowRight /></> : <>Join<ArrowRight /></>}
            </Button>
            <p className="mt-6 text-center text-meta text-subtle-foreground">The link works once{preview.expires_at ? ` and expires ${new Date(preview.expires_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}` : ""}.</p>
          </form>
        )}
      </div>
    </div>
  );
}
