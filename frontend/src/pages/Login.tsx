import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ChevronDown, KeyRound } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { joinToken } from "../lib/vaults";
import { errorText, Logo } from "../components/kit";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { api, ApiError } from "../lib/api";

/** Only in-app paths: one leading "/", not "//host" or "/\host" (which browsers treat as another site). */
const safeNext = (next: string | null): string => (next && /^\/(?![/\\])/.test(next) ? next : "/");

export default function Login() {
  const [token, setToken] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [params] = useSearchParams();
  const nav = useNavigate();
  const input = useRef<HTMLInputElement>(null);
  const next = safeNext(params.get("next"));
  const qc = useQueryClient();
  const [help, setHelp] = useState(false);

  // Already signed in on this device (a bookmarked /login, Back after signing in): go straight on.
  useEffect(() => {
    let alive = true;
    api.me().then(() => { if (alive) nav(next, { replace: true }); }).catch(() => { /* signed out: stay */ });
    return () => { alive = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    // Pasted an invite / sign-in link here? That's the way in for members: open it.
    const invite = joinToken(token);
    if (invite) { nav(`/join/${invite}`, { replace: true }); return; }
    setBusy(true); setError(null);
    try {
      await api.login(token.trim());
      qc.removeQueries();
      nav(next, { replace: true });
    } catch (err) {
      // a wrong code comes back as a 4xx with the server's own (human) wording; anything else gets the house copy
      setError(err instanceof ApiError && err.status < 500 ? err.message : errorText(err) ?? "Couldn't sign in.");
      setBusy(false);
      requestAnimationFrame(() => { input.current?.focus(); input.current?.select(); });
      return;
    }
    setBusy(false);
  }

  return (
    <div className="grid min-h-[calc(100dvh-32px)] place-items-center pt-[env(safe-area-inset-top)]">
      <div className="w-full max-w-[380px] py-10">
        <h1 className="animate-rise"><Logo size="lg" /><span className="sr-only"> — sign in</span></h1>
        <p className="mt-7 animate-rise font-serif text-[22px] leading-[31px] font-normal tracking-[-0.01em] text-foreground text-pretty [animation-delay:60ms]">
          Everything you saved from your feeds, understood and handed back when it matters.
        </p>

        <form onSubmit={submit} className="mt-10 animate-rise [animation-delay:120ms]">
          <label htmlFor="code" className="mb-2 block text-sm font-semibold text-foreground">Access code</label>
          <div className="relative">
            <KeyRound className="pointer-events-none absolute top-1/2 left-3.5 size-[18px] -translate-y-1/2 text-subtle-foreground" />
            <Input ref={input} id="code" type={joinToken(token) ? "text" : "password"} autoComplete="current-password" placeholder="The code from your server, or an invite link" className="pl-11"
              value={token} onChange={(e) => setToken(e.target.value)} autoFocus
              aria-invalid={!!error || undefined} aria-describedby={error ? "code-err" : "code-help"} />
          </div>
          {error
            ? <p id="code-err" role="alert" className="mt-2 text-sm font-medium text-destructive">{error}</p>
            : <p id="code-help" className="mt-2 text-meta text-muted-foreground">You only need to do this once on this device.</p>}
          <Button size="lg" className="mt-6 w-full" disabled={!token || busy}>{busy ? "Checking…" : "Sign in"}</Button>
        </form>

        <div className="mt-8 animate-rise [animation-delay:180ms]">
          <button type="button" aria-expanded={help} aria-controls="invite-help" onClick={() => setHelp((h) => !h)}
            className="-mx-2 flex min-h-11 items-center gap-1.5 rounded-xl px-2 text-sm font-semibold text-muted-foreground press hover:text-foreground">
            Have an invite link?<ChevronDown className={`size-4 transition-transform duration-200 ease-out-quint ${help ? "rotate-180" : ""}`} />
          </button>
          {help && (
            <p id="invite-help" className="mt-1 text-sm leading-[21px] text-muted-foreground text-pretty animate-rise">
              Just open it on this device — it signs you in, no code needed. (You can also paste it in the box above.) Got a
              “sign in another device” link from your own account? Same thing. Links work once; if yours has expired, ask
              whoever sent it for a new one.
            </p>
          )}
        </div>

        <p className="mt-8 text-center text-meta text-subtle-foreground">Your library lives on your own server. This just proves it's you.</p>
      </div>
    </div>
  );
}
