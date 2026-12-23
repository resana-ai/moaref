/** The jobs and programs endpoints share the organization's fixed read window. */
export class DirectoryLimit extends Error {
  readonly seconds: number;
  readonly request: string;

  constructor(headers: Headers) {
    super("Directory temporarily limited");
    const value = headers.get("retry-after")?.trim();
    this.seconds = value && /^[1-9]\d{0,3}$/.test(value) ? Number(value) : 60;
    this.request = headers.get("x-request-id") ?? headers.get("date") ?? String(this.seconds);
  }
}

export function checkDirectory<T extends { response: Response }>(result: T): T {
  if (result.response.status === 429) throw new DirectoryLimit(result.response.headers);
  return result;
}

export function onlyDirectoryLimit(error: unknown): DirectoryLimit {
  if (error instanceof DirectoryLimit) return error;
  throw error;
}
