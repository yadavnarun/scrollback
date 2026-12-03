/** API calls owned by the item / list pages (kept out of the shared api.ts). */
import { req } from "./api";

export const itemApi = {
  /** Deletes the topic; its items stay in the library without it. */
  deleteTopic: (id: number) => req<void>(`/api/topics/${id}`, { method: "DELETE" }),
};
