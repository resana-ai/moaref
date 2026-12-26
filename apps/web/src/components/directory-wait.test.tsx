import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { checkDirectory, DirectoryLimit, onlyDirectoryLimit } from "@/lib/directory-limit";
import { renderUI } from "@/test/intl";
import { DirectoryWait } from "./directory-wait";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("@/i18n/navigation", () => ({ useRouter: () => ({ refresh }) }));

afterEach(() => {
  vi.useRealTimers();
  refresh.mockClear();
});

describe("Jobs and suggestions share the team's read limit", () => {
  it.each([
    ["en", "Try again in 2 seconds.", "Retry this page"],
    ["fa", "پس از ۲ ثانیه دوباره تلاش کنید.", "بارگیری دوبارهٔ صفحه"],
  ] as const)("allows only manual retry after the advertised delay in %s", (locale, wait, label) => {
    vi.useFakeTimers({ toFake: ["performance", "setInterval", "clearInterval"] });
    const result = { response: new Response(null, { status: 429, headers: { "Retry-After": "2" } }) };
    expect(() => checkDirectory(result)).toThrow(DirectoryLimit);
    const limited = new DirectoryLimit(result.response.headers);
    expect(onlyDirectoryLimit(limited)).toBe(limited);
    expect(limited.seconds).toBe(2);
    renderUI(<DirectoryWait seconds={limited.seconds} />, locale);
    const button = screen.getByRole("button", { name: label });
    expect(screen.getByRole("timer")).toHaveTextContent(wait);
    expect(button).toBeDisabled();
    fireEvent.click(button);
    act(() => vi.advanceTimersByTime(1_999));
    expect(button).toBeDisabled();
    act(() => vi.advanceTimersByTime(1));
    expect(button).toBeEnabled();
    expect(refresh).not.toHaveBeenCalled();
    fireEvent.click(button);
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(refresh).toHaveBeenCalledWith();
  });

  it.each(["bad-hint", "-4", "0", "1.25", "1000000"])("uses one read window on %s", (value) => {
    expect(new DirectoryLimit(new Headers({ "Retry-After": value })).seconds).toBe(60);
  });

  it("leaves session, permission, validation and service failures to their own handlers", () => {
    for (const status of [200, 401, 403, 404, 422, 502]) {
      const item = { response: new Response(null, { status }) };
      expect(checkDirectory(item)).toBe(item);
    }
    const other = new Error("ordinary failure");
    expect(() => onlyDirectoryLimit(other)).toThrow(other);
  });
});
