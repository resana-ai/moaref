# Referral board, rewards and appeals

## Find a referral

Open **Referrals** and choose **Board**. The six columns show the oldest status changes first. Each column displays up to 12 cards and its own filtered count. Use its previous and next buttons independently. The list has filters for status, relationship, flags, owner, duplicate review, delivery and ordering.

Recruiters can search by a complete first or last name in Persian or Finglish. Encrypted name matching uses whole words. The board keeps the query out of the browser URL. Return from a referral with browser Back or the **Status board** breadcrumb to recover the search, page of each column, scroll position and focus. The position is held briefly in the current tab and scoped to the account and organisation. A full reload starts a fresh board. If another reviewer has moved that referral, the board shows the current results.

Open the card menu with a keyboard or drag the card to a permitted stage. A received referral can enter review. Review can move to interview or offer. An interview can move to offer. Record a hire with its date or a rejection with its reason on the referral detail.

## Understand your receipt

Employees can open **My referrals → Rewards**. Expand **Reward receipt** for the qualifying milestone, expected eligibility date, calculation and next step. The receipt uses the recorded base amount, winning campaign multiplier or bonus, original total and any adjusted current amount. A missing historical calculation is marked unavailable. Eligibility can depend on the end of probation, confirmation of a hire or an HR date. Payroll confirms the payment separately.

The receipt links to the same employee's referral. Its reward links back to that receipt. The public job view contains no payroll data. The portal does not expose internal hold notes, reviewer identifiers, or other employees’ amounts.

## Submit evidence and review a decision

Open the referral and select **File an appeal**. Each credit, reward amount or rejection decision can be disputed once within 30 days. Supply an explanation between 10 and 2,000 characters. An optional supporting note can contain up to 4,000 characters. **Attach a text file** imports UTF-8 text from a .txt file up to 16,000 bytes. Check and edit the text before sending. File names, paths and binary data stay on the device. Omit contact details, account numbers and other people's personal information.

If the connection times out, keep the dialog open and submit the same form again. It reuses the same submission key. Reopening the referral also shows whether the submission succeeded. The receipt shows its target review date while open. HR opens **Appeals**, expands the explanation and chooses **Decide** to uphold or dismiss the request with a reason. The employee can see the decision, time and reason on the referral. The status and amount on the underlying reward reflect the applicable workflow. An upheld amount dispute still needs an HR correction.

## API and deployment notes

| Request                               | Behaviour                                                                                                                                                                                                                                                     |
| ------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /v1/referrals`                   | Supply one status, `limit=12`, `sort=days_in_status`, an optional complete-name `q`, and the returned cursor for that column.                                                                                                                                 |
| `GET /v1/me/rewards`                  | Returns the logged-in employee’s rewards, totals and points. Each reward includes `receipt`, `eligible_at` and `can_appeal_rejection`. API amounts use integer rials. The UI displays toman.                                                                  |
| `GET /v1/me/referrals/{referral_id}`  | Includes the employee’s available appeal subjects and prior appeals, target dates and outcomes. Other members receive 404.                                                                                                                                    |
| `POST /v1/me/appeals`                 | Provide a fresh `Idempotency-Key`, a subject, explanation in `body`, and optional `supporting_info`. Supply `referral_id` for credit and `reward_id` for reward disputes. If both are sent they must agree. Retry an identical request with the original key. |
| `GET /v1/appeals?status=open`         | HR queue with submitted evidence and review targets.                                                                                                                                                                                                          |
| `POST /v1/appeals/{appeal_id}/decide` | A human HR reviewer other than the submitter sends `decision` and `reason`. A second decision is refused.                                                                                                                                                     |

Apply Alembic migration `0006` before starting the new API. `MOAREF_APPEAL_REVIEW_DAYS` accepts 1 to 30 calendar days, default 7. The date uses the Tehran calendar. It is a review target and does not automatically resolve a dispute. The creation date and configured interval determine the target for older open appeals without a stored date. New appeals retain their original target across configuration changes.

Supporting text is encrypted using the tenant's field cipher. A member's data export includes their appeals. Erasure removes their explanation, evidence and decision text from appeal records. The ledger identifiers and decision status remain.
