/**
 * Files Scrollback can save: screenshots and screen recordings, documents (PDF, Office, EPUB, OpenDocument, RTF,
 * plain text, Markdown, CSV, JSON) and audio (podcasts, voice notes). Used by the PWA share target (vite.config.ts),
 * the "Choose a file" picker and the share flow's wording. No DOM or browser APIs here (vite.config imports it).
 */

/** Document MIME types (plus `text/*`, which covers TXT, Markdown, CSV, RTF-as-text…). */
export const DOCUMENT_MIME = [
  "application/pdf",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  "application/msword",
  "application/epub+zip",
  "application/vnd.oasis.opendocument.text",
  "application/vnd.oasis.opendocument.presentation",
  "application/vnd.oasis.opendocument.spreadsheet",
  "application/rtf",
  "application/json",
];

/** Extensions too: some apps share or pick files with a generic type (application/octet-stream). */
export const DOCUMENT_EXT = [".pdf", ".docx", ".doc", ".pptx", ".xlsx", ".epub", ".odt", ".odp", ".ods", ".rtf", ".txt", ".md", ".markdown", ".csv", ".json"];
export const AUDIO_EXT = [".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac"];

/** Everything the upload endpoint takes, for `<input accept>` and the manifest's share_target. */
export const ACCEPTED_FILES = ["image/*", "video/*", "audio/*", "text/*", ...DOCUMENT_MIME, ...DOCUMENT_EXT, ...AUDIO_EXT];
export const UPLOAD_ACCEPT = ACCEPTED_FILES.join(",");

export type FileKind = "image" | "video" | "audio" | "document";

/** What a file is, from its type (or its name when the type is missing/generic). null: not something we take. */
export function fileKind(f: { type?: string | null; name?: string | null }): FileKind | null {
  const t = (f.type || "").toLowerCase();
  const ext = /\.[a-z\d]+$/i.exec(f.name || "")?.[0].toLowerCase() ?? "";
  if (t.startsWith("image/")) return "image";
  if (t.startsWith("video/")) return "video";
  if (t.startsWith("audio/") || AUDIO_EXT.includes(ext)) return "audio";
  if (t.startsWith("text/") || DOCUMENT_MIME.includes(t) || DOCUMENT_EXT.includes(ext)) return "document";
  return null;
}

/** The one kind a batch of files shares, or null when they're mixed (or unknown). */
export function commonKind(files: { type?: string | null; name?: string | null }[]): FileKind | null {
  const kinds = new Set(files.map(fileKind));
  return kinds.size === 1 ? [...kinds][0] : null;
}

const NOUN: Record<FileKind, [string, string]> = {
  image: ["image", "images"], video: ["video", "videos"], audio: ["audio file", "audio files"], document: ["document", "documents"],
};

/** "1 image", "3 documents", "2 files" (mixed or unknown). */
export function filesNoun(n: number, kind: string | null | undefined): string {
  const [one, many] = NOUN[kind as FileKind] ?? ["file", "files"];
  return `${n} ${n === 1 ? one : many}`;
}

/** Content type for a file that arrived without one: images keep the old JPEG guess; documents and audio go as
 *  generic bytes so the server goes by the file name. */
export function fallbackType(name: string | null | undefined): string {
  const k = fileKind({ name });
  return k === "document" || k === "audio" ? "application/octet-stream" : "image/jpeg";
}
