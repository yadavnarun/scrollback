import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Network } from "lucide-react";
import { IconButton, PageHeader, useApi } from "@/components/kit";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Creators, Months, Sources } from "./browse/Lists";
import { Tags, Techniques } from "./browse/Tags";
import { Collections, Topics } from "./browse/Topics";
import { VaultsSection } from "./browse/Vaults";
import { Themes } from "./browse/Themes";
import { ScopeEmpty, ScopeSwitcher, useScopeLabel } from "@/components/vaults";

const TABS = ["Topics", "Tags", "Sources", "Creators", "Months"] as const;
type Tab = (typeof TABS)[number];

export default function Browse() {
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((t) => t.toLowerCase() === params.get("by")) ?? "Topics") as Tab;
  // Same rule as Settings ("19 saved"): saves that have been understood and sorted. Processing / failed ones aren't
  // in topics or tags yet, so they don't count as "sorted".
  const stats = useApi(["stats"], () => api.stats(), { staleTime: 5_000 });
  const total = stats.data?.ready;
  const { scope, label } = useScopeLabel();
  const emptyScope = scope !== "all" && stats.data?.total === 0;

  // The tab strip sticks under the status bar; when stuck it grows a paper backdrop behind the safe area.
  const sentinel = useRef<HTMLDivElement>(null);
  const [stuck, setStuck] = useState(false);
  useEffect(() => {
    const el = sentinel.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => setStuck(!e.isIntersecting), { threshold: 0 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  return (
    <>
      <PageHeader eyebrow={total ? `${total} saves${scope === "all" ? "" : ` in ${label}`}, sorted five ways` : scope === "all" ? "Your library" : label} title="Browse">
        <IconButton asChild label="Graph"><Link to="/graph"><Network className="size-[22px]" /></Link></IconButton>
        <ScopeSwitcher />
      </PageHeader>
      {emptyScope && <ScopeEmpty className="pb-4" />}
      <Tabs value={tab.toLowerCase()} onValueChange={(v) => setParams({ by: v }, { replace: true })} className="gap-0">
        <div ref={sentinel} aria-hidden className="h-px" />
        <div data-stuck={stuck} className={cn(
          "sticky top-[env(safe-area-inset-top)] z-10 -mx-(--gutter) px-(--gutter) py-2 transition-[background-color,box-shadow] duration-200",
          "before:absolute before:inset-x-0 before:bottom-full before:h-[env(safe-area-inset-top)] before:content-['']",
          "data-[stuck=true]:bg-background/88 data-[stuck=true]:shadow-[0_1px_0_var(--border)] data-[stuck=true]:backdrop-blur-xl data-[stuck=true]:backdrop-saturate-150 data-[stuck=true]:before:bg-background/88",
        )}>
          <TabsList aria-label="Browse by" className="h-11 w-full rounded-[14px] bg-muted p-[3px]">
            {TABS.map((t) => (
              <TabsTrigger key={t} value={t.toLowerCase()}
                className={cn("h-full min-w-0 rounded-[11px] px-1 text-[13.5px] font-semibold text-muted-foreground transition-[background-color,color,box-shadow] duration-200",
                  "data-[state=active]:bg-card data-[state=active]:text-foreground data-[state=active]:shadow-card",
                  "dark:data-[state=active]:border-transparent dark:data-[state=active]:bg-secondary dark:data-[state=active]:brightness-125 dark:text-muted-foreground")}>
                {t}
              </TabsTrigger>
            ))}
          </TabsList>
        </div>
        {/* -mt-4: every tab's first section sits the same 20px under the tabs (sections themselves keep mt-9). */}
        <TabsContent value="topics" className="-mt-4"><VaultsSection /><Collections /><Themes /><Topics /></TabsContent>
        <TabsContent value="tags" className="-mt-4"><Techniques /><Tags /></TabsContent>
        <TabsContent value="sources" className="-mt-4"><Sources /></TabsContent>
        <TabsContent value="creators" className="-mt-4"><Creators /></TabsContent>
        <TabsContent value="months" className="-mt-4"><Months /></TabsContent>
      </Tabs>
      <div className="h-10" />
    </>
  );
}
