import { describe, expect, it } from "vitest";
import { formatDateTime, relativeTime } from "./time";

describe("formatDateTime", () => {
  // Built from local fields, so the test holds in any time zone.
  it.each([
    [new Date(2026, 1, 12, 14, 30), "12 Feb 2026, 14:30"],
    [new Date(2026, 8, 3, 9, 5), "3 Sep 2026, 09:05"],
    [new Date(2025, 11, 31, 23, 59), "31 Dec 2025, 23:59"],
  ])("%s reads %j", (date, expected) => {
    expect(formatDateTime(date.toISOString())).toBe(expected);
  });
});

const NOW = Date.UTC(2026, 10, 25, 12, 0, 0);
const ago = (seconds: number) => new Date(NOW - seconds * 1000).toISOString();

describe("relativeTime", () => {
  it.each([
    [0, "now"],
    [30, "30 seconds ago"],
    [300, "5 minutes ago"],
    [2 * 3_600, "2 hours ago"],
    [86_400, "yesterday"],
    [3 * 86_400, "3 days ago"],
    [60 * 86_400, "2 months ago"],
    [-3_600, "in 1 hour"],
  ])("%d seconds ago reads %j", (seconds, expected) => {
    expect(relativeTime(ago(seconds), NOW)).toBe(expected);
  });
});
