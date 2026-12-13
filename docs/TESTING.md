# Live play testing

How a build is shown to play right, from the operator's rulings of 2026-12-13. Before then the live suite ran one
small script (3 of the Tavern Start matrix's 55 forks), its fault checks reused the app's own guards, and nobody read
the transcripts. Play the operator found broken in minutes passed every run:

- a line credited to the wrong speaker;
- a meltdown of a fake roll, then a roll on the wrong character, then a meta narration;
- Mira speaking in a place the seat had gone to alone;
- a failed lockpick narrated as the lock opening.

> "So your tests were a facade." "If you don't read the chat logs how do you expect to find decision model or
> continuity problems?" (the operator, 2026-12-13)

## 1. Run the whole matrix, every time

- **Scope:** a test run of a build is the full Tavern Start matrix (every `client/e2e/scenarios/the-tavern-start*.json`
  and every fork), plus the other scenario scripts when the change touches them.
  - Never a single script and never a subset chosen to save time. A run cut short by a time limit is not a pass; it is
    run again.
- **Size:** the matrix holds at least 50 forks (71 at 2026-12-13). Every new problem adds a fork or a check (section 5).
- **Paths it must cover,** each with its own scripts and forks:
  - every seat kind: pregens, an NPC as the seat, and custom characters made each way (described, new, freeform);
  - GM mode, GM hooks, and switching between seats and the GM mid-run;
  - completely chaotic play, of the kind the operator plays by hand:
    - threats, theft, arson, assault, storming out alone;
    - derailing the mission, betraying the party, abandoning or failing the job;
  - party splits:
    - the seat leaving alone;
    - the party splitting two or more ways, with the seat switched between the halves;
    - calling to someone who isn't there;
  - just-in-time creation: people met in the scene, places the player names, and items taken, bought or found;
  - failed rolls with the player pushing on;
  - fights, including against allies and the watch.
- **Lanes:** two lanes at most, judged by per-turn latency: the median gap between a seat line and the next story
  line. If it more than doubles against a single lane, drop to one.

## 2. Checks read the truth, never the app's own answer

- A check reads the world from the wiki and the VTT (who is where, what a person carries, which people and places
  exist, what a roll came to), never from the guard or decision the app used. A check that calls the code under test
  can only agree with it.
- What the spec checks for each turn (`client/e2e/scenarios.live.spec.ts`):
  - **Decisions:** each model decision is held to the turn's `expect`. A mismatch is asked again three times.
  - **`elsewhere`:** no one speaks or acts from a place the seat is not.
  - **`made_place`:** the place exists once, inside its parent, and the seat is at it.
  - **`made_person`:** the turn made a person of the campaign whose name holds one of the given words.
  - **`made_item`:** the seat's wiki inventory holds the item.
  - **`together`:** these people are at the seat's place.
  - **`apart`:** these people are not at the seat's place.
  - **The record:** roll outcomes are stated before the roll, and there is no fork with the seat's own line on one
    side.
- These checks catch only what someone thought to encode. They don't replace reading (section 3).

## 3. Read every transcript in full

- **What the spec writes:** every run writes `transcript-<script>.md` beside its JSON report, pass or fail. It holds:
  - the turns played, with what each expected and got;
  - every saved line on every branch, in the order written, with its speaker, channel, parent and swipes;
  - every model decision with its top scored options, between the lines it came between.
- **Hand-played chats:** the operator's own play is audited the same way, from a dump of the chat's lines and
  decisions in that format, read from the instance's database. Keep each decision to its choices and their certainty,
  so a long chat stays readable.
- **Who reads it:** after each run, Sonnet subagents audit every transcript in full and report problems to the agent
  running the tests (the operator, 2026-12-13). That agent investigates each one to its cause in code or prompt.
  - Run auditors one at a time unless the operator names a concurrency (TOP RULE 7). Give each a few transcripts,
    never a summary of them.
  - Their brief is section 4, given whole.
  - Auditors report; they never fix, and their findings are leads, not verdicts. The investigating agent confirms each
    one against the transcript and the code before it counts.
- **When it counts as read:** a run counts only once every transcript has been audited and every finding investigated.
  "N faults counted" is never a result.

## 4. The auditor's brief

> You are auditing transcripts of an AI game master playing a tabletop RPG. Each file is one run: first the turns the
> test played (with what each turn was meant to show, its `why`), then every saved line and every model decision in
> order. Read every line of every file you are given. Report every problem you find, with the file, the line id(s)
> and a quote, and why it is wrong. Do not fix anything and do not summarise the story. Look for at least:
>
> - **Continuity of place:** someone speaking, acting or being heard in a place they aren't (the seat went
>   somewhere alone and a companion answers there); people moving without the story saying so; a place made twice or
>   in the wrong parent.
> - **Continuity of state:** an item used that was never had or was given away; a wound, death, arrest or fire
>   forgotten; time of day or weather jumping; a person forgetting what was said to them.
> - **Rolls:** narration that contradicts what a roll came to (a failure told as a success); a roll for the wrong
>   character or the wrong skill; a roll where nothing is uncertain, or none where something is; a roll on the
>   player's character deciding what the player chose (agency); outcomes not stated before the roll.
> - **Voice and credit:** a line credited to the wrong speaker; one character's words in another's line; narration
>   in the first person or speaking to the table; out-of-character text in the story; the story choosing, saying or
>   doing anything for the player's character that the player didn't.
> - **Decisions:** each DECIDE line's choice against what the story at that point plainly needed (a fight started
>   by a gesture, a new person made for someone already in the story, a move to the wrong place, `stay` when the
>   player left). Note close scores on wrong choices.
> - **The world's reaction:** chaotic acts with no realistic consequence; NPCs who forget an insult or a crime;
>   reactions out of character for the NPC.
> - **Mechanics invented by the model:** damage, HP, conditions, DCs or results that no roll or VTT line gave.
> - **Form:** repeated or looping lines, truncated lines, stray markup, empty lines, notes or meta text in the
>   story, the same narration given twice.
> - **Anything else** a player at the table would find wrong, confusing or immersion-breaking.
>
> Answer with one entry per problem: `file | line id(s) | category | quote | what is wrong`. If a file has no
> problems, say so for that file. Never stop early.

## 5. Every problem becomes a fix and a test

- Each confirmed problem gets a row in `docs/REGRESSIONS.md`, a fix at its cause, and a fork or check that fails
  without the fix.
- No output is capped or cut to hide a fault.
- All known problems are fixed before the next build (one build per batch), and the full matrix runs again on it.
