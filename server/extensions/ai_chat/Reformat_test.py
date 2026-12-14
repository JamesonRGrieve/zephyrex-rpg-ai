# SPDX-License-Identifier: AGPL-3.0-or-later
"""The reformat model (the operator, 2026-11-23): attribution among the people present only."""

from __future__ import annotations

import json
from typing import Any

from zephyrex.extensions.ai_chat.Reformat import (  # type: ignore[import-not-found]
    faithful,
    grounded,
    prose_parts,
    reformat_items,
    reformat_request,
    reformat_schema,
    speech_tag,
    without_name_scraps,
)
from zephyrex.extensions.ai_chat.Structured import structured_runs  # type: ignore[import-not-found]

PROSE = 'The hooded woman leans in. "You came," she says. Mags slams a tankard down. "Drink or leave."'


def test_speakers_can_only_be_the_people_present() -> None:
    schema = reformat_schema(["Mags", "Wren", "Mags"])
    item = schema["properties"]["items"]["items"]["properties"]
    assert item["speaker"]["enum"] == ["Mags", "Wren", "someone not listed", None]
    assert item["target"]["enum"] == ["Mags", "Wren", None]
    asked = reformat_request("small", PROSE, ["Mags", "Wren"])
    # The prose as numbered parts to label (quotes and sentences), never to type out again.
    assert "Mags, Wren" in asked["messages"][0]["content"]
    assert asked["messages"][1]["content"] == (
        '1. The hooded woman leans in.\n2. "You came,"\n3. she says.\n'
        '4. Mags slams a tankard down.\n5. "Drink or leave."'
    )
    label = asked["response_format"]["json_schema"]["schema"]["properties"]["labels"]["items"]["properties"]
    assert label["speaker"]["enum"] == ["Mags", "Wren", "someone not listed", None]
    assert asked["response_format"]["json_schema"]["strict"] is True and "max_tokens" not in asked


def test_labels_lay_the_prose_own_words_into_lines() -> None:
    # Self Hosted AI, 2026-12-04: re-typing the prose as JSON looped for 20,000 tokens; labels can't.
    answer = json.dumps(
        {
            "labels": [
                {"n": 1, "kind": "do", "speaker": "someone not listed", "target": None, "manner": None},
                {"n": 2, "kind": "say", "speaker": "someone not listed", "target": "Wren", "manner": "speak"},
                {"n": 3, "kind": "tag", "speaker": "someone not listed", "target": None, "manner": None},
                {"n": 4, "kind": "do", "speaker": "Mags", "target": None, "manner": None},
                {"n": 5, "kind": "say", "speaker": "Mags", "target": "Wren", "manner": "shout"},
            ]
        }
    )
    items = reformat_items(answer, ["Mags", "Wren"], PROSE)
    assert items is not None
    assert [(item["fields"]["kind"], item["fields"]["speaker"], item["text"]) for item in items] == [
        # A stranger's words stay in their marks, in the narration of their paragraph; the tag "she says" is dropped.
        ("narrate", None, 'The hooded woman leans in. "You came,"'),
        ("do", "Mags", "Mags slams a tankard down."),
        ("say", "Mags", "Drink or leave."),
    ]
    # The prose's own words by construction: faithful() is not asked of them (a dropped tag would read as words lost).
    assert all(item.get("from_parts") for item in items)
    # Narration of one paragraph stays one paragraph; a part left unlabelled is narration.
    two = "Rain drums on the roof. The fire smokes.\n\nMags looks up."
    joined = reformat_items(
        json.dumps({"labels": [{"n": 3, "kind": "do", "speaker": "Mags", "target": None, "manner": None}]}),
        ["Mags"],
        two,
    )
    assert [item["text"] for item in joined or []] == ["Rain drums on the roof. The fire smokes.", "Mags looks up."]
    assert reformat_items('{"labels": []}', ["Mags"], PROSE) is None


def test_someone_not_present_is_narration_and_the_runs_follow() -> None:
    answer = json.dumps(
        {
            "items": [
                {"kind": "narrate", "speaker": None, "target": None, "manner": None, "text": "The woman leans in."},
                {"kind": "say", "speaker": "Ma Delvin", "target": None, "manner": "speak", "text": '"You came."'},
                {"kind": "do", "speaker": "Mags", "target": None, "manner": None, "text": "slams a tankard down."},
                {"kind": "say", "speaker": "Mags", "target": "Wren", "manner": "shout", "text": "Drink or leave."},
            ]
        }
    )
    items = reformat_items(answer, ["Mags", "Wren"])
    assert items is not None
    assert items[1]["fields"] == {"kind": "narrate", "speaker": None, "target": None, "manner": "speak"}
    runs = structured_runs(items, [{"id": "p-mags", "name": "Mags"}, {"id": "p-wren", "name": "Wren"}], "")
    assert [run["speaker_id"] for run in runs["runs"]] == [None, "p-mags"]
    assert runs["runs"][1]["lines"][1]["target_id"] == "p-wren"
    assert reformat_items("not json", ["Mags"]) is None
    assert reformat_items('{"items": []}', ["Mags"]) is None


def test_a_rewrite_is_refused_and_a_resort_is_kept() -> None:
    kept = [
        {"text": "The hooded woman leans in."},
        {"text": '"You came," she says.'},
        {"text": "Mags slams a tankard down."},
    ]
    assert faithful(PROSE, [*kept, {"text": "Drink or leave."}])
    assert not faithful(PROSE, [{"text": "A woman greets you and the barkeep is rude."}])
    assert not faithful(PROSE, kept[:1])


def test_a_sentence_cut_apart_and_reordered_is_a_rewrite() -> None:
    # The Tavern Start matrix on dev (2026-12-03): every word kept, but a sentence split around two other lines.
    prose = (
        "The landlady calls for the watch. Saffi Lark is screaming at the half-orc dockhand, her sweetheart, to stop, "
        "but he has his eyes on the thin man with the dice cup. Ysolde Varrin has not moved an inch."
    )
    cut = [
        {"text": "The landlady calls for the watch."},
        {"text": "Ysolde Varrin has not moved an inch."},
        {"text": "her sweetheart, to stop, but he has his eyes on the thin man with the dice cup."},
        {"text": "Saffi Lark is screaming at the half-orc dockhand,"},
    ]
    assert not faithful(prose, cut)
    whole = [
        {"text": "The landlady calls for the watch."},
        {
            "text": "Saffi Lark is screaming at the half-orc dockhand, her sweetheart, to stop, but he has his eyes on "
            "the thin man with the dice cup."
        },
        {"text": "Ysolde Varrin has not moved an inch."},
    ]
    assert faithful(prose, whole)


def test_the_formatters_result_is_checked_requirement_by_requirement() -> None:
    # The operator, 2026-11-24: "pass the result of the formatter to the decision model and ask if it meets the
    # format requirements such as all actions correctly in an action block attributed to their actor and all
    # dialogue in quotes with tone and direction".
    from zephyrex.extensions.ai_chat.Reformat import (
        check_questions,
        failed_checks,
        rendered_runs,
    )

    runs = [
        {"speaker_id": None, "speaker_name": None, "lines": [{"kind": "narrate", "text": "Rain on the quay."}]},
        {
            "speaker_id": "del",
            "speaker_name": "Delphine",
            "lines": [
                {"kind": "say", "manner": "whisper", "target_id": None, "target_name": "Brenna", "text": "Not here."},
                {"kind": "do", "manner": None, "target_id": None, "target_name": None, "text": "She glances away."},
            ],
        },
    ]
    assert rendered_runs(runs).split("\n") == [
        "[narrate] the narrator: Rain on the quay.",
        '[say] Delphine (whisper, to Brenna): "Not here."',
        "[do] Delphine: She glances away.",
    ]
    questions = check_questions()
    assert set(questions) == {"format_dialogue", "format_narrator", "format_voices", "format_speakers"}
    assert all(set(one["criteria"]) == {"meets", "fails"} for one in questions.values())
    answers = {key: {"choice": "meets"} for key in questions} | {"format_dialogue": {"choice": "fails"}}
    assert failed_checks(answers) == [
        "Every piece of dialogue is a speech line, in quotes, with its tone and whom it is said to."
    ]
    assert failed_checks(None) == []


def test_a_line_the_reply_credits_is_that_persons_own() -> None:
    # The operator's test-play, 2026-11-24 (chat 64e11be8): with no runs from the formatter, Delphine's reply
    # was saved inside the narration as "Delphine Halloway (to you): ...".
    from zephyrex.extensions.ai_chat.BLL_AI_Chat import credited_runs  # type: ignore[import-not-found]

    people = [{"id": "del", "name": "Delphine Halloway"}, {"id": "bren", "name": "Brenna"}]
    text = '[location: Saltmere]\nThe quay is quiet.\nDelphine Halloway (to you): "He never came back."'
    runs = credited_runs(text, people)
    assert [(run["speaker_id"], [line["kind"] for line in run["lines"]]) for run in runs] == [
        (None, ["narrate"]),
        ("del", ["say"]),
    ]
    assert runs[1]["speaker_name"] == "Delphine Halloway"
    assert runs[1]["lines"][0]["text"] == "He never came back."
    assert credited_runs("Rain on the quay.", people) == []


def test_a_characters_turn_never_keeps_anothers_line() -> None:
    # The operator's test-play, 2026-11-24 (chat 64e11be8): Mira's turn wrote Delphine's line, plus a code
    # fence, and both were saved as Mira's. A line for someone who isn't here is kept as written and flagged (the
    # operator, 2026-12-13: nothing a model writes is dropped on its own).
    from zephyrex.extensions.ai_chat.BLL_AI_Chat import credited_runs

    people = [{"id": "mira", "name": "Mira Kettle"}, {"id": "del", "name": "Delphine Halloway"}]
    text = (
        "Mira folds her arms.\n"
        'Delphine Halloway (to Mira Kettle, voice strained): "I want him off my property."\n'
        "```\n"
        'Orrin Halloway (to Mira Kettle): "I am not here."'
    )
    runs = credited_runs(text, people, "mira")
    orrin = 'Orrin Halloway (to Mira Kettle): "I am not here."'
    assert [(run["speaker_id"], [line["text"] for line in run["lines"]]) for run in runs] == [
        ("mira", ["folds her arms."]),
        ("del", ["I want him off my property."]),
        ("mira", [orrin]),
    ]
    found = [(flag["kind"], flag["spans"]) for run in runs for flag in run.get("flags") or []]
    assert ("absent_speaker", [orrin]) in found
    # A character's own action line, already in its form, is saved as written.
    assert credited_runs("Mira folds her arms.", people, "mira") == []
    # One left in the past tense, or under a pronoun, is put in its form (live run, 2026-11-24).
    own = credited_runs("She folded her arms.", people, "mira")
    texts = [(run["speaker_id"], [line["text"] for line in run["lines"]]) for run in own]
    assert texts == [("mira", ["folds her arms."])]
    # A reply with nothing to move is saved as it is.
    assert credited_runs("Mind the coolant, it bites.", people, "mira") == []
    # Narration that only looks like a label stays the turn's own.
    later = credited_runs('Later: they left.\nDelphine Halloway (to Mira Kettle): "Go."', people, "mira")
    assert [line["text"] for line in later[0]["lines"]] == ["Later: they left."]


def test_with_multi_actor_off_anothers_line_is_kept_as_written_never_theirs() -> None:
    # The operator, 2026-11-24: "a setting for multi-actor turns that can be toggled off so each character
    # turn (/narrator) is one model call"; each person then speaks on their own turn. Another's line stays in the
    # turn in its own words, credited to them and flagged, never made the turn's own speech (2026-12-13).
    from zephyrex.extensions.ai_chat.BLL_AI_Chat import credited_runs

    people = [{"id": "mira", "name": "Mira Kettle"}, {"id": "del", "name": "Delphine Halloway"}]
    text = 'Mira folds her arms.\nDelphine Halloway (to Mira Kettle): "I want him off my property."'
    split = credited_runs(text, people, "mira", True)
    cut = credited_runs(text, people, "mira", False)
    assert [run["speaker_id"] for run in split] == ["mira", "del"]
    delphine = 'Delphine Halloway (to Mira Kettle): "I want him off my property."'
    assert [(run["speaker_id"], [line["text"] for line in run["lines"]]) for run in cut] == [
        ("mira", ["folds her arms."]),
        ("mira", [delphine]),
    ]
    assert [line["kind"] for line in cut[1]["lines"]] == ["narrate"]
    assert [(flag["kind"], flag["spans"]) for flag in cut[1]["flags"]] == [("voice_others", [delphine])]


def test_with_multi_actor_off_the_narrator_voices_no_one() -> None:
    from zephyrex.extensions.ai_chat.Prompt import PROMPT, narrate_rule  # type: ignore[import-not-found]

    cast = [{"id": "mira", "name": "Mira Kettle", "description": "An inspector."}]
    persona = {"name": "Brenna", "description": ""}
    assert PROMPT["narrate_solo"] in narrate_rule(persona, cast, True)
    assert PROMPT["narrate_solo"] not in narrate_rule(persona, cast, False)


def test_the_formatter_is_told_who_each_person_is() -> None:
    # The operator's test-play, 2026-11-24 (chat 950d879c): Delphine's answer ("her teacup") was credited to Bram.
    from zephyrex.extensions.ai_chat.Reformat import reformat_request

    who = {"Delphine Halloway": "the missing merchant's wife; she", "Bram Holloway": "a dockhand; he"}
    body = reformat_request("m", "She sets down her teacup.", ["Bram Holloway", "Delphine Halloway"], "", who)
    system = body["messages"][0]["content"]
    assert "Delphine Halloway (the missing merchant's wife; she)" in system
    assert "Bram Holloway (a dockhand; he)" in system
    assert "their pronouns and whom they answer" in system


def test_each_narration_sentence_about_a_person_is_checked_on_its_own() -> None:
    # The operator, 2026-11-24: "HOW THE FUCK ARE WE STILL NOT TAGGING ACTIONS?" The check cites the sentence.
    from zephyrex.extensions.ai_chat.Reformat import check_questions, failed_checks

    people = [{"id": "del", "name": "Delphine Halloway"}]
    narrated = [{"kind": "narrate", "text": "Rain. Delphine flinches."}]
    runs = [{"speaker_id": None, "speaker_name": None, "lines": narrated}]
    questions = check_questions(runs, people)
    assert "Delphine flinches." in questions["action_0"]["instructions"]
    answers = {key: {"choice": "meets"} for key in questions} | {"action_0": {"choice": "an action"}}
    failed = failed_checks(answers, runs, people)
    assert len(failed) == 1 and "Delphine flinches." in failed[0]


def test_a_reply_in_markdown_is_made_runs_with_its_action_an_action_line() -> None:
    # Live run, 2026-11-24 (multi_actor off): "`Old Hesk:` *He finally lifts his gaze...*" was saved as it was.
    from zephyrex.extensions.ai_chat.BLL_AI_Chat import credited_runs

    people = [{"id": "hesk", "name": "Old Hesk"}, {"id": "bren", "name": "Brenna Ashdown"}]
    text = '`Old Hesk:` *He finally lifts his gaze to meet yours.* "Seen... shapes. In the windows."'
    runs = credited_runs(text, people, "hesk", split=False)
    assert runs, "a reply wrapped in markdown is always made runs"
    words = " ".join(str(line["text"]) for run in runs for line in run["lines"])
    assert "`" not in words and "*" not in words
    assert all(run["speaker_id"] == "hesk" for run in runs)


def test_tonights_live_replies_are_saved_in_their_lines() -> None:
    # Live runs on build56, 2026-11-24 (player.live, chat 3bb5e978): the narrator left "Old Hesk shifts his
    # weight..." as narration, Tam's reply kept its raw "(to you)" prefix, and "The ferry bumps..." stayed Hesk's.
    from zephyrex.extensions.ai_chat.BLL_AI_Chat import credited_runs

    people = [
        {"id": "hesk", "name": "Old Hesk"},
        {"id": "tam", "name": "Tam Quickfoot"},
        {"id": "bren", "name": "Brenna Ashdown"},
    ]

    def shape(runs: list[dict[str, Any]]) -> list[tuple[Any, list[str]]]:
        return [(run["speaker_id"], [line["kind"] for line in run["lines"]]) for run in runs]

    narrated = credited_runs(
        "The rain drums against your shields. Old Hesk shifts his weight from foot to foot.", people, None, True, "bren"
    )
    assert shape(narrated) == [(None, ["narrate"]), ("hesk", ["do"])]
    # Tam's own line "to you" is said to the seat's character, by name (the page couldn't read "to you").
    tam = credited_runs('Tam Quickfoot (to you): "Maybe he found a chest of gold."', people, "tam", True, "bren")
    assert shape(tam) == [("tam", ["say"])] and tam[0]["lines"][0]["target_id"] == "bren"
    hesk = credited_runs("Hesk spits. The ferry bumps against the post with a hollow thunk.", people, "hesk", False)
    assert shape(hesk) == [("hesk", ["do"]), (None, ["narrate"])]
    # A narration of the world alone is saved as it is.
    assert credited_runs("Rain on the quay.", people, None, True, "bren") == []


#: build60's live run, 2026-11-24, chat d219ba90: the prose, and the formatter's answer that credited Delphine
#: Halloway's speech to Bram Holloway, as action lines.
D219 = (
    "Delphine Halloway's spine stiffens further, if such a thing were possible. Her fingers tighten around the cold"
    ' teacup. "Mr. Ashford, my husband is many things, generous, distracted, fond of his cards, but he is not'
    ' foolish. We have been married twenty years." She sets down the cup with deliberate care. "Moreover, he had no'
    ' money with him when he left the counting-house."\n\n"I assume a woman would require payment," she adds.'
)
HOLLOWAYS = [
    {"id": "del", "name": "Delphine Halloway", "summary": "Orrin's wife; she keeps the house and her temper."},
    {"id": "bram", "name": "Bram Holloway", "summary": "A clerk; he owes his employer more than he admits."},
    {"id": "ash", "name": "Ashford", "summary": ""},
]


def _item(kind: str, speaker: str | None, text: str) -> dict[str, Any]:
    return {"fields": {"kind": kind, "speaker": speaker, "target": None, "manner": None}, "text": text, "closed": True}


def test_the_prose_says_whose_and_what_kind_each_line_is() -> None:
    items = [
        _item("narrate", None, "Delphine Halloway's spine stiffens further, if such a thing were possible."),
        _item(
            "do",
            "Bram Holloway",
            "Mr. Ashford, my husband is many things, generous, distracted, fond of his cards, but he is not foolish."
            " We have been married twenty years.",
        ),
        _item("do", "Bram Holloway", "sets down the cup with deliberate care."),
        _item("do", "Bram Holloway", "Moreover, he had no money with him when he left the counting-house."),
        _item("do", "Bram Holloway", "I assume a woman would require payment,"),
    ]
    fixed = grounded(items, D219, HOLLOWAYS)
    assert [(one["fields"]["kind"], one["fields"]["speaker"]) for one in fixed] == [
        ("narrate", None),
        ("say", "Delphine Halloway"),
        ("do", "Delphine Halloway"),
        ("say", "Delphine Halloway"),
        ("say", "Delphine Halloway"),
    ]


def test_a_line_the_prose_gives_its_speaker_stays_theirs() -> None:
    prose = 'Delphine Halloway waits. He clears his throat. "We should go."'
    items = [
        _item("do", "Delphine Halloway", "waits."),
        _item("do", "Bram Holloway", "clears his throat."),
        _item("say", "Bram Holloway", "We should go."),
    ]
    assert [one["fields"]["speaker"] for one in grounded(items, prose, HOLLOWAYS)] == [
        "Delphine Halloway",
        "Bram Holloway",
        "Bram Holloway",
    ]


def _aimed_item(kind: str, speaker: str, target: str | None, text: str) -> dict[str, Any]:
    fields = {"kind": kind, "speaker": speaker, "target": target, "manner": None}
    return {"fields": fields, "text": text, "closed": True}


def test_speech_is_aimed_at_whom_it_calls_else_at_whoever_it_answers() -> None:
    # build60's live run, 2026-11-24, chat d219ba90: Delphine Halloway's answer to Quentin Ashford's question saved
    # as "Delphine Halloway (to Bram Holloway): ...", and her own pause "(at Bram Holloway)".
    prose = (
        'Delphine Halloway pauses, reconsidering. "Mr. Ashford, my husband is many things." She glances at him.'
        ' "We have been married twenty years."'
    )
    items = [
        _aimed_item("do", "Delphine Halloway", "Bram Holloway", "pauses, reconsidering."),
        _aimed_item("say", "Delphine Halloway", "Bram Holloway", "Mr. Ashford, my husband is many things."),
        _aimed_item("do", "Delphine Halloway", "Ashford", "glances at him."),
        _aimed_item("say", "Delphine Halloway", "Bram Holloway", "We have been married twenty years."),
    ]
    fixed = grounded(items, prose, [*HOLLOWAYS[:2], {"id": "ash", "name": "Ashford", "pronoun": "he"}], "Ashford")
    assert [one["fields"]["target"] for one in fixed] == [None, "Ashford", "Ashford", "Ashford"]


def test_a_target_the_paragraph_names_stays() -> None:
    prose = 'Delphine Halloway turns to Bram Holloway. "You knew."'
    items = [_aimed_item("say", "Delphine Halloway", "Bram Holloway", "You knew.")]
    assert grounded(items, prose, HOLLOWAYS, "Ashford")[0]["fields"]["target"] == "Bram Holloway"


def test_a_quote_cut_by_its_speech_tag_is_one_line() -> None:
    # build60's live run, 2026-11-24, chat d219ba90: 'Delphine Halloway (to Bram Holloway): "Romantic liaison,"'
    # saved alone.
    prose = '"Romantic liaison," Delphine Halloway repeats, the words clipped, "is not a phrase I use."'
    items = [
        _aimed_item("say", "Delphine Halloway", None, "Romantic liaison,"),
        _aimed_item("do", "Delphine Halloway", None, "repeats, the words clipped,"),
        _aimed_item("say", "Delphine Halloway", None, "is not a phrase I use."),
    ]
    assert [(one["fields"]["kind"], one["text"]) for one in grounded(items, prose, HOLLOWAYS)] == [
        ("say", "Romantic liaison, is not a phrase I use."),
        ("do", "repeats, the words clipped,"),
    ]


def test_an_action_credited_to_a_near_name_is_whose_the_prose_says() -> None:
    # build60's live run, 2026-11-24, chat d219ba90 (19:53:26Z): "Bram Holloway leans back, hands folded in her lap".
    prose = "Delphine Halloway leans back, hands folded in her lap."
    items = [_item("do", "Bram Holloway", "leans back, hands folded in her lap.")]
    assert grounded(items, prose, HOLLOWAYS)[0]["fields"]["speaker"] == "Delphine Halloway"


def test_an_action_in_marks_is_a_line_apart_from_the_speech_after_it() -> None:
    # build60's live run, 2026-11-24, chat e377b927: "Looks back over his shoulder at Brenna, rain streaming down his
    # faceGive me a boost and I'll check what's inside." once the marks were taken off.
    from zephyrex.extensions.ai_chat.BLL_AI_Chat import credited_runs

    people = [{"id": "tam", "name": "Tam Quickfoot"}, {"id": "bren", "name": "Brenna Ashdown"}]
    text = (
        "*Looks back over his shoulder at Brenna, rain streaming down his face*"
        "Give me a boost and I'll check what's inside."
    )
    runs = credited_runs(text, people, "tam")
    assert [(run["speaker_id"], [(line["kind"], line["text"]) for line in run["lines"]]) for run in runs] == [
        (
            "tam",
            [
                ("do", "looks back over his shoulder at Brenna, rain streaming down his face"),
                ("say", "Give me a boost and I'll check what's inside."),
            ],
        )
    ]


def test_a_strangers_beats_are_never_a_present_persons() -> None:
    # The operator, 2026-11-26: "It's confused brakka with the orc". The half-orc dockhand's "looks up at you" and "his
    # expression is unreadable" were credited to Brakka. Anyone not listed is an option, saved as narration.
    asked = reformat_request("small", "The half-orc dockhand blinks. Looks up at you.", ["Brakka Ironmantle"])
    told = asked["messages"][0]["content"]
    assert "someone not listed" in told and "{{unlisted}}" not in told
    answer = json.dumps(
        {
            "items": [
                {"kind": "do", "speaker": "someone not listed", "target": None, "manner": None, "text": "blinks."},
                {
                    "kind": "do",
                    "speaker": "someone not listed",
                    "target": None,
                    "manner": None,
                    "text": "Looks up at you.",
                },
            ]
        }
    )
    items = reformat_items(answer, ["Brakka Ironmantle"])
    assert items is not None
    assert [one["fields"]["speaker"] for one in items] == [None, None]
    assert [one["fields"]["kind"] for one in items] == ["narrate", "narrate"]


GOBLIN_PARTY = [
    {"id": "torv", "name": "Torvald Greyhelm", "pronoun": "he"},
    {"id": "grukka", "name": "Grukka", "pronoun": "she"},
    {"id": "elda", "name": "Elda Ashby", "pronoun": "she"},
    {"id": "aldric", "name": "Brother Aldric", "pronoun": "he"},
]


def test_an_action_belongs_to_its_own_sentences_subject() -> None:
    # The build80 suite, 2026-11-26: "Torvald Greyhelm see him coming and scatter" from "The goblins see him...".
    prose = (
        "Torvald Greyhelm heaves himself from the wagon bed, shield raised. The goblins see him coming and scatter. "
        "Grukka vaults the tailgate. She charges after Torvald, war axe swinging. Her boots hit the road hard."
    )
    items = [
        _item("do", "Torvald Greyhelm", "heaves himself from the wagon bed, shield raised."),
        _item("do", "Torvald Greyhelm", "see him coming and scatter."),
        _item("do", "Grukka", "vaults the tailgate."),
        _item("do", "Grukka", "She charges after Torvald, war axe swinging."),
        _item("do", "Grukka", "Her boots hit the road hard."),
    ]
    fixed = grounded(items, prose, GOBLIN_PARTY)
    assert [(one["fields"]["kind"], one["fields"]["speaker"], one["text"]) for one in fixed] == [
        ("do", "Torvald Greyhelm", "heaves himself from the wagon bed, shield raised."),
        ("narrate", None, "The goblins see him coming and scatter."),
        ("do", "Grukka", "vaults the tailgate."),
        ("do", "Grukka", "charges after Torvald, war axe swinging."),
        ("do", "Grukka", "'s boots hit the road hard."),
    ]


def test_an_opener_is_not_a_subject_and_a_sentence_of_its_own_is_narration() -> None:
    # "Elda Ashby Instead, she whispers..." (the build80 suite).
    prose = "Elda Ashby opens her mouth to call after them, then closes it again. Instead, she whispers a prayer."
    items = [
        _item("do", "Elda Ashby", "opens her mouth to call after them, then closes it again."),
        _item("do", "Elda Ashby", "Instead, she whispers a prayer."),
    ]
    fixed = grounded(items, prose, GOBLIN_PARTY)
    assert [(one["fields"]["kind"], one["fields"]["speaker"]) for one in fixed] == [
        ("do", "Elda Ashby"),
        ("narrate", None),
    ]
    then = grounded([_item("do", "Grukka", "charges.")], "Grukka nods. Then she charges.", GOBLIN_PARTY)
    assert (then[0]["fields"]["speaker"], then[0]["text"]) == ("Grukka", "charges.")


def test_speech_the_prose_never_quoted_is_an_action() -> None:
    # Brother Aldric (to everyone): "moves to the mine entrance" (the build80 suite).
    prose = 'Brother Aldric moves to the mine entrance, listening. "I hear water dripping."'
    items = [
        _item("say", "Brother Aldric", "moves to the mine entrance, listening."),
        _item("say", "Brother Aldric", "I hear water dripping."),
    ]
    assert [one["fields"]["kind"] for one in grounded(items, prose, GOBLIN_PARTY)] == ["do", "say"]


def test_the_decision_model_labels_the_parts() -> None:
    # The operator, 2026-12-04: "finish the d1 port with RPG" (Self Hosted AI's A/B: d1-2b 92.3% on kind).
    from zephyrex.extensions.ai_chat.Reformat import label_questions, labels_from_answers, prose_parts, speech_tag

    parts = prose_parts(PROSE)
    state, questions = label_questions(parts, ["Mags", "Wren"])
    assert state.startswith("People present: Mags, Wren.") and "3. she says." in state
    # A quotation is speech by rule (no kind asked); a speech tag is told in code (nothing asked).
    assert "kind_2" not in questions and "speaker_2" in questions
    assert speech_tag(parts, 2) and not any(key.endswith("_3") for key in questions)
    assert set(questions["speaker_1"]["criteria"]) == {"Mags", "Wren", "someone not listed", "no one"}
    # A quotation is someone's speech: never the narrator's (the operator's Missing Merchant, 2026-12-11).
    assert set(questions["speaker_2"]["criteria"]) == {"Mags", "Wren", "someone not listed"}
    answers = {
        "kind_1": {"choice": "do", "probability": 0.9},
        "speaker_1": {"choice": "someone not listed", "probability": 0.8},
        "target_1": {"choice": "Wren", "probability": 0.6},
        "speaker_2": {"choice": "someone not listed", "probability": 0.7},
        "kind_4": {"choice": "do", "probability": 0.95},
        "speaker_4": {"choice": "Mags", "probability": 0.97},
        "target_4": {"choice": "no one", "probability": 0.9},
        "speaker_5": {"choice": "Mags", "probability": 0.9},
        "target_5": {"choice": "Wren", "probability": 0.96},
    }
    labels = labels_from_answers(answers, parts, ["Mags", "Wren"])
    assert [(one["kind"], one["speaker"], one["target"]) for one in labels] == [
        ("do", "someone not listed", None),  # a target below 0.95 is no target
        ("say", "someone not listed", None),
        ("tag", None, None),
        ("do", "Mags", None),
        ("say", "Mags", "Wren"),
    ]
    items = reformat_items(json.dumps({"labels": labels}), ["Mags", "Wren"], PROSE)
    assert [(item["fields"]["kind"], item["fields"]["speaker"]) for item in items or []] == [
        ("narrate", None),
        ("do", "Mags"),
        ("say", "Mags"),
    ]


def test_a_speaker_named_before_a_colon_is_a_tag_not_a_line() -> None:
    # Run101's maelis (chat 8ba28ee9, 2026-12-05): "The barrel-armed landlady:" was kept as the GM's line before her
    # speech. A colon line leading into its paragraph's quotation is its speech tag; one ending a paragraph is not.
    from zephyrex.extensions.ai_chat.Reformat import label_questions, prose_parts, speech_tag

    prose = (
        "Then she looks at you. She weighs her words.\n\n"
        'The barrel-armed landlady: "She saves me from the magistrate. I save her from his men. It balances out."'
    )
    parts = prose_parts(prose)
    tag = next(at for at, part in enumerate(parts) if part["text"] == "The barrel-armed landlady:")
    assert speech_tag(parts, tag)
    _state, questions = label_questions(parts, ["Mags Thornbury"])
    assert not any(key.endswith(f"_{tag + 1}") for key in questions)
    assert f"speaker_{tag + 2}" in questions
    alone = prose_parts('The landlady leans in close:\n\n"Go."')
    assert not speech_tag(alone, 0)


def test_emphasis_inside_a_quotation_stays_the_speakers_words() -> None:
    """The operator's Missing Merchant chat, 2026-12-11: Mira's "Bad cop doesn't mean *useless* cop." was saved as three
    lines, "Inspector Mira Kettle useless" between the halves of her sentence."""
    from zephyrex.extensions.ai_chat.BLL_AI_Chat import marks_apart

    people = [{"id": "m", "name": "Inspector Mira Kettle"}, {"id": "q", "name": "Quentin Ashford"}]
    told = marks_apart('*She sighs.* "Bad cop doesn\'t mean *useless* cop."', people, "m")
    assert told.split("\n") == ["She sighs.", '"Bad cop doesn\'t mean useless cop."']
    assert "Inspector Mira Kettle useless" not in told


def test_whom_its_said_to_is_no_part_of_a_tags_length() -> None:
    """scen183, 2026-12-11: "The thin dice man (to Fennick Quill):" was read as speech of its own."""
    parts = prose_parts('The thin dice man (to Fennick Quill): "You\'ve made a mistake."')
    assert [part["quoted"] for part in parts] == [False, True]
    assert speech_tag(parts, 0)


def test_a_name_alone_as_a_sentence_is_no_part() -> None:
    """scen184, 2026-12-12: "Brakka Ironmantle. Brakka Ironmantle, raises her warhammer" saved "Brakka Ironmantle
    Ironmantle." as her action."""
    parts = prose_parts("Brakka Ironmantle. Brakka Ironmantle, raises her warhammer and swings at his head.")
    kept = without_name_scraps(parts, ["Brakka Ironmantle", "Brannoc Two-Fists"])
    assert [part["text"] for part in kept] == ["Brakka Ironmantle, raises her warhammer and swings at his head."]
    said = prose_parts('"Brakka Ironmantle."')
    assert without_name_scraps(said, ["Brakka Ironmantle"]) == said


def test_a_possessive_never_aims_an_action() -> None:
    # scen188, 2026-12-12: "attacks the watchman with his shortsword" saved "(at Brakka Ironmantle)".
    prose = "Fennick Quill attacks the watchman with his shortsword"
    people = [{"id": "fq", "name": "Fennick Quill"}, {"id": "bi", "name": "Brakka Ironmantle", "pronoun": "he"}]
    items = [_aimed_item("do", "Fennick Quill", "Brakka Ironmantle", "attacks the watchman with his shortsword")]
    assert grounded(items, prose, people, None)[0]["fields"]["target"] is None
    shoves = [_aimed_item("do", "Fennick Quill", "Brakka Ironmantle", "shoves him aside")]
    aimed = grounded(shoves, "Fennick Quill shoves him aside", people, None)
    assert aimed[0]["fields"]["target"] == "Brakka Ironmantle"


def test_the_seats_target_option_says_it_is_the_narrations_you() -> None:
    # scen198 fennick: the watchman's "You... you're not supposed to be in here" was aimed at the watchman himself.
    from zephyrex.extensions.ai_chat.Reformat import label_questions, prose_parts

    parts = prose_parts(PROSE)
    state, questions = label_questions(parts, ["Mags", "Wren"], "Wren")
    target = next(question for key, question in questions.items() if key.startswith("target_"))
    assert target["criteria"]["Wren"] == 'the player\'s character, whom the narration calls "you"'
    assert target["criteria"]["Mags"] == ""
    # The state is unchanged: a state line moved a speaker in the one-shots.
    assert state == label_questions(parts, ["Mags", "Wren"])[0]


def test_one_known_only_by_sight_is_offered_as_they_are_seen() -> None:
    # scen198 b9: "The half-orc roars and drives a fist at her head" was credited to Brakka with bare names as options
    # (one-shots decide198z/aa: the half-orc's blows his 4 of 30 bare, 21 of 30 with the description).
    from zephyrex.extensions.ai_chat.Reformat import label_questions, prose_parts

    parts = prose_parts(PROSE)
    state, questions = label_questions(parts, ["Mags", "Wren"], "Wren", {"Mags": "the barrel-armed landlady"})
    speaker = next(question for key, question in questions.items() if key.startswith("speaker_"))
    target = next(question for key, question in questions.items() if key.startswith("target_"))
    assert speaker["criteria"]["Mags"] == "the barrel-armed landlady"
    assert speaker["criteria"]["Wren"] == ""
    assert target["criteria"]["Mags"] == "the barrel-armed landlady"
    assert target["criteria"]["Wren"] == 'the player\'s character, whom the narration calls "you"'
    assert state == label_questions(parts, ["Mags", "Wren"])[0]


def test_a_stranger_is_never_an_options_description() -> None:
    # scen199: the bartender's gossip went to Brakka Ironmantle, the first listed, while "Bartender" was offered as
    # "a stranger" (one-shots decide199d: Brakka 14 of 14; with no description, the bartender 14 of 14).
    from zephyrex.extensions.ai_chat.Reformat import label_questions, prose_parts

    parts = prose_parts(PROSE)
    _state, questions = label_questions(parts, ["Brakka", "Bartender"], None, {"Bartender": "a stranger"})
    speaker = next(question for key, question in questions.items() if key.startswith("speaker_"))
    assert speaker["criteria"]["Bartender"] == ""


def test_whom_a_tag_says_it_to_never_says_it() -> None:
    # scen199's landlady: "The landlady (to Fennick Quill): ..." named only the seat outside the quotes, and her words
    # were saved as Fennick's own.
    prose = (
        "The landlady blinks at you, then shakes her head.\n\n"
        'The landlady (to Fennick Quill): "That woman? Grey cloak, you mean? Nah, not her."'
    )
    people = [
        {"id": "mags", "name": "Mags Thornbury", "unnamed_as": "the barrel-armed landlady"},
        {"id": "fen", "name": "Fennick Quill"},
    ]
    items = [
        {
            "fields": {"kind": "say", "speaker": "Mags Thornbury", "target": None, "manner": None},
            "text": "That woman? Grey cloak, you mean? Nah, not her.",
            "closed": True,
            "from_parts": True,
        }
    ]
    assert grounded(items, prose, people, "Fennick Quill")[0]["fields"]["speaker"] == "Mags Thornbury"
