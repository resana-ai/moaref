/** Keep the user's filters if the only invalid parameter is the page cursor. */
export function invalidPageToken(error: unknown): boolean {
  if (!error || typeof error !== "object") return false;
  if ("code" in error && error.code === "invalid_cursor") return true;
  if (!("errors" in error) || !Array.isArray(error.errors) || !error.errors.length) return false;
  return error.errors.every((issue: unknown) =>
    Boolean(
      issue &&
      typeof issue === "object" &&
      "loc" in issue &&
      Array.isArray(issue.loc) &&
      issue.loc.length === 2 &&
      issue.loc[0] === "query" &&
      issue.loc[1] === "cursor",
    ),
  );
}
