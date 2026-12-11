/** A small neighbourhood graph (item and node pages): this thing, what it connects to, and their connections. */
import { useNavigate } from "react-router-dom";
import { GraphCanvas } from "./GraphCanvas";
import { useApi } from "./kit";
import { api } from "@/lib/api";

export default function MiniGraph({ focus }: { focus: string }) {
  const nav = useNavigate();
  const q = useApi(["graph", focus, "mini"], () => api.graph(focus, 1), { staleTime: 60_000 });
  const d = q.data;
  if (!d || d.nodes.filter((n) => n.type !== "name").length < 3) return null;
  const nodes = d.nodes.filter((n) => n.type !== "name");
  const ids = new Set(nodes.map((n) => n.id));
  const data = { ...d, nodes, edges: d.edges.filter((e) => ids.has(e.source) && ids.has(e.target)) };
  const [k, ref] = focus.split(":");
  const fid = (k === "reel" ? "r" : "n") + ref;
  return (
    <div className="-mx-(--gutter) mt-1 overflow-hidden border-y border-border bg-card md:mx-0 md:rounded-2xl md:border">
      <GraphCanvas data={data} focus={fid} compact className="h-[220px]"
        onSelect={(n) => {
          if (!n || n.id === fid) return;
          nav(n.type === "save" ? `/reels/${n.ref}` : n.type === "node" ? `/nodes/${n.ref}` : `/graph?focus=${focus}`);
        }} />
    </div>
  );
}
