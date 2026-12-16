export type DiffKind = "same" | "added" | "removed";

export interface DiffLine {
  kind: DiffKind;
  text: string;
}

/**
 * The most table cells the line diff will fill (lines of one text times lines of the other, after the shared
 * start and end are cut off). About 16 MB at four bytes a cell: two drafts of a few thousand lines each that
 * differ throughout are refused rather than freezing the page.
 */
export const MAX_DIFF_CELLS = 4_000_000;

/** A text's lines: CRLF is read as LF, and the line break that ends the text is not an empty last line. */
function lines(text: string): string[] {
  const normal = text.replace(/\r\n?/g, "\n");
  return (normal.endsWith("\n") ? normal.slice(0, -1) : normal).split("\n");
}

/**
 * A line diff of two texts: every line of `after` in order, each as unchanged, added, or (from `before`)
 * removed, from a longest-common-subsequence table. It is the redline between two versions of one draft, run in
 * the browser over the two strings the API sent, so no business rule is involved. Returns `null` when the two
 * texts differ over more than `MAX_DIFF_CELLS` table cells.
 */
export function diffLines(before: string, after: string): DiffLine[] | null {
  const a = lines(before);
  const b = lines(after);

  // Lines both texts start and end with need no table.
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start++;
  let endA = a.length;
  let endB = b.length;
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) {
    endA--;
    endB--;
  }
  const midA = a.slice(start, endA);
  const midB = b.slice(start, endB);
  const n = midA.length;
  const m = midB.length;
  if (n * m > MAX_DIFF_CELLS) return null;

  // table[i][j]: how many lines the tails midA[i..] and midB[j..] have in common.
  const width = m + 1;
  const table = new Uint32Array((n + 1) * width);
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      table[i * width + j] =
        midA[i] === midB[j]
          ? table[(i + 1) * width + j + 1]! + 1
          : Math.max(table[(i + 1) * width + j]!, table[i * width + j + 1]!);
    }
  }

  const result: DiffLine[] = a.slice(0, start).map((text) => ({ kind: "same", text }));
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (midA[i] === midB[j]) {
      result.push({ kind: "same", text: midA[i]! });
      i++;
      j++;
    } else if (table[(i + 1) * width + j]! >= table[i * width + j + 1]!) {
      result.push({ kind: "removed", text: midA[i]! });
      i++;
    } else {
      result.push({ kind: "added", text: midB[j]! });
      j++;
    }
  }
  for (; i < n; i++) result.push({ kind: "removed", text: midA[i]! });
  for (; j < m; j++) result.push({ kind: "added", text: midB[j]! });
  for (const text of a.slice(endA)) result.push({ kind: "same", text });
  return result;
}
