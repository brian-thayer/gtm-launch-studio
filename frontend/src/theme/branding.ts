/**
 * The app's theme from the loaded catalog's visual identity (ADR-0008).
 *
 * `GET /api/branding` (open, so the login page has it) gives the catalog's colours by name, a gradient,
 * font stacks and image URLs. `themeFromBranding` maps the colour *roles* it knows onto the CSS variables
 * in `index.css`; anything else keeps its neutral default. The app is a light theme, so a role is used only
 * when it keeps the contrast its slot needs: a catalog whose `surface` is a dark slide colour doesn't turn
 * the page dark. This is presentation only; no business rule lives here.
 */
import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";
import type { Branding } from "@/api/types";

export const brandingQuery = {
  queryKey: ["branding"],
  queryFn: async () => unwrap(await api.GET("/api/branding")),
  staleTime: 5 * 60_000,
} as const;

/** The theme, or undefined while it loads (the neutral defaults show meanwhile). Never throws. */
export function useBranding(): Branding | undefined {
  return useQuery(brandingQuery).data;
}

const WHITE = "#FFFFFF";
const BLACK = "#000000";
/** WCAG AA for normal text. */
const AA = 4.5;

function channel(value: number): number {
  const c = value / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

/** WCAG relative luminance of a `#RRGGBB` colour (0 is black, 1 is white). */
export function luminance(hex: string): number {
  const n = Number.parseInt(hex.slice(1), 16);
  return (
    0.2126 * channel((n >> 16) & 255) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255)
  );
}

/** WCAG contrast ratio between two `#RRGGBB` colours, from 1 to 21. */
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

/** Black or white, whichever reads better on `hex`. */
export function readableOn(hex: string): string {
  return contrast(hex, WHITE) >= contrast(hex, BLACK) ? WHITE : BLACK;
}

const HEX = /^#[0-9A-Fa-f]{6}$/;

/** Each colour role, the CSS variables it sets, and when it may be used on a light page. */
const ROLES: ReadonlyArray<{
  role: string;
  vars: readonly string[];
  fits: (hex: string) => boolean;
  /** Also set this variable to black or white, whichever reads on the colour. */
  foreground?: string;
}> = [
  {
    role: "primary",
    vars: ["--primary", "--ring"],
    fits: canHoldText,
    foreground: "--primary-foreground",
  },
  {
    role: "danger",
    vars: ["--destructive"],
    fits: canHoldText,
    foreground: "--destructive-foreground",
  },
  { role: "success", vars: ["--success"], fits: canHoldText, foreground: "--success-foreground" },
  { role: "warning", vars: ["--warning"], fits: canHoldText, foreground: "--warning-foreground" },
  { role: "accent", vars: ["--brand-accent"], fits: () => true },
  { role: "dark", vars: ["--brand-dark"], fits: (hex) => contrast(hex, WHITE) >= AA },
  {
    role: "text",
    vars: ["--foreground", "--card-foreground", "--popover-foreground"],
    fits: (hex) => contrast(hex, WHITE) >= 7,
  },
  { role: "text_muted", vars: ["--muted-foreground"], fits: (hex) => contrast(hex, WHITE) >= AA },
  {
    role: "background",
    vars: ["--background", "--card", "--popover"],
    fits: (hex) => luminance(hex) >= 0.85,
  },
  {
    role: "surface",
    vars: ["--muted", "--secondary", "--accent"],
    fits: (hex) => luminance(hex) >= 0.7,
  },
  { role: "border", vars: ["--border", "--input"], fits: (hex) => luminance(hex) >= 0.6 },
];

/** A fill that black or white text can sit on at AA (every palette colour but the mid-tones). */
function canHoldText(hex: string): boolean {
  return contrast(hex, readableOn(hex)) >= AA;
}

const FONTS: Record<string, string> = {
  heading: "--brand-font-heading",
  body: "--brand-font-body",
  mono: "--brand-font-mono",
};

/** The CSS variables to set for `branding`. Pure: unknown roles are ignored, unfit colours skipped. */
export function themeFromBranding(branding: Branding): Record<string, string> {
  const vars: Record<string, string> = {};
  for (const { role, vars: targets, fits, foreground } of ROLES) {
    const hex = branding.colors[role];
    if (!hex || !HEX.test(hex) || !fits(hex)) continue;
    for (const target of targets) vars[target] = hex;
    if (foreground) vars[foreground] = readableOn(hex);
  }
  const stops = branding.gradient.filter((hex) => HEX.test(hex));
  if (stops.length >= 2) vars["--brand-gradient"] = `linear-gradient(90deg, ${stops.join(", ")})`;
  for (const [role, target] of Object.entries(FONTS)) {
    const stack = branding.fonts[role];
    if (stack) vars[target] = stack;
  }
  return vars;
}

/** Every variable the theme may set, so a new theme (a catalog reload) also clears the old one's. */
const MANAGED = [
  ...Object.values(FONTS),
  ...ROLES.flatMap((r) => (r.foreground ? [...r.vars, r.foreground] : r.vars)),
  "--brand-gradient",
];

/** Replace the theme's variables on `root` (inline styles override the `index.css` defaults). */
export function applyTheme(
  vars: Record<string, string>,
  root: HTMLElement = document.documentElement,
): void {
  for (const name of MANAGED) root.style.removeProperty(name);
  for (const [name, value] of Object.entries(vars)) root.style.setProperty(name, value);
}

/** Applies the catalog's theme to the document whenever it loads or changes. Render once, at the root. */
export function ThemeSync(): null {
  const branding = useBranding();
  useEffect(() => {
    if (branding) applyTheme(themeFromBranding(branding));
  }, [branding]);
  return null;
}
