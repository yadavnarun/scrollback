import { Check, MessageCircle, Search, Sparkles } from "lucide-react";
import { Mark } from "@/components/kit";
import type { PlatformKey } from "@/lib/platform";

const HABIT: Record<PlatformKey, string> = {
  android: "Share → Scrollback from any app.",
  ios: "Share → Scrollback, via your Shortcut.",
  "firefox-android": "Copy a link, then + → Paste.",
  desktop: "One click on the browser button.",
};

/** Step 4 — the send-off. */
export function Done({ platform }: { platform: PlatformKey }) {
  const rows = [
    { icon: <Check />, hue: "tc-mint", title: "Saving", body: HABIT[platform] },
    { icon: <Sparkles />, hue: "tc-tangerine", title: "Today", body: "What just got understood, and what's due for Recall." },
    { icon: <Search />, hue: "tc-sky", title: "Search", body: "Look things up by what was said or shown." },
    { icon: <MessageCircle />, hue: "tc-orchid", title: "Ask", body: "Questions answered from your own library, with sources." },
    { icon: <Check />, hue: "tc-lime", title: "Already saving elsewhere?", body: "Settings › Import many brings in Instagram saves, YouTube playlists and bookmarks." },
  ];
  return (
    <div className="pt-2 md:pt-6">
      <div className="relative mb-7 size-16">
        <Mark className="size-16 rounded-[18px] shadow-card" />
        <span className="absolute -right-2 -bottom-2 grid size-7 place-items-center rounded-full border-[3px] border-background bg-foreground text-background">
          <Check className="size-3.5" strokeWidth={3} />
        </span>
      </div>
      <div className="eyebrow mb-2">All set</div>
      <h1 className="font-display text-display font-bold text-balance">Go scroll. We'll keep the good bits.</h1>
      <p className="mt-3 max-w-[40ch] font-serif text-reading text-muted-foreground text-pretty">
        The more you save, the sharper Today, Search and Recall get. You can reopen this setup from Settings any time.
      </p>
      <ul className="mt-8 border-t border-border">
        {rows.map((r) => (
          <li key={r.title} className="flex items-center gap-3.5 border-b border-border py-3.5">
            <span className={`${r.hue} grid size-9 flex-none place-items-center rounded-xl bg-(--tc)/16 text-(--tc-ink) [&_svg]:size-[18px]`}>{r.icon}</span>
            <span className="min-w-0">
              <span className="block font-display text-[17px] leading-[22px] font-semibold">{r.title}</span>
              <span className="block text-meta text-muted-foreground">{r.body}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
