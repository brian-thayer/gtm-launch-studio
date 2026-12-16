import { describe, expect, it } from "vitest";
import { diffLines, MAX_DIFF_CELLS } from "@/lib/diff";

const kinds = (before: string, after: string) =>
  diffLines(before, after)?.map((line) => `${line.kind[0]}:${line.text}`);

describe("diffLines", () => {
  it("gives every line as unchanged for identical texts", () => {
    expect(kinds("a\nb\nc", "a\nb\nc")).toEqual(["s:a", "s:b", "s:c"]);
  });

  it("marks an added line and a removed line, in the order of the newer text", () => {
    expect(kinds("a\nb\nc", "a\nb\nx\nc")).toEqual(["s:a", "s:b", "a:x", "s:c"]);
    expect(kinds("a\nb\nc", "a\nc")).toEqual(["s:a", "r:b", "s:c"]);
  });

  it("shows a changed line as the old one removed and the new one added", () => {
    expect(kinds("a\nold\nc", "a\nnew\nc")).toEqual(["s:a", "r:old", "a:new", "s:c"]);
  });

  it("handles a text that starts or ends differently", () => {
    expect(kinds("b\nc", "a\nb\nc\nd")).toEqual(["a:a", "s:b", "s:c", "a:d"]);
    expect(kinds("a\nb", "")).toEqual(["r:a", "r:b", "a:"]);
  });

  it("finds the longest common run when changes are spread through the text", () => {
    expect(kinds("1\n2\n3\n4\n5", "1\nx\n3\ny\n5")).toEqual([
      "s:1",
      "r:2",
      "a:x",
      "s:3",
      "r:4",
      "a:y",
      "s:5",
    ]);
  });

  it("reads CRLF as LF and ignores the line break that ends a text", () => {
    expect(kinds("a\r\nb\r\n", "a\nb\n")).toEqual(["s:a", "s:b"]);
  });

  it("refuses two texts that differ over more table cells than it will fill", () => {
    const side = Math.ceil(Math.sqrt(MAX_DIFF_CELLS)) + 1;
    const lines = (prefix: string) =>
      Array.from({ length: side }, (_, index) => `${prefix}${index}`).join("\n");
    expect(diffLines(lines("a"), lines("b"))).toBeNull();
    // Lines both texts start and end with cost nothing, so a long shared text is still compared.
    const shared = Array.from({ length: side * 2 }, (_, index) => `s${index}`).join("\n");
    expect(diffLines(`${shared}\nold`, `${shared}\nnew`)).not.toBeNull();
  });
});
