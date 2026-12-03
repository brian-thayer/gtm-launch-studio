// Node types for this test only: it reads the real catalog's palette from disk (see the end of the file).
/// <reference types="node" />
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import type { Branding } from "@/api/types";
import { brandedTheme, emptyBranding } from "@/test/fixtures";
import { applyTheme, contrast, readableOn, themeFromBranding } from "./branding";

const theme = (colors: Record<string, string>, extra: Partial<Branding> = {}) =>
  themeFromBranding({ ...emptyBranding, colors, ...extra });

describe("contrast helpers", () => {
  it("measures WCAG contrast", () => {
    expect(contrast("#000000", "#FFFFFF")).toBeCloseTo(21, 1);
    expect(contrast("#777777", "#777777")).toBe(1);
  });

  it("picks the more readable of black and white", () => {
    expect(readableOn("#1E1030")).toBe("#FFFFFF");
    expect(readableOn("#F1EEF6")).toBe("#000000");
  });
});

describe("themeFromBranding", () => {
  it("is empty for an empty theme, so the neutral defaults stay", () => {
    expect(themeFromBranding(emptyBranding)).toEqual({});
  });

  it("maps roles to tokens, with a readable foreground on fills", () => {
    const vars = themeFromBranding(brandedTheme);
    expect(vars).toMatchObject({
      "--primary": "#5A2D91",
      "--ring": "#5A2D91",
      "--primary-foreground": "#FFFFFF",
      "--brand-accent": "#C0397A",
      "--brand-dark": "#1E1030",
      "--muted": "#F1EEF6",
      "--accent": "#F1EEF6",
      "--brand-gradient": "linear-gradient(90deg, #5A2D91, #F0A080)",
      "--brand-font-heading": "Montserrat, sans-serif",
      "--brand-font-body": "Roboto, sans-serif",
    });
    expect(vars).not.toHaveProperty("--brand-font-mono");
  });

  it("ignores names it doesn't know and values that aren't hex", () => {
    expect(theme({ peach: "#FFA68C", primary: "purple" })).toEqual({});
  });

  it("keeps the page light: dark surfaces, backgrounds and borders are skipped", () => {
    // Like the demo catalog, whose surface is a dark slide colour.
    const vars = theme({ surface: "#241F33", background: "#16141F", border: "#333333" });
    expect(vars).toEqual({});
  });

  it("skips text colours too light to read on white", () => {
    expect(theme({ text: "#888888", text_muted: "#BBBBBB" })).toEqual({});
    expect(theme({ text: "#111111", text_muted: "#555555" })).toMatchObject({
      "--foreground": "#111111",
      "--muted-foreground": "#555555",
    });
  });

  it("needs at least two gradient stops", () => {
    expect(theme({}, { gradient: ["#5A2D91"] })).toEqual({});
  });
});

describe("applyTheme", () => {
  it("sets the variables and clears the ones a previous theme set", () => {
    const root = document.createElement("div");
    applyTheme({ "--primary": "#5A2D91", "--brand-gradient": "x" }, root);
    expect(root.style.getPropertyValue("--primary")).toBe("#5A2D91");
    applyTheme({ "--muted": "#F1EEF6" }, root);
    expect(root.style.getPropertyValue("--primary")).toBe("");
    expect(root.style.getPropertyValue("--brand-gradient")).toBe("");
    expect(root.style.getPropertyValue("--muted")).toBe("#F1EEF6");
  });
});

// The real catalog's palette, read from the file so no brand colour is copied into code. Skipped when the
// frontend is checked out without the catalog.
const VISUAL = resolve(process.cwd(), "..", "gtm_catalog", "brand", "visual.yaml");

describe.skipIf(!existsSync(VISUAL))("the real catalog's palette", () => {
  const colors = Object.fromEntries(
    [...readFileSync(VISUAL, "utf8").matchAll(/^ {2}(\w+):\s*"(#[0-9A-Fa-f]{6})"/gm)].map((m) => [
      m[1],
      m[2],
    ]),
  );

  it("fills every token the app needs", () => {
    const vars = theme(colors);
    for (const token of [
      "--primary",
      "--destructive",
      "--success",
      "--warning",
      "--foreground",
      "--muted-foreground",
      "--background",
      "--muted",
      "--border",
    ]) {
      expect(vars, token).toHaveProperty(token);
    }
  });

  it("reaches WCAG AA for text on primary, danger, success and warning fills", () => {
    const vars = theme(colors);
    for (const [fill, text] of [
      ["--primary", "--primary-foreground"],
      ["--destructive", "--destructive-foreground"],
      ["--success", "--success-foreground"],
      ["--warning", "--warning-foreground"],
    ] as const) {
      expect(contrast(vars[fill]!, vars[text]!), fill).toBeGreaterThanOrEqual(4.5);
    }
    expect(contrast(vars["--muted-foreground"]!, vars["--background"]!)).toBeGreaterThanOrEqual(
      4.5,
    );
    expect(contrast(vars["--primary"]!, vars["--background"]!)).toBeGreaterThanOrEqual(4.5);
  });
});
