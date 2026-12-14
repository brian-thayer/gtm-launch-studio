/** "1 solution", "2 solutions": a count and its noun (a regular plural with an `s`). */
export const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? "" : "s"}`;
