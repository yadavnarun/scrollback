import { req } from "./api";

export type CollectionT = { id: number; name: string; description: string | null; count: number; suggested: number };
export type CollectionRef = { id: number; name: string; source: "user" | "ai" | "auto" };

export const collectionsApi = {
  list: () => req<CollectionT[]>("/api/collections"),
  create: (name: string) => req<CollectionT>("/api/collections", { method: "POST", body: JSON.stringify({ name }) }),
  rename: (id: number, name: string) => req<CollectionT>(`/api/collections/${id}`, { method: "PATCH", body: JSON.stringify({ name }) }),
  remove: (id: number) => req<void>(`/api/collections/${id}`, { method: "DELETE" }),
  setForReel: (reelId: number, ids: number[]) =>
    req<{ collections: CollectionRef[] }>(`/api/reels/${reelId}/collections`, { method: "PUT", body: JSON.stringify({ ids }) }),
};

/** Toggling a chip: the owner's set after the tap. Suggestions count only once tapped. */
export function toggled(current: CollectionRef[], id: number): number[] {
  const mine = current.filter((c) => c.source === "user" || c.source === "auto").map((c) => c.id);
  return mine.includes(id) ? mine.filter((x) => x !== id) : [...mine, id];
}
