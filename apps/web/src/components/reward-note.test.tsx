import { fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { expect, it } from "vitest";
import { RewardNote } from "./reward-note";

it("says a reward typed in Persian digits in words and warns about a lost million", () => {
  render(
    <NextIntlClientProvider locale="fa" messages={{}}>
      <form>
        <input name="amount_toman" aria-label="مبلغ" />
        <RewardNote name="amount_toman" />
      </form>
    </NextIntlClientProvider>,
  );
  const input = screen.getByLabelText("مبلغ");
  fireEvent.input(input, { target: { value: "۵۰۰۰۰۰۰" } });
  expect(screen.getByText("۵ میلیون تومان برای هر استخدام")).toBeTruthy();
  expect(screen.queryByText(/خیلی کم/)).toBeNull();
  fireEvent.input(input, { target: { value: "۵" } });
  expect(screen.getByText(/خیلی کم/)).toBeTruthy();
});
