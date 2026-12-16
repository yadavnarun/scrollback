import { useState } from "react";
import { Link } from "react-router-dom";
import { FlaskConical } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { errorText, toast } from "./kit";

/** Add the fictional sample library to your own library (backend/app/sample.py), then refresh everything. */
export function useAddSample(onDone?: () => void) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  async function add() {
    setBusy(true);
    try {
      const r = await api.addSample();
      toast(r.indexing ? "Sample library added. Search by meaning starts once the models are downloaded." : "Sample library added");
      await qc.invalidateQueries();
      onDone?.();
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) { toast("The sample library is already here"); onDone?.(); return true; }
      toast(errorText(e) ?? "Couldn't add the sample library");
      return false;
    } finally { setBusy(false); }
  }
  return { add, busy };
}

/** On Today while sample items are in the library: say so, and where to remove them. */
export function SampleNote({ className }: { className?: string }) {
  return (
    <p className={cn("flex items-center gap-2 text-meta text-muted-foreground", className)}>
      <FlaskConical className="size-4 flex-none" aria-hidden />
      <span>You're exploring a sample library. <Link to="/settings#sample" className="font-semibold text-foreground underline decoration-border underline-offset-2">Remove it</Link> any time.</span>
    </p>
  );
}
