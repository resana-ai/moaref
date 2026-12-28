# Architecture decision records

| #                                                 | Decision                                                                                | Status                     |
| ------------------------------------------------- | --------------------------------------------------------------------------------------- | -------------------------- |
| [0001](0001-record-architecture-decisions.md)     | Record architecture decisions                                                           | accepted                   |
| [0002](0002-vendored-platform-packages.md)        | Vendor `@resana/ui` and `resana-service` until they are published                       | accepted                   |
| [0003](0003-typescript-7-and-classic-tooling.md)  | TypeScript 7 for the apps, 6.0 only inside lint and codegen tools                       | accepted                   |
| [0004](0004-migrations-inside-the-api-package.md) | Alembic migrations ship inside the API package                                          | accepted                   |
| [0005](0005-session-gate-in-next-proxy.md)        | The session gate lives in `src/proxy.ts`; the browser never sees a token                | accepted                   |
| [0006](0006-in-process-core-stand-in.md)          | An in-process stand-in for Resana Core in dev, compose and tests                        | superseded                 |
| [0007](0007-persian-first-locale.md)              | Persian first: no Accept-Language redirect                                              | accepted                   |
| [0008](0008-lean-runtime-images.md)               | Lean runtime images                                                                     | accepted                   |
| [0009](0009-python-services.md)                   | Python services, not Go                                                                 | accepted                   |
| [0010](0010-link-events-in-postgres.md)           | Link events in PostgreSQL through a Valkey buffer, ClickHouse later                     | accepted                   |
| [0011](0011-resumes-in-core-files.md)             | Résumés live in Core's files service, not in a Moaref bucket                            | accepted                   |
| [0012](0012-bot-in-the-api.md)                    | Bot conversations run in the API, not in moaref-share                                   | superseded by 0016         |
| [0013](0013-derived-link-tokens.md)               | Single-use link tokens are derived, not stored                                          | accepted                   |
| [0014](0014-demo-data-through-the-api.md)         | Demo data goes through the API                                                          | accepted                   |
| [0015](0015-ai-through-core.md)                   | AI drafts come from Resana Core's AI layer; rules decide what is shown                  | accepted                   |
| [0016](0016-bots-through-core-connections.md)     | Bots are the organisation's own, connected through Resana Core                          | accepted                   |
| [0017](0017-tombstones-and-partner-events.md)     | Erasures and closures leave tombstones; partner events follow the partners' contracts   | accepted                   |
| [0018](0018-mcp-through-cores-gateway.md)         | Agents reach Moaref's MCP tools through Core; a person approves what leaves their hands | accepted                   |
| [0019](0019-resana-hire-stack.md)                 | Moaref joins the Resana Hire Stack (Tier A)                                             | superseded in part by 0020 |
| [0020](0020-features-that-need-the-old-core.md)   | What needs the old Core stays behind a setting that is off; the stack runs on Core v2   | accepted                   |
