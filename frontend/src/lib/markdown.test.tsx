import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Markdown } from "../components/Markdown";
import type { Citation } from "./api";
import { citedNumbers, hideOpenBold, liveCitations } from "./markdown";

const cites: Citation[] = [1, 2, 3].map((n) => ({ n, reel_id: n, title: `Item ${n}`, creator_handle: null, thumb_url: null }));
const html = (text: string, extra: Partial<Parameters<typeof Markdown>[0]> = {}) =>
  renderToStaticMarkup(<Markdown text={text} citations={cites} onCite={() => {}} {...extra} />);

describe("Markdown", () => {
  it("renders headings, lists, bold and GFM", () => {
    const h = html("## Title\n- one\n- **two**\n\n1. a\n2. b\n\n| x | y |\n| - | - |\n| 1 | 2 |");
    expect(h).toContain("<h4");
    expect(h).toContain("<li>one</li>");
    expect(h).toContain("<strong>two</strong>");
    expect(h).toContain("<ol>");
    expect(h).toContain("<table");
  });

  it("uses serif h2 heads in the reading variant", () => {
    expect(html("# Big idea", { variant: "reading" })).toMatch(/<h2 class="[^"]*font-serif/);
  });

  it("turns [n] into citation chips glued to the word before and the punctuation after", () => {
    const h = html("Losses hurt more [1][2]. Gains less [3]");
    expect(h).toContain('Losses hurt <span class="whitespace-nowrap">more<button');
    expect(h).toMatch(/aria-label="Source 2: Item 2">2<\/button>\.<\/span>/);
    expect(h).toContain('Gains <span class="whitespace-nowrap">less<button');
  });

  it("glues a bold phrase to its citation", () => {
    expect(html("**Hook first** [1]: open strong")).toMatch(/<strong>Hook first<\/strong><span class="whitespace-nowrap"><button[^>]*>1<\/button>:<\/span> open/);
  });

  it("leaves unknown citation numbers as text and ignores stray stars", () => {
    const h = html("see [9] and 5 * 3");
    expect(h).toContain("[9]");
    expect(h).toContain("5 * 3");
  });

  it("splits streamed text into chunks and marks the newest ones fresh", () => {
    const h = html("Hello world, again", { bounds: [0, 5, 11, 13] });
    expect(h).toContain('<span>Hello</span><span class="fresh"> world</span><span class="fresh">, </span><span class="fresh">again</span>');
  });
});

describe("hideOpenBold", () => {
  it("hides an unclosed ** without changing the length", () => {
    const s = "a **b** and **c";
    expect(hideOpenBold(s)).toHaveLength(s.length);
    expect(hideOpenBold(s)).not.toMatch(/\*\*c/);
    expect(hideOpenBold("**ok**")).toBe("**ok**");
  });
});

describe("liveCitations", () => {
  it("drops citations without a save and their [n] markers", () => {
    const cs = [{ n: 1, reel_id: 4 }, { n: 2, reel_id: null }, { n: 3, reel_id: 9 }];
    const r = liveCitations("Octopuses have three hearts [1][2]. Hooks first [7]. Done [3].", cs);
    expect(r.text).toBe("Octopuses have three hearts [1]. Hooks first. Done [3].");
    expect(r.citations.map((c) => c.n)).toEqual([1, 3]);
    expect(citedNumbers(r.text)).toEqual(new Set([1, 3]));
  });
});
