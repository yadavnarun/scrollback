import { createCn } from "cn/config";

/** Class merger that knows Scrollback's custom theme tokens, so e.g. `text-display text-foreground`
 *  keeps both classes (the default merger would treat `text-display` as a colour and drop it). */
export const cn = createCn({
  extend: {
    classGroups: {
      "font-size": [{ text: ["2xs", "meta", "reading", "heading", "title", "display"] }],
      shadow: [{ shadow: ["card", "float"] }],
    },
  },
});
