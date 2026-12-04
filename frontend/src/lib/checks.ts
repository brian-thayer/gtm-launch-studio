/**
 * Reads a draft's stored `checks` JSON (`GET .../assets/{key}`), which the API sends as an untyped object.
 * The backend computed every result (S34, `services/generation.py`); this only gives the parts a type, so a
 * missing or odd field is read as empty instead of breaking the viewer. It decides nothing.
 */

export interface UnknownCitation {
  fact_id: string;
  path: string;
  claim: string;
}

export interface UncitedClaim {
  path: string;
  claim: string;
}

export interface BrandFinding {
  rule: string;
  matched: string;
  suggestion: string;
  claim: string;
  path: string;
}

export interface StructureFinding {
  rule: string;
  path: string;
  claim: string;
}

export interface DraftChecks {
  grounding: { ok: boolean; unknownIds: UnknownCitation[]; uncitedClaims: UncitedClaim[] };
  brand: { ok: boolean; hard: BrandFinding[]; soft: BrandFinding[] };
  /** Only a deck or a battlecard has a structure check (S34b); `null` for every other draft. */
  structure: { ok: boolean; findings: StructureFinding[] } | null;
}

type Json = Record<string, unknown>;

const isObject = (value: unknown): value is Json =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const text = (item: Json, key: string): string =>
  typeof item[key] === "string" ? (item[key] as string) : "";

function list<T>(section: Json, key: string, read: (item: Json) => T): T[] {
  const items = section[key];
  return Array.isArray(items) ? items.filter(isObject).map(read) : [];
}

const finding = (item: Json): BrandFinding => ({
  rule: text(item, "rule"),
  matched: text(item, "matched"),
  suggestion: text(item, "suggestion"),
  claim: text(item, "claim"),
  path: text(item, "path"),
});

/** A draft stored without a grounding or brand result reads as not passing (nothing proved it). */
export function readChecks(checks: Json): DraftChecks {
  const grounding = isObject(checks.grounding) ? checks.grounding : {};
  const brand = isObject(checks.brand) ? checks.brand : {};
  const structure = isObject(checks.structure) ? checks.structure : null;
  return {
    structure: structure && {
      ok: structure.ok === true,
      findings: list(structure, "findings", (item) => ({
        rule: text(item, "rule"),
        path: text(item, "path"),
        claim: text(item, "claim"),
      })),
    },
    grounding: {
      ok: grounding.ok === true,
      unknownIds: list(grounding, "unknown_ids", (item) => ({
        fact_id: text(item, "fact_id"),
        path: text(item, "path"),
        claim: text(item, "claim"),
      })),
      uncitedClaims: list(grounding, "uncited_claims", (item) => ({
        path: text(item, "path"),
        claim: text(item, "claim"),
      })),
    },
    brand: {
      ok: brand.ok === true,
      hard: list(brand, "hard", finding),
      soft: list(brand, "soft", finding),
    },
  };
}
