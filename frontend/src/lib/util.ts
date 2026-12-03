const IG_URL = /(https?:\/\/)?(www\.|m\.)?(instagram\.com|instagr\.am)\/\S+/i;

export function extractShareUrl(p: { url?: string | null; text?: string | null; title?: string | null }): string {
  if (p.url && p.url.trim()) return p.url.trim();
  for (const field of [p.text, p.title]) {
    const m = field?.match(IG_URL);
    if (m) return m[0];
  }
  return (p.text || p.title || "").trim();
}

export type Part = { text: string } | { n: number };

export function splitCitations(s: string): Part[] {
  const parts: Part[] = [];
  const re = /\[(\d{1,2})\]/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(s))) {
    if (m.index > last) parts.push({ text: s.slice(last, m.index) });
    parts.push({ n: Number(m[1]) });
    last = m.index + m[0].length;
  }
  if (last < s.length) parts.push({ text: s.slice(last) });
  return parts;
}

export class SSEParser {
  private buf = "";
  constructor(private onEvent: (event: string, data: unknown) => void) {}

  push(chunk: string) {
    this.buf += chunk;
    let idx: number;
    while ((idx = this.buf.indexOf("\n\n")) >= 0) {
      const block = this.buf.slice(0, idx);
      this.buf = this.buf.slice(idx + 2);
      let event = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
      }
      if (!data.length) continue;
      const raw = data.join("\n");
      let parsed: unknown = raw;
      try { parsed = JSON.parse(raw); } catch { /* plain text */ }
      this.onEvent(event, parsed);
    }
  }
}

export function timeAgo(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "";
  const s = Math.max(0, (now - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 86400 * 30) return `${Math.floor(s / 86400)}d ago`;
  return new Date(iso).toLocaleDateString();
}
