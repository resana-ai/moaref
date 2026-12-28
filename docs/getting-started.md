# Moaref · Create a program

[README](../README.md) · [Interactive guide](explore.html) · [API and tools](../apps/web/public/reference/index.html) · [Agent permissions](agent-actions.md)

Create a referral program, give employees a personal link and follow each application through review and reward approval.

> **راهنمای فارسی**
> برنامهٔ معرفی را تعریف کنید، پیوند شخصی بسازید و مسیر هر معرفی را تا بررسی و تأیید پاداش ببینید. فایل [راهنمای تعاملی](explore.html) را از پوشهٔ پروژه در مرورگر باز کنید و «فارسی» را انتخاب کنید.

## Install for development

Use Docker with Compose v2.22 or newer and Make. This development stack bundles Core. Give it its own ports and data volumes.

```sh
make dev
```

Leave this terminal open. The [web app](http://localhost:3000), API on 8000, share service on 8081 and [Core](http://localhost:8080) serve different audiences. Sign in with an isolated test account. [Mailpit](http://localhost:8025) holds development messages. Use `docker compose ps` to see startup progress.

For a populated demonstration, install the locked dependencies and run `make seed-demo` from a second terminal against an isolated development database. Sign in separately as an administrator, employee and approver using the [role guide](../DEVELOPMENT.md#quick-start). Avoid using seeded credentials outside this environment.

Use Ctrl+C to end watch mode and `docker compose stop` to retain the development data.

## Follow one referral to a decision

1. As a program administrator, set eligibility and reward terms. Create a role manually or import a reviewed CSV. Reopen the draft before publishing it.
2. Sign in as an employee and copy the referral link. Open it in a new browser profile so the applicant sees the public experience without the employee session.
3. Submit a fictional application, review its recorded source and check the employee view. The hiring manager should see the role and appropriate applicant details without private reward administration.
4. If the hire becomes eligible, inspect the reward calculation with a separate approver. Keep payroll export and payment authorization separate from accepting the candidate.

<details>
<summary>See the dark-mode interface</summary>

![Moaref employee referral portal in dark mode](images/resana-dark.png)

</details>

## System design

```mermaid
flowchart LR
    Admin["Program admin"] --> Panel["Web · 3000"]
    Employee["Referrer"] --> Panel
    Panel --> API["Moaref API · 8000"]
    Applicant["Friend"] --> Share["Share service · 8081"]
    Share --> API
    API --> Core["Core sign-in and permissions"]
    API --> Data[("Programs, jobs and referrals")]
    Data --> Worker["Eligibility and reward jobs"]
    Worker --> Review["Independent approval"]
    Review --> Payroll["Payroll batch"]
```

The share service resolves a personal link to a campaign. A referral has its own identity, source and review history. Evidence of a hire enters the reward rules independently. An approver can inspect the result before it appears in payroll. A previously issued export is not proof of payment.

## Connect to Core

Read [the registration](../deploy/resana/product.yaml) to check the browser callback, API audience, tools, scopes and events. The web origin, the service URL seen by Core and the Core URL seen by the service are separate settings. Verify every URL from the process that uses it. A server running inside a container resolves `localhost` to itself.

The development stack already includes a Core instance. When connecting to a shared one, register matching web and API addresses and select the same workspace as the recruiting product. A referral link identifies a source. It never grants access to another team’s review notes.

## Follow a request

Open [the local walkthrough](explore.html) from the checkout. Choose **System design** to inspect the sign-in, API, storage and agent boundaries. In **Reference**, select a category, then press `/` to search. Follow a result to inspect its exact parameters and response. A listed operation can require an active installation, a particular role or separate provider configuration.

| Observation                                          | First check                                                                                                                         |
| ---------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| The app opens but sign-in returns to the wrong place | Compare the public issuer and exact callback with [the registration](../deploy/resana/product.yaml). Check the port and scheme.     |
| A record is missing                                  | Check the owning account, workspace, date range, status filters and visibility. Confirm the same user can open the original record. |
| The assistant cannot perform a task                  | Check the [action policy](agent-actions.md), enabled tools and granted scopes. Preserve the draft if a provider is unavailable.     |
| A response was interrupted                           | Reopen the record to check its status. Compare the action and receipt before repeating anything that can create a second request.   |

## Related guides

- [Employee receipts](employee-receipts.md)
- [Search and filters](workspace-search.md)
- [Integration requests](integration-requests.md)
