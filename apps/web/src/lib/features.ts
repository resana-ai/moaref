/**
 * Features that need the old Core (ADR 0020) are off unless the deployment turns them on. Read at
 * request time, never at build time, so one image serves both.
 */
export function companionEnabled(): boolean {
  return process.env.MOAREF_COMPANION === "true";
}
