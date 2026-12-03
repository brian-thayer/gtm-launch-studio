/**
 * The tier a "Use [tier]" button may set from a recommendation: only one the loaded catalog has, and not the
 * tier that is already set (it needs no button). `null` when there is nothing to offer.
 */
export function usableTier(
  recommendedTier: string | undefined,
  currentTier: string | null,
  tiers: { key: string }[],
): string | null {
  return recommendedTier &&
    recommendedTier !== currentTier &&
    tiers.some((tier) => tier.key === recommendedTier)
    ? recommendedTier
    : null;
}
