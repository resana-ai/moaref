/** Product relations of the signed-in person on the active organisation (from GET /v1/me). */
type Who = { roles?: readonly string[] | null; member?: { status: string } | null };

const has = (who: Who, ...roles: string[]) => roles.some((r) => who.roles?.includes(r));

export const isAdmin = (who: Who) => has(who, "owner", "admin");
export const isProgramAdmin = (who: Who) => has(who, "owner", "admin", "moaref_program_admin");
export const isRecruiter = (who: Who) => isProgramAdmin(who) || has(who, "recruiter");
export const isApprover = (who: Who) => has(who, "moaref_reward_approver");
export const isManager = (who: Who) => has(who, "hiring_manager");
/** Anyone who uses the HR panel (sees referrals, rewards or reports). */
export const isStaff = (who: Who) => isRecruiter(who) || isApprover(who) || isManager(who);
/** An active member of the referral program (the employee portal). */
export const isMember = (who: Who) => who.member?.status === "active";
