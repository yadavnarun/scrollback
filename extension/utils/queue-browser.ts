/**
 * Browser side of the offline queue (utils/queue.ts): storage.local persistence, the function that actually sends an
 * item with the saved settings, and the messages the popup/options page use to talk to the background, which is the
 * only context that changes the queue.
 */
import { browser } from "wxt/browser";
import { storage } from "wxt/utils/storage";
import { ScrollbackError, type Client } from "./api";
import { fetchImage } from "./image";
import { base64ToBlob, blobToBase64, MAX_IMAGE_BYTES, type Lock, type Outcome, type QueueDraft, type QueueItem,
  type QueueStore, type Sender, type VaultChoice } from "./queue";
import { lastVaultsItem, readyClient, settingsItem } from "./settings";
import { isSaveable } from "./url";
import { defaultSelection, vaultContext, vaultsForRequest } from "./vaults";

export const queueItem = storage.defineItem<QueueItem[]>("local:queue", { fallback: [] });
/** Flush lease, so a flush survives (and a dead one is detected after) a service-worker restart. */
export const queueLockItem = storage.defineItem<Lock | null>("local:queueLock", { fallback: null });

export const browserStore: QueueStore = {
  getItems: () => queueItem.getValue(),
  setItems: (items) => queueItem.setValue(items),
  getLock: () => queueLockItem.getValue(),
  setLock: (lock) => queueLockItem.setValue(lock),
};

/** Long enough for an image upload over a slow tunnel; a tunnel that hangs instead of failing counts as unreachable. */
const SEND_TIMEOUT_MS = 45_000;

/** Sends items with the saved settings; one client and one vault lookup per flush. */
export async function browserSender(): Promise<Sender> {
  let client: Client | undefined;
  let lastUsed: Promise<number[] | undefined> | undefined;

  async function resolveVaults(c: Client, choice: VaultChoice): Promise<number[] | undefined> {
    if (choice === null) return undefined;
    if (choice !== "last-used") return choice.length ? choice : undefined;
    // Unlike the old menu path, a failing /api/me is an error here (retried later), not "send without vaults".
    lastUsed ??= (async () => {
      const ctx = vaultContext(await c.me());
      const [{ server }, last] = await Promise.all([settingsItem.getValue(), lastVaultsItem.getValue()]);
      return vaultsForRequest(ctx, defaultSelection(ctx, last, server));
    })();
    return lastUsed;
  }

  return async (item) => {
    client ??= await readyClient({ timeoutMs: SEND_TIMEOUT_MS });
    const vaults = await resolveVaults(client, item.vaults);
    if (item.kind === "link") return client.saveLink(item.url, item.note, vaults);
    if (item.image) {
      return client.uploadImage(base64ToBlob(item.image.data, item.image.type), item.image.filename, item.note, vaults);
    }
    const image = await fetchImage(item.url);
    if (image) return client.uploadImage(image.blob, image.filename, item.note, vaults);
    // Couldn't download it (CORS, sign-in-only image…): save the image's address instead.
    if (!isSaveable(item.url)) throw new ScrollbackError("rejected", "Couldn't download that image.", 422, true);
    return client.saveLink(item.url, item.note ? `Image from ${item.note}` : undefined, vaults);
  };
}

/** A right-clicked image as a draft: small images are kept (base64) so they upload even if the page is gone later. */
export async function imageDraft(src: string, from: string | undefined, vaults: VaultChoice, title?: string): Promise<QueueDraft> {
  const draft: QueueDraft = { kind: "image", url: src, note: from, vaults, title };
  const image = await fetchImage(src);
  if (image && image.blob.size <= MAX_IMAGE_BYTES) {
    draft.image = { data: await blobToBase64(image.blob), type: image.blob.type, filename: image.filename };
  }
  if (!draft.image && src.startsWith("data:")) {
    throw new ScrollbackError("rejected", "That image is too large to keep. Save the page instead.", 413, true);
  }
  if (!draft.image && !isSaveable(src)) throw new ScrollbackError("rejected", "Couldn't download that image.", 422, true);
  return draft;
}

// --- Messages: popup/options → background -------------------------------------------------------------------------

export type QueueMessage =
  | { type: "scrollback:save"; draft: QueueDraft }
  | { type: "scrollback:flush" }
  | { type: "scrollback:remove"; id: string };

export type SaveReply = { id: string; outcome: Outcome };
export type FlushReply = { sent: number; dropped: number; remaining: number };

const send = <T>(m: QueueMessage) => browser.runtime.sendMessage(m) as Promise<T>;

/** Queue a save and try to send it right away; resolves with what happened to it. */
export const saveViaQueue = (draft: QueueDraft) => send<SaveReply>({ type: "scrollback:save", draft });
/** "Send now": try everything that's waiting, ignoring backoff. */
export const flushQueue = () => send<FlushReply>({ type: "scrollback:flush" });
export const removeQueued = (id: string) => send<void>({ type: "scrollback:remove", id });
