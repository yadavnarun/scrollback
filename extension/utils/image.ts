/** Get an image the user right-clicked as an uploadable Blob (PNG/JPEG/WebP/GIF), or null if we can't. */
import { IMAGE_TYPES } from "./api";

export async function fetchImage(src: string): Promise<{ blob: Blob; filename: string } | null> {
  let blob: Blob;
  try {
    const r = await fetch(src); // data: URLs work; cross-origin images need CORS or a host permission
    if (!r.ok) return null;
    blob = await r.blob();
  } catch {
    return null;
  }
  const base = filenameFrom(src);
  if (IMAGE_TYPES.includes(blob.type)) return { blob, filename: base + extFor(blob.type) };
  // AVIF, SVG, missing content-type…: re-encode as PNG when the browser can decode it.
  try {
    const bitmap = await createImageBitmap(blob);
    const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
    canvas.getContext("2d")!.drawImage(bitmap, 0, 0);
    return { blob: await canvas.convertToBlob({ type: "image/png" }), filename: base + ".png" };
  } catch {
    return null;
  }
}

function filenameFrom(src: string): string {
  if (src.startsWith("data:")) return "image";
  try {
    const last = new URL(src).pathname.split("/").filter(Boolean).pop() ?? "image";
    return decodeURIComponent(last).replace(/\.[a-z0-9]+$/i, "").slice(0, 80) || "image";
  } catch {
    return "image";
  }
}

const extFor = (type: string) => ({ "image/jpeg": ".jpg", "image/heic": ".heic", "image/heif": ".heif" })[type] ?? "." + type.split("/")[1];
