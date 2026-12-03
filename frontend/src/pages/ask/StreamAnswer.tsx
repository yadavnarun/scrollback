import { Markdown } from "../../components/Markdown";
import type { Citation } from "../../lib/api";

/** A blinking coral caret after the last paragraph / list item while the answer is still arriving.
 *  (Literal class names so Tailwind can see them.) */
const CARET =
  "[&>p:last-child]:after:ml-[3px] [&>p:last-child]:after:inline-block [&>p:last-child]:after:h-[15px] [&>p:last-child]:after:w-[7px] " +
  "[&>p:last-child]:after:translate-y-[2px] [&>p:last-child]:after:rounded-[2px] [&>p:last-child]:after:bg-primary " +
  "[&>p:last-child]:after:animate-blink [&>p:last-child]:after:content-[''] " +
  "[&>:is(ul,ol):last-child>li:last-child]:after:ml-[3px] [&>:is(ul,ol):last-child>li:last-child]:after:inline-block " +
  "[&>:is(ul,ol):last-child>li:last-child]:after:h-[15px] [&>:is(ul,ol):last-child>li:last-child]:after:w-[7px] " +
  "[&>:is(ul,ol):last-child>li:last-child]:after:translate-y-[2px] [&>:is(ul,ol):last-child>li:last-child]:after:rounded-[2px] " +
  "[&>:is(ul,ol):last-child>li:last-child]:after:bg-primary [&>:is(ul,ol):last-child>li:last-child]:after:animate-blink " +
  "[&>:is(ul,ol):last-child>li:last-child]:after:content-['']";

/**
 * The answer while it is still streaming: the same <Markdown> as a finished answer, but each newly arrived chunk fades
 * in. Already-shown text keeps its DOM (chunks are keyed by order), so only new words move.
 */
export function StreamAnswer({ text, bounds, citations, onCite }: {
  text: string; bounds: number[]; citations: Citation[]; onCite: (c: Citation) => void;
}) {
  return <Markdown text={text} bounds={bounds} citations={citations} onCite={onCite} className={CARET} />;
}
