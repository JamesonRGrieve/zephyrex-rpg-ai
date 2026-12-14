# Regressions

Every problem found in play (the operator's, a tester's, or a live run's) and the test that keeps it fixed. A fix is
not done until its row names a test that fails without it. **Missing** rows are the backlog; the operator asked
(2026-11-25) for every problem to have a test and for the live suite to go well past four scenarios.

How a build is tested live, and how its transcripts are read: `docs/TESTING.md`.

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
| "The half-orc's hand clenches into a fist" started a fight of the party and a neutral constable; each AI turn had no one to strike and showed "Corin Ashvale holds." (operator, 2026-11-25: "Wtf was that roll holds line about?") | pending | `MayFight_test`; the sharper start question: a prompt case **missing**; "holds" only for a real hold: **missing** client test | unit |
| The fork, again: an action and a GM question sent together each read the same tip (operator, 2026-11-25: "THE FORK BUG IS STILL FUCKING PRESENT") | this round | `useAppendChain.test` (simultaneous sends; fails on build71) | unit |
| An action and an out-of-game question were two turns, not one (operator: "these are one turn the same as speech and action") | this round | `Composer.test` (one send; fails on build71), `LineQueue` story `ActionWithQuestion` | unit, story |
| "Garrow Blackthorn cuts in sharply." alone started a fight: the start question read one line | this round | `CombatStartState_test` (fails on build71) | unit |
| A fight with no foe started (party plus neutrals) | this round | `MayFight_test`, `CombatTurn_test` | unit |
| Vox offered in a 5e campaign's prompts (operator: "mentioning vox in DnD campaigns") | this round | `PromptManners_test`, turn-decision case `someone on vox` | unit, contract |
| Pronouns guessed (operator: "It thinks seraphine is male") | this round | `Pronouns_test`; wiki 4d765774 gives gender | unit |
| An unnamed person in view had their beats credited to someone else (Bastian's "he grips the doorframe" as Seraphine's) | this round | `SeenByDescription_test` | unit |
| Speech with an action inside was stored with two pairs of quotes (operator: "Garrows line is mangled") | this round | `BeatSplit_test`, `playerLines.test` | unit, twin |
| "Seraphine Dusk doesn't step in." showed as plain text (operator: "Missing action blocks still") | this round | `HauntedLines.test` (the stored lines) | unit |
| The ⋯ menu opened on a touch that started a scroll (operator: "Tap-hold to scroll opens the menu") | client-framework 61142b8 | `MessageItem.test` (fails on the old framework) | unit |
| A turn held the one worker's loop 47 s and a start timed out behind it | this round, server-framework f2a4d453 (pending push) | `Abilities_test`; framework `OffLoop_test` | unit |
| A fight never checked / a roll never fired for a line sent before the account had models (Konnor) | endpoints copied | **missing**: an account with no endpoints is told so before play, never a silent no-op | live |
| "The combat decision was dumb" (Konnor, 2026-11-25) | **open** | **missing** | live |
| A model's reply that rolled dice itself | Mechanics.py | `Mechanics_test`, `EP_AI_test` | unit |
| An NPC's roll was put to the seat as theirs (scen198, 2026-12-13) | bde9312 | `PlayerLines_test`, `playerLines.test.ts` | unit |
| A combat target was named as the story hadn't named them yet; the strike question showed true names (scen198) | 08ba837, 9866b20 | `CombatTurn_test::test_a_target_is_said_with_how_the_party_sees_them`; `combat.test.ts` (the strike question) | unit |
| A three-sided brawl's targets were all "hostile"; a bystander read as a foe (scen198) | 9866b20 | `CombatTurn_test::test_a_target_is_with_against_or_apart` | unit |
| A mid-fight deed that is no fight action (a bluff, a grab) was dropped with no check (scen198) | 41e9057 | `combat.test.ts` (`asksCheck`); the turn taken after the check: live | unit, live |
| A miss was told as a hit, and "Rolled 1 (2 on the die)" as a natural 1 (scen198) | f691911 | `roll-outcome-cases.json` (`RollOutcome_test`, `rollOutcome.test.ts`); one-shots shots198f/g | contract |
| story_check read the speaker's hit points from the sheet, not the fight (scen198) | 5ef4881 | `StoryChecks_test::test_the_speakers_hit_points_come_from_the_fight` | unit |
| The turn went on past the player's moment 21 times in 23; the narrator, asked again with nothing new, retold its last reply (scen198) | b48ee50 | `turn-decision-cases.json` `pause_round_case`; one-shots decide198h/j: 7 of 8 player moments, every control kept; the "to everyone" miss stays open with M6 | contract |
| A blow on the seat was answered for the player: "you gasp and fold", "you go down hard" at 21 HP (scen198) | a972363 (contract in 7d7354d) | `roll-outcome-cases.json` (a hit that leaves its target up); `prompt-cases.json` (the seat line); one-shots shots198g–m: 8 of 8 | contract |
| "Against the party" made Garrow hostile to Brakka only, so he stood by when the seat joined the fight (scen198) | 910fc80 | `combat-cases.json` ("against the party" is against all of it) | contract |
| The seat's own Investigation found the wire loop, and the narration had Fennick pull it and open the box (scen198, chat 72a62f72) | 12ae44e | `Prompt_test::test_the_seats_own_check_is_told_up_to_what_it_found`, `assemble.test.ts` (its twin); one-shots shots198p: 4 of 8 against 2 of 8 | unit |
| "knocks the half-orc's mate off his feet" was a Shortsword stab, and a kick and a punch held (scen200) | 20b4474 | `CombatTurn_test::test_an_unarmed_strike_is_said_as_the_kicks_shoves_and_trips_it_covers` | unit |
| "the half-orc's knees" matched Tobin, whose description names the half-orc, as well as Brannoc, and the kick was lost (scen200) | 20b4474 | `CombatTurn_test::test_what_a_target_is_called_decides_before_what_the_world_says_of_them` | unit |
| The narration of Brakka's killing blow started a new fight at 0.90, and the bystanders held a round (scen200) | 20b4474 | `RollOutcome_test::test_a_vtt_blow_is_known_from_a_check_or_a_hold`; the combat_check route: **missing** | unit |
| Corin's Magic Missile, unnamed in its roll line, was told as a bolt of crimson flame (scen200) | 20b4474 | `combat.test.ts` (names the spell when the turn says which) | unit |
| Brannoc, hit to 1 HP, was narrated dead: the cue quoted "1 HP left" (scen200 b3ef6c43) | 20b4474 | `roll-outcome-cases.json` (quoted without it; the standing wording) | contract |
| The narrator copied "matches nothing the VTT can resolve" into the story (scen200 02dfa128) | 20b4474 | `roll-outcome-cases.json` (a turn the VTT resolved nothing for) | contract |
| A failed Persuasion's stakes had the half-orc swing at Fennick, a blow no die rolled (scen200) | 20b4474 | `RollStakes_test::test_only_the_failures_are_read_for_a_blow_and_a_sure_one_is_asked_again` | unit |
| The watchman's "Halt! Who's there?" opened a fight (scen200; the next line, a lantern swung toward the party, stays a known false start) | 20b4474 | start200 replay (33 calls) in `$start_question_scen200`; a decision case: **missing** | contract |
| Picking the lockbox's lock read as opening something not locked, and no roll was made (scen200) | 20b4474 | gate200 replay in `$gate_kinds_scen200`; a decision case: **missing** | contract |
| After the seat's failed Perception the narrator retold his search in the third person, saved as his line (scen200 70ad3e87) | 20b4474 | one-shots in `$roll_seat_check_scen200`; `Prompt_test`: **missing** | contract |
| scen200's trip, grab and shove had no VTT action to be but a blow; offered Grapple and Shove (VTT 43b6e05), an Unarmed Strike still claimed them | c91ee3f | `CombatTurn_test::test_beside_the_vtts_grapple_and_shoves_an_unarmed_strike_is_blows_only` | unit |
| A grapple or shove would have been told as a spell cast ("casts Grapple at") | c91ee3f | `combat.test.ts` (the target's save and what it did); `roll-outcome-cases.json` (no blow lands) | unit, contract |

## Lines, labels and names

| Problem | Fix | Test | Kind |
|---|---|---|---|
| "She set down her cup" wasn't tagged as an action; near-names, possessives, pronouns (operator, build60) | ba0f457, de183f2 | `action_lines` cases, `Reformat_test`, `LineLabels_test` | contract, unit |
| A screen block was split and flattened; speech aimed at the wrong person; a quote cut by its tag (operator, build60) | aa5408f | `ActionLines_test`, `Reformat_test`, story `AScreenBlock` | unit, story |
| NPCs named before the party learned their name (Konnor: "Mags Thornbury") | 6bdd303, 94d7fc9, 5f48e9e, 46c0992 | `naming-cases.json`, `Naming_test`, `NamingFor_test`, story `AStrangerByDescription` | contract, unit, story |
| The chat's own companions read as strangers | 46c0992 | `NamingFor_test` | unit |
| World-lore entries went in as bare summaries: one cut at "Fennick Quill —…" ran into Brakka's untitled description, read as Fennick's (scen198) | 525d788 | `world-lore-cases.json` (`WorldLore_test`, `worldLore.test.ts`) | contract |
| "You... you're not supposed to be in here" was aimed at its own speaker, so it read "to everyone" and the turn went on past the seat (scen198) | 7d7354d | `Reformat_test::test_the_seats_target_option_says_it_is_the_narrations_you`; one-shots decide198l/n | unit |
| "The half-orc roars and drives a fist at her head" was credited to Brakka, and the half-orc's own blows to no one: Reformat offered bare names for people known only by sight (scen198) | a4ba07f | `Reformat_test::test_one_known_only_by_sight_is_offered_as_they_are_seen`; one-shots decide198z/aa: 4 of 30 to 21 of 30 | unit |
| The seat's "Stabs the partner in the back" was stopped by Mira grabbing his wrist, and an earlier swipe said no one was asleep at any desk: the act clause (act_done, edee669) checked for a user line, but in a campaign the seat's lines are its character's, so it never reached the narrator (the operator's Missing Merchant, chat f24fd2f9) | a6c732a | `Prompt_test::test_the_seats_own_line_is_told_as_done`, `assemble.test.ts` twin | unit |
| Mira's Stealth roll on the way in was still "the latest roll this round" in every voice's prompt 17 lines later, after the seat's stab: the round began only at a user line, and in a campaign the seat's lines are its character's (the operator's Missing Merchant, chat f24fd2f9) | b1bd078 | `Prompt_test::test_a_roll_stands_only_until_the_seats_own_next_line`, `assemble.test.ts` twin | unit |
| The seat's "attacks the watchman", the watchman sure at 0.97 but out of reach, was asked as "Whom does Fennick Quill strike?" among those in reach, and the blow landed on Corin Ashvale, his own party (scen199's jump-the-watchman) | bf30d6f | `CombatStartState_test::test_a_sure_target_out_of_reach_is_never_swapped_for_a_question` | unit |
| "The watchman's voice carries down:" made a new person, "The Watchman's Voice Carries Down", who joined the fight, was attacked five times and killed (scen199) | c97aed6 | `NpcAuthor_test::test_a_voice_in_a_tag_is_its_owners` | unit |
| The GM's 13-line answer pushed the seat's line out of next_turn's 12-line window, the story went on at 0.84 and 0.88 past Brannoc's "You little—", and the GM retold its last reply word for word; Ysolde spoke to Fennick and the story went on, and Mags's voice wrote Fennick's act (scen199) | 50e7a21 | `TurnDecision_test::test_the_recent_story` and `turnDecision.test.ts` (own_line_case); one-shots decide199a-c | unit, one-shot |
| The landlady's "That woman? Grey cloak, you mean?" was saved as Fennick's own speech: her tag "The landlady (to Fennick Quill):" named only the seat outside the quotes, and grounded() took the one name it found for the speaker (scen199) | dc01bfa | `Reformat_test::test_whom_a_tag_says_it_to_never_says_it` | unit |
| Asking the landlady about the woman in grey rolled Sleight of Hand: paying for the broken table beside the question was read again on its deeds as slipping something unseen at 0.30, over asking at 0.51 (scen199) | 0246095 | `RollDecision_test::test_a_reading_on_deeds_stands_only_as_surely` | unit |
| "Roughly how many hours until the dawn bell?" out of game was answered as the landlady squinting at the shutters and speaking in the scene, then a "Note:": the table prompt ended on the story, and the story model went on telling it (scen199's ooc-dawn, as scen183's) | 6668be8 | `Prompt_test::test_table_gm_case` and `assemble.test.ts` (prompt-cases.json table_gm_cases); one-shots ooc199a | unit, one-shot |
| Climbing onto the bar to pour ale over his own head rolled Deception: "climbs" made it a stated attempt, and its kind read as lying or bluffing at 0.16 (scen199) | 7e660a4 | `RollDecision_test::test_an_attempt_word_stands_only_on_a_sure_kind_that_rolls` | unit |
| The bar-top Deception was stated with the Insight roll's stakes word for word ("tries to tries to understand what Ysolde Varrin is really after"): earlier stakes lines in the window were copied (scen199) | 374c1ef | `RollStakes_test::test_earlier_rolls_are_left_out_of_the_stakes_story`; one-shots stakes199a | unit, one-shot |
| Ysolde's "She's been here since before the rain started" was saved as "Ysolde Varrin She's been here...": a contracted subject pronoun never matched (scen199) | f7e8026 | `ActionLines_test::test_every_action_is_an_action_line` and `actionLines.test.ts` (action-cases.json, the two "She's" cases) | unit |
| "stabs at Brakka with his dagger" was put to the ambiguity question five times: a person named in the act was not its target, only a thing with a determiner (scen199) | 0ea59d2 | `Clarify_test` and `clarify.test.ts` (clarify-cases.json need_cases, the two scen199 cases) | unit |
| "Fennick Quill tries to Fennick Quill tries to convince the Quay Watchman...": the roll's goal opened with the name or the roll line's words, 10/30 in one-shots (scen199) | 12e185f | one-shots stakes199b and stakes199c (0/30 with the verb-phrase wording) | one-shot |
| The bartender's gossip was saved under Brakka Ironmantle (then retold as hers): reformat offered "Bartender" as "a stranger", and the decider took the first name listed, 14/14 (scen199, 160cb9e1, e0319b36) | 27001d2 | `Reformat_test::test_a_stranger_is_never_an_options_description`; one-shots decide199d | unit, one-shot |
| After the seat's own miss or dash, the narrator had the watchman's club land on Fennick with no roll: every roll's note carried the blow-on-the-seat clause (scen199 c17453c8, 405f70b2) | 41d1372 | `Prompt_test::test_only_a_roll_on_the_seat_gets_the_seats_clause`; one-shots blow199a-e | unit, one-shot |
| The narrator set Brannoc's real name beside how he is shown, and the naming swap doubled it ("the half-orc dockhand—the half-orc dockhand—") (scen200 839f0bcc) | 20b4474 | `naming-cases.json` (hidden, the worked example) | contract |
| Ysolde, never introduced, was named in narration: the wiki kept a stale known_to_party (scen200) | 698fbcb (wiki 338d714) | the wiki's `vault_import/importer_test.py` | unit |
| How much time a line passes read "hours" on a walk down a street, and the clock ran six hours in one scene (scen200) | 20b4474 | `StoryChecks_test::test_how_much_time_a_line_passes_is_asked_with_what_each_answer_means` | unit |
| Four labelling calls out at once on a two-card decider pool queued every combat or story check behind up to two rounds, about 10 s (scen198; Self Hosted AI) | a793138 | `EP_AI_test` (calls go out at most calls_at_once at a time); contract `reformat.decide.calls_at_once` 2 | unit |

## Maps and scenes

| Problem | Fix | Test | Kind |
|---|---|---|---|
| The night clerk, ticked off-screen at near-even scores (0.27/0.26/0.25), was moved to a place the story never had, then found asleep in his office (scen198) | c1d6af8 | `world-tick-cases.json` (an unsure pick follows the routine slot; a sure pick moves them), both twins | contract |
| Halloway House's scene map showed the whole town (operator) | data repair | **missing**: VTT's map play script (its plan, 2026-11-25) | VTT |
| Random location banners (operator) | chat.banner_scene_id, MapStep.banner_due | `MapStep_test`; the scene not changing on a turn where no one moved: **missing** (VTT fixture) | unit, VTT |
| A refused VTT move fell back to the wiki's, moving the place but not the token | 46c0992 | `MovePerson_test` | unit |
| "Maps are still completely fucked" (operator, 2026-11-25) | VTT's map testing framework | **missing** (VTT phases 1–4) | VTT |
| A mover already where their line takes them was asked again; a banner wasn't read as its place (scen198) | bde9312 | `map-step-cases.json`, `MapStep_test::test_a_banner_reads_as_its_place` | contract, unit |
| The scene step read roll lines, asked all 11 fighters whether they had left, and its 15–23 s calls queued the label calls (scen198, Self Hosted AI's replay) | f7a0f08 | `MapStep_test::test_the_scene_step_reads_no_roll_lines` | unit |
| "the Leaning Lantern's cellar" made a new place "Leaning Lantern's", and the party was put there (scen200) | 20b4474 | `MapStep_test::test_a_sure_new_place_never_outweighs_a_listed_place_the_line_names` | unit |
| A calm line mid-fight was gated Persuasion (and a read Insight) and told with no roll (scen201) | d95951e | `combat.test` (asksCheck takes "no attack") | unit |
| "the half-orc's knees" tied Brannoc with Brannoc's Mates on "half-orc", and the seat's blow landed on the mates (scen201) | d95951e | `CombatTurn_test::test_an_owner_in_a_line_or_a_label_is_never_the_target` | unit |
| The narrator gave hidden names with "though you don't know that yet" (scen201) | d95951e | narr201 one-shots (3/8 to 0/8); contract `$hidden_scen201` | prompt |
| Asked "What's the job?", the narrator invented a silk barge: the campaign's hooks never reached rpg-ai (scen201) | d95951e (wiki 584f958) | `WikiReads_test::test_the_open_hooks_are_those_plot_state_says_are_open`, `Prompt_test::test_the_open_hooks_are_told_to_the_gm_whole` | unit |
| The grey-hooded woman spoke in the cellar, never placed there, and walked in from the alley again at dawn (scen201) | d95951e | `StoryChecks_test::test_a_line_of_someone_off_the_scene_is_their_entrance` | unit |
| The opening's "With you:" named every hidden NPC (scen201) | d95951e | `opening-cases.json` (scen201 case) | contract |
| The table GM invented the hour ("the sun is still high" at night) and closed with a bare "Note:" that never parsed (scen201) | d95951e | narr201 rounds 4-6; `prompt-cases.json` (table GM) | prompt, contract |
| Picking the lockbox's lock rolled Investigation on "to read what is inside" (scen201) | d95951e | `RollGate_test::test_the_test_is_asked_among_those_the_kind_is_made_with` | unit |
| "Aye, Mags. Just passing through." from an unknown voice was saved as Mags's own line (scen201) | d95951e | rf201 decider one-shots (57 calls); contract `$speaker_others_scen201` | prompt |
| A reply of four story paragraphs and five voiced lines was stopped as a runaway, losing lines (scen201) | d95951e | `voice-guard-cases.json` runaway (scen201 cases) | contract |
| "Brakka, he's all yours!" then a shove at "the half-orc's mate" shoved Brakka, and the VTT turned her on the seat for ten rounds (scen202) | 37d0250 | `CombatTurn_test::test_a_friend_is_never_shoved_for_being_spoken_to` | unit |
| The tavern brawl ran on, Brannoc striking Corin, while the seat stood at the Customs House (scen202) | 37d0250 | `CombatTurn_test::test_a_fight_the_party_has_walked_away_from_is_over` | unit |
| The open hooks never reached a scenario's narrator (it always has a frame), and Ysolde's job was told as a wool run (scen202) | 37d0250 | `WikiReads_test::test_a_framed_campaigns_hooks_are_its_wiki_campaigns` | unit |
| An Investigation at the bar was rolled with no stakes stated first (scen202) | 37d0250 | `scenarios.live.spec` (every roll states its purpose and outcomes first) | live |
| A trap-search's stakes promised a wire and a poison vial the story never held, and a Persuasion's failure quoted the half-orc (scen202) | 37d0250 | narr202 one-shots (6/8 to 1/8; 1/8 to 0/8); contract `$prompt_scen202` | prompt |
| The table GM guessed "perhaps 8 to 10 hours" to the dawn bell (scen202) | 37d0250 | narr202 one-shots (4/8 to 0/8); `prompt-cases.json` (table GM) | prompt, contract |
| The seat walked to the Customs House and stayed at the Lantern on the map: a move kept because the line names the place, at 0.42, was dropped again by the world tick's 0.5 bar (scen203) | 5a06d07 | `map-step-cases.json` sure_cases (0.42 kept as sure); MapStep_test, mapStep.test | server, client, contract |
| Narrations told the seat's own act ("as you make the wet walk", "You knock twice", "You work at it again") as the narrate instruction asked (scen203) | 5a06d07 | ms203 one-shots (14/24 to 6/24); Prompt_test, assemble.test (roll_world) | prompt, contract |
| A shove's stated save said "Fennick Quill casts Shove (knock prone)" (scen203) | 5a06d07 | combat.test (an unarmed save is used, never cast) | client |
| Delia Marsh spoke a [Roll] and its stated outcomes, and the suite passed it: storyFaults never counted the table's lines in the story (scen203) | 7ce7182 | storyFaults.test (c5f7182a, 49f7b7e9); outputFlags.test, OutputFlags_test (table_line) | client, e2e |
| The table GM guessed "at least 4-5 hours" to dawn and the suite passed it (scen203) | 7ce7182 | storyFaults.test ("the table guessed", a38c4d32; "I cannot estimate" passes) | client, e2e |
| The mate's act was saved as Brannoc's, "Brannoc Two-Fists helps the half-orc dockhand up", and the suite passed it (scen203) | 7ce7182 | storyFaults.test (descriptorOf, 10d60f88) | client, e2e |
| The narrator retold the seat's act, the mate's lunge was said again, a line under the seat's name told its search: each pinned on scen203's own lines | 7ce7182 | storyFaults.test (six narrations, 465a3fd1); OutputFlags_test (5e0685e9); MapStep_test (the 0.42 move through tick_moves) | client, server |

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
