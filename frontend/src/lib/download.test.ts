import { describe, expect, it } from "vitest";
import { fileNameFrom } from "./download";

describe("fileNameFrom", () => {
  it("reads the name the server chose", () => {
    const response = new Response("", {
      headers: { "Content-Disposition": 'attachment; filename="brief-v1.pdf"' },
    });
    expect(fileNameFrom(response, "draft.pdf")).toBe("brief-v1.pdf");
  });

  it("falls back when the server sent none", () => {
    expect(fileNameFrom(new Response(""), "draft.pdf")).toBe("draft.pdf");
  });
});
