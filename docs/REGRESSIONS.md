# Regressions

Every problem found in play (the operator's, a tester's, or a live run's) and the test that keeps it fixed. A fix is
not done until its row names a test that fails without it. **Missing** rows are the backlog; the operator asked
(2026-11-25) for every problem to have a test and for the live suite to go well past four scenarios.

Kinds: **unit** (pytest / vitest), **contract** (a `contract/*-cases.json` both editions run), **story** (Storybook
play test), **live** (`client/e2e/*.live.spec.ts` against a running instance), **db** (a live step that reads back
what was saved, not only what the page shows).

## Turns and saving

| Problem (who, when) | Fix | Test | Kind |
|---|---|---|---|
| A whole session's narrator replies were never saved; the page stopped its own server turn at the seat's line (Konnor, prod, 2026-11-25) | 214382c | `SavePlain_test`; the seat-stop and Stop-keeps-what-was-written paths: **missing** (server: a cancelled turn saves its text; client: the seat stop fires once and the list is read again) | unit |
| A server-saved narration the seat cut emptied sent an empty `saved`; the page kept nothing | 214382c | `SavePlain_test` | unit |
| Stop broke continuity (Konnor, 2026-11-25) | 214382c | **missing**: a cancelled server turn saves its text so far | unit, live |
| An action and a GM message in one turn forked the conversation (operator, 2026-11-25) | 46c0992 | `NewestBelow_test` (server); the client `append`: **missing** | unit, live |
| "The model stopped mid-reply" for a turn that timed out queued behind another (build60 live) | d77f7b1, 978e384 | lite `generateExtras.test`; the server wording: **missing** | unit |
| Line labels asked twenty at once at a round's end held the seat's save (build60 live) | 6847c3a | **missing**: labels go one at a time through the queue | unit |
| The next line went in while the GM's fight line was still being worked out (build62 live, GM seat) | 48a1aca | **missing**: the chat log is `aria-busy` while a round runs; the live spec's `settled()` waits on it | unit, live |

## Fights, rolls and mechanics

| Problem | Fix | Test | Kind |
|---|---|---|---|
| The drowned thing came out friendly: the saved line opens with its speaker's name (build60 live) | 954a72b | `NpcAuthor_test` | unit |
| The VTT refused every combat turn ("no rules pack") and the round turned over with no one acting | 954a72b | `CombatTurn_test`; the page answering a refused turn: **missing** | unit |
| A combat check failed on an attitude given as a record | 17de098 | `CombatTurn_test` | unit |
| A fight never checked / a roll never fired for a line sent before the account had models (Konnor) | endpoints copied | **missing**: an account with no endpoints is told so before play, never a silent no-op | live |
| "The combat decision was dumb" (Konnor, 2026-11-25) | **open** | **missing** | live |
| A model's reply that rolled dice itself | Mechanics.py | `Mechanics_test`, `EP_AI_test` | unit |

## Lines, labels and names

| Problem | Fix | Test | Kind |
|---|---|---|---|
| "She set down her cup" wasn't tagged as an action; near-names, possessives, pronouns (operator, build60) | ba0f457, de183f2 | `action_lines` cases, `Reformat_test`, `LineLabels_test` | contract, unit |
| A screen block was split and flattened; speech aimed at the wrong person; a quote cut by its tag (operator, build60) | aa5408f | `ActionLines_test`, `Reformat_test`, story `AScreenBlock` | unit, story |
| NPCs named before the party learned their name (Konnor: "Mags Thornbury") | 6bdd303, 94d7fc9, 5f48e9e, 46c0992 | `naming-cases.json`, `Naming_test`, `NamingFor_test`, story `AStrangerByDescription` | contract, unit, story |
| The chat's own companions read as strangers | 46c0992 | `NamingFor_test` | unit |

## Maps and scenes

| Problem | Fix | Test | Kind |
|---|---|---|---|
| Halloway House's scene map showed the whole town (operator) | data repair | **missing**: VTT's map play script (its plan, 2026-11-25) | VTT |
| Random location banners (operator) | chat.banner_scene_id, MapStep.banner_due | `MapStep_test`; the scene not changing on a turn where no one moved: **missing** (VTT fixture) | unit, VTT |
| A refused VTT move fell back to the wiki's, moving the place but not the token | 46c0992 | `MovePerson_test` | unit |
| "Maps are still completely fucked" (operator, 2026-11-25) | VTT's map testing framework | **missing** (VTT phases 1–4) | VTT |

## Campaigns, accounts and the page

| Problem | Fix | Test | Kind |
|---|---|---|---|
| The campaign list showed the campaign's name, not the character and the player's title | 02c09e9 | `CampaignEntry` stories, `scenarios.test` | story, unit |
| No type-the-name delete for a campaign | 02c09e9 | `CampaignEntry` stories | story |
| A duplicate Missing Merchant after an update | wiki fdd821d | wiki's own tests | wiki |
| After starting, the scenario list showed for seconds before the chat (operator, 2026-11-25) | 46c0992 | story `LoadingTheCampaign`; the sheet waiting for the chat page: **missing** | story, unit |
| Feedback buttons were only in the "…" menu (operator, 2026-11-25) | 46c0992 | `MessageItem.test` | unit |
| Picking the Rogue named the campaign "Game Master": the play was saved only after the opening's model call (operator, 2026-11-25) | f8a5a46 | **missing**: the play exists as soon as the chat does | unit |
| A start died after its banner (an empty opening line refused) and left a campaign that wouldn't open (operator, 2026-11-25: "That half creation is a fucking problem") | pending | **missing**: a failed start leaves no chat and no playthrough; a chat holding only its banner writes its opening when opened | unit, live |
| The "…" menu under NPC dialogue did nothing (Konnor): the lines were unsaved stream text | 214382c | **missing**: every row's menu acts on a saved message | live, db |
| Cross-site sign-in refused on rpg.zephyrex.ai (env still .ca) | Infra env | **missing**: live sign-in from outside reaches Authentik | live |
| New accounts on prod have no model endpoints (Konnor) | copied by hand | **missing** | live |
| Storybook didn't build (vtt-play's TypeScript) | 923ab5a | `storybook build` in the gate: **missing** | gate |
| Story a11y failures (list headers, unnamed dialog) | 3158061 | the stories' play tests, under `test-storybook`: not in the gate yet | story |

## The live suite to come

Each scenario plays a seeded campaign through the real page and, after every step, reads the database
(`chat_messages`, encounters, rolls) as well as the page. One spec per row:

1. A narration that reaches the seat's own line: the part before it is saved, the next turn reads it.
2. Stop mid-reply: what was written is saved and shown; the next turn follows it.
3. An action, then a GM question while the round runs: one branch, in order.
4. An NPC the party hasn't met: shown and prompted by description; named once said in the story.
5. A fight started by the GM's line, and one started by the player's attack: the right sides, the VTT's order, a roll each turn.
6. A skill test from a player's action: a roll line saved.
7. An account with no models: told so before play, nothing silently dropped.
8. Starting a scenario: the sheet goes straight to the chat, step 5 shown.
9. The feedback buttons and the "…" menu on a saved NPC line: each acts on that message.
10. The existing four (GM seat and player seat, multi-actor on and off).
