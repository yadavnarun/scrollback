import { describe, expect, it } from "vitest";
import { ACCEPTED_FILES, commonKind, fallbackType, fileKind, filesNoun, UPLOAD_ACCEPT } from "./files";

describe("accepted files", () => {
  it("takes screenshots, recordings, documents and audio", () => {
    for (const t of ["image/*", "video/*", "audio/*", "text/*", "application/pdf", "application/msword", "application/epub+zip",
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      "application/vnd.openxmlformats-officedocument.presentationml.presentation",
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      "application/vnd.oasis.opendocument.text", "application/rtf", ".pdf", ".md", ".mp3"]) {
      expect(ACCEPTED_FILES).toContain(t);
    }
    expect(UPLOAD_ACCEPT.split(",")).toEqual(ACCEPTED_FILES);
  });
});

describe("fileKind", () => {
  it("goes by type, then by name", () => {
    expect(fileKind({ type: "image/png", name: "a.png" })).toBe("image");
    expect(fileKind({ type: "video/mp4" })).toBe("video");
    expect(fileKind({ type: "audio/mpeg", name: "ep.mp3" })).toBe("audio");
    expect(fileKind({ type: "application/pdf", name: "x" })).toBe("document");
    expect(fileKind({ type: "text/markdown" })).toBe("document");
    expect(fileKind({ type: "", name: "Notes.MD" })).toBe("document");
    expect(fileKind({ type: "application/octet-stream", name: "talk.m4a" })).toBe("audio");
    expect(fileKind({ type: "application/zip", name: "a.zip" })).toBeNull();
  });
  it("finds the kind a batch shares", () => {
    expect(commonKind([{ type: "image/png" }, { type: "image/jpeg" }])).toBe("image");
    expect(commonKind([{ type: "image/png" }, { type: "application/pdf" }])).toBeNull();
    expect(commonKind([])).toBeNull();
  });
});

describe("filesNoun", () => {
  it("counts by kind", () => {
    expect(filesNoun(1, "image")).toBe("1 image");
    expect(filesNoun(3, "document")).toBe("3 documents");
    expect(filesNoun(2, "audio")).toBe("2 audio files");
    expect(filesNoun(2, "mixed")).toBe("2 files");
    expect(filesNoun(1, null)).toBe("1 file");
  });
});

describe("fallbackType", () => {
  it("keeps the JPEG guess for pictures, sends documents and audio as bytes", () => {
    expect(fallbackType("shot.png")).toBe("image/jpeg");
    expect(fallbackType(undefined)).toBe("image/jpeg");
    expect(fallbackType("paper.pdf")).toBe("application/octet-stream");
    expect(fallbackType("ep.mp3")).toBe("application/octet-stream");
  });
});
