import { describe, expect, it, vi } from "vitest";
import { createClient, ScrollbackError } from "./api";

const settings = { server: "https://r.example.com", token: "s3cret" };
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function client(response: Response | Error) {
  const fetchImpl = vi.fn(async () => { if (response instanceof Error) throw response; return response; });
  return { c: createClient(settings, fetchImpl as unknown as typeof fetch), fetchImpl };
}

const err = (p: Promise<unknown>) => p.then(() => { throw new Error("expected a rejection"); }, (e: ScrollbackError) => e);

describe("createClient", () => {
  it("needs a server and a token", () => {
    expect(() => createClient({ server: "", token: "" })).toThrowError(ScrollbackError);
  });

  it("saves a link with a bearer token, JSON body and no cookies", async () => {
    const { c, fetchImpl } = client(json(201, { id: 7, status: "queued", duplicate: false }));
    const result = await c.saveLink("https://example.com/post", "  worth a re-read ");
    expect(result).toEqual({ kind: "saved", id: 7, status: "queued", openUrl: "https://r.example.com/reels/7" });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("https://r.example.com/api/reels");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("omit");
    expect(new Headers(init.headers).get("authorization")).toBe("Bearer s3cret");
    expect(new Headers(init.headers).get("content-type")).toBe("application/json");
    expect(JSON.parse(init.body as string)).toEqual({ text: "https://example.com/post", note: "worth a re-read" });
  });

  it("omits an empty note", async () => {
    const { c, fetchImpl } = client(json(201, { id: 1, status: "queued", duplicate: false }));
    await c.saveLink("https://example.com", "   ");
    expect(JSON.parse((fetchImpl.mock.calls[0] as unknown as [string, RequestInit])[1].body as string)).toEqual({ text: "https://example.com" });
  });

  it("reports duplicates", async () => {
    const { c } = client(json(200, { id: 3, status: "ready", duplicate: true }));
    expect(await c.saveLink("https://example.com")).toMatchObject({ kind: "duplicate", id: 3, openUrl: "https://r.example.com/reels/3" });
  });

  it("reports a followed creator when a profile is shared", async () => {
    const { c } = client(json(200, { status: "following", duplicate: false, followed_creator: { id: 9, handle: "nasa", platform: "instagram" } }));
    expect(await c.saveLink("https://instagram.com/nasa")).toEqual({
      kind: "following", handle: "nasa", platform: "instagram", already: false, openUrl: "https://r.example.com/creators/9",
    });
  });

  it("uploads images as multipart `file` with the note", async () => {
    const { c, fetchImpl } = client(json(201, { id: 5, status: "queued", duplicate: false }));
    await c.uploadImage(new Blob(["x"], { type: "image/png" }), "shot.png", "From https://example.com");
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("https://r.example.com/api/reels/upload");
    const fd = init.body as FormData;
    expect((fd.get("file") as File).name).toBe("shot.png");
    expect(fd.get("note")).toBe("From https://example.com");
    expect(new Headers(init.headers).has("content-type")).toBe(false); // the browser sets the multipart boundary
  });

  it.each([
    [json(401, { detail: "Not signed in" }), "unauthorized", "Wrong access code."],
    [json(422, { detail: "Share a link or an image — that didn't contain one." }), "rejected", "Share a link or an image — that didn't contain one."],
    [json(404, { detail: "Not Found" }), "server", "That address doesn't look like Scrollback."],
    [new Response("<html>Bad gateway</html>", { status: 502 }), "server", "Scrollback had a problem (502). Try again."],
    [new TypeError("Failed to fetch"), "unreachable", "Can't reach r.example.com. Is Scrollback running?"],
  ])("maps failures to actionable errors (%#)", async (response, code, message) => {
    const e = await err(client(response).c.me());
    expect(e).toBeInstanceOf(ScrollbackError);
    expect(e.code).toBe(code);
    expect(e.message).toBe(message);
  });

  it("never puts the token in an error message", async () => {
    const e = await err(client(new TypeError("boom")).c.me());
    expect(e.message).not.toContain("s3cret");
  });
});
