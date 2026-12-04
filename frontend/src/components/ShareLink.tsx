/** A one-time link to hand to someone (an invite) or to another device (sign-in): copy, share sheet, QR code. */
import { useEffect, useState } from "react";
import { QrCode as QrIcon, Share } from "lucide-react";
import { CopyField, toast } from "./kit";
import { Button } from "./ui/button";

/** A QR code drawn as one SVG path in ink on card (theme-aware). The encoder is loaded on demand. */
export function QrCode({ value, label, className }: { value: string; label: string; className?: string }) {
  const [shape, setShape] = useState<{ d: string; n: number } | null>(null);
  useEffect(() => {
    let live = true;
    import("qrcode-generator").then(({ default: qrcode }) => {
      const qr = qrcode(0, "M");
      qr.addData(value);
      qr.make();
      const n = qr.getModuleCount();
      let d = "";
      for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (qr.isDark(r, c)) d += `M${c} ${r}h1v1h-1z`;
      if (live) setShape({ d, n });
    }).catch(() => { /* offline and not cached: the link is still there to copy */ });
    return () => { live = false; };
  }, [value]);
  return (
    <div className={className}>
      <div className="mx-auto w-fit rounded-2xl bg-card p-3 shadow-card ring-1 ring-border dark:ring-transparent">
        {shape ? (
          <svg role="img" aria-label={label} viewBox={`-2 -2 ${shape.n + 4} ${shape.n + 4}`} className="size-[184px]" shapeRendering="crispEdges">
            <path d={shape.d} className="fill-foreground" />
          </svg>
        ) : <div className="size-[184px] animate-pulse rounded-lg bg-muted" aria-hidden />}
      </div>
    </div>
  );
}

/**
 * The link, with Copy, Share (the OS share sheet where there is one) and a QR toggle. `note` says how long it works.
 */
export function ShareLink({ url, label, note, shareText, qr = false }: { url: string; label: string; note?: string; shareText?: string; qr?: boolean }) {
  const [showQr, setShowQr] = useState(qr);
  const canShare = typeof navigator !== "undefined" && !!navigator.share;
  async function share() {
    try { await navigator.share({ title: "Scrollback", text: shareText, url }); }
    catch (e) { if ((e as Error)?.name !== "AbortError") toast("Couldn't open the share sheet — copy the link instead"); }
  }
  return (
    <div>
      <CopyField label={label} value={url} />
      {note && <p className="mt-2 text-meta text-muted-foreground">{note}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        {canShare && <Button size="sm" variant="secondary" onClick={share}><Share />Share link</Button>}
        <Button size="sm" variant="ghost" aria-expanded={showQr} onClick={() => setShowQr((v) => !v)}><QrIcon />{showQr ? "Hide QR code" : "Show QR code"}</Button>
      </div>
      {showQr && <QrCode className="mt-4 animate-rise" value={url} label={`QR code for the ${label.toLowerCase()}`} />}
    </div>
  );
}
