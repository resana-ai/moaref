export const lanes = [
  { id: "submitted", tone: "info", moves: ["in_review"] },
  { id: "in_review", tone: "info", moves: ["interviewing", "offer"] },
  { id: "interviewing", tone: "product", moves: ["offer"] },
  { id: "offer", tone: "product", moves: [] },
  { id: "hired", tone: "success", moves: [] },
  { id: "not_selected", tone: "neutral", moves: [] },
] as const;

export type Lane = (typeof lanes)[number]["id"];
export type Cursors = Partial<Record<Lane, string[]>>;
export const pageSize = 12;
