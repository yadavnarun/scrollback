import { useEffect, useState } from "react";
import { Check, Plus } from "lucide-react";
import { collectionsApi, toggled, type CollectionRef, type CollectionT } from "../lib/collections";
import { cn } from "../lib/utils";
import { buzz } from "../lib/ux";
import { Chip } from "./kit";

let cache: CollectionT[] | null = null;

/** One-tap chips for the owner's collections. AI suggestions show with a dashed outline until tapped. */
export function CollectionPicker({ reelId, value, onChange, onError }: {
  reelId: number; value: CollectionRef[]; onChange?: (v: CollectionRef[]) => void; onError?: (msg: string) => void;
}) {
  const [all, setAll] = useState<CollectionT[]>(cache ?? []);
  const [cur, setCur] = useState<CollectionRef[]>(value);
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  useEffect(() => setCur(value), [value]);
  useEffect(() => { collectionsApi.list().then((c) => { cache = c; setAll(c); }).catch(() => {}); }, []);

  async function apply(ids: number[], optimistic: CollectionRef[]) {
    const before = cur;
    setCur(optimistic); buzz(8);
    try {
      const res = await collectionsApi.setForReel(reelId, ids);
      setCur(res.collections); onChange?.(res.collections);
    } catch (e: any) { setCur(before); onError?.(e?.message || "Couldn't save"); }
  }
  function tap(c: CollectionT) {
    const ids = toggled(cur, c.id);
    apply(ids, all.filter((x) => ids.includes(x.id)).map((x) => ({ id: x.id, name: x.name, source: "user" })));
  }
  async function create() {
    const n = name.trim();
    if (!n) { setAdding(false); return; }
    try {
      const c = await collectionsApi.create(n);
      const next = [...all, c]; cache = next; setAll(next);
      setName(""); setAdding(false);
      const ids = [...toggled(cur, -1), c.id];
      apply(ids, next.filter((x) => ids.includes(x.id)).map((x) => ({ id: x.id, name: x.name, source: "user" })));
    } catch (e: any) { onError?.(e?.message || "Couldn't create it"); }
  }

  const state = (id: number) => cur.find((c) => c.id === id)?.source;
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label="Collections">
      {all.map((c) => {
        const s = state(c.id);
        const on = s === "user" || s === "auto";
        return (
          <Chip key={c.id} tone={s === "ai" ? "suggested" : "default"} pressed={on} onClick={() => tap(c)}
            title={s === "ai" ? "Suggested — tap to keep it" : s === "auto" ? "Filed automatically — tap to remove" : undefined}>
            {on && <Check strokeWidth={2.5} />}{c.name}
            {s === "ai" && <span className="text-2xs font-bold tracking-[0.06em] text-muted-foreground uppercase">suggested</span>}
            {s === "auto" && <span className="text-2xs font-bold tracking-[0.06em] uppercase opacity-60">auto</span>}
          </Chip>
        );
      })}
      {adding ? (
        <form onSubmit={(e) => { e.preventDefault(); create(); }}>
          <input autoFocus value={name} onChange={(e) => setName(e.target.value)} onBlur={create} placeholder="New collection"
            aria-label="New collection name" maxLength={60} enterKeyHint="done"
            className={cn("h-9 w-44 rounded-full bg-muted px-3.5 text-base outline-none placeholder:text-subtle-foreground",
              "ring-2 ring-primary/60")} />
        </form>
      ) : (
        <Chip tone="ghost" onClick={() => setAdding(true)}><Plus />New</Chip>
      )}
    </div>
  );
}
