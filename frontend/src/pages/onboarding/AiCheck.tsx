import { Link } from "react-router-dom";
import { RefreshCw, Sparkles } from "lucide-react";
import { Aside, useApi } from "@/components/kit";
import { useMe } from "@/components/vaults";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

/** For the owner, during setup: no working AI means no save can be understood, so say so before the first save. */
export function AiCheck({ className }: { className?: string }) {
  const me = useMe();
  const s = useApi(["settings"], () => api.settings());
  const owner = me.data ? me.data.user.role === "owner" : false;
  const ai = s.data?.ai;
  if (!owner || !ai || ai.ok) return null;
  return (
    <Aside icon={<Sparkles />} className={cn("mb-6 bg-destructive/8 [&_b]:text-destructive", className)}>
      <p role="status"><b>Scrollback needs an AI to understand your saves.</b> Status: {(ai.detail || "not ready").replace(/\.\s*$/, "")}.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button asChild size="sm" variant="ink"><Link to="/settings#ai">Open Settings › AI</Link></Button>
        <Button size="sm" variant="secondary" disabled={s.isFetching} onClick={() => s.refetch()}>
          <RefreshCw className={cn(s.isFetching && "animate-spin")} />Check again
        </Button>
      </div>
    </Aside>
  );
}
