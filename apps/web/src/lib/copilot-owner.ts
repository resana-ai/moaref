/** Tab history belongs to one signed-in identity in one permission context. */
type Scope = {
  id: string;
  org_id: string | null;
  scopes: string[];
  relations: string[];
  roles?: string[];
};

export function copilotOwner(me: Scope): string {
  return JSON.stringify([
    me.id,
    me.org_id,
    [...me.scopes].sort(),
    [...me.relations].sort(),
    [...(me.roles ?? [])].sort(),
  ]);
}
