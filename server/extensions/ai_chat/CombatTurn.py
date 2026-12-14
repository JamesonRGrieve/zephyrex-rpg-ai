# SPDX-License-Identifier: AGPL-3.0-or-later
"""An AI-run combatant's turn (contract combat_turn): the questions over the VTT's combat_options, and the
picks read back. A decision model chooses only among the options the VTT lists, so nothing is invented;
the VTT's take_combat_action resolves them with its own rolls.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

COMBAT: dict[str, Any] = CONTRACT["combat_turn"]


def described(action: Mapping[str, Any], grappling: bool = False) -> str:
    """One of the VTT's actions as an option's description: what it is in words, its numbers after (contract
    combat_turn.action_described, by the action's kind; a kind it doesn't know is said as "other"). ``grappling``:
    the VTT offers its grapple and shoves this turn (kind "unarmed"), so an Unarmed Strike is said as blows only
    (contract combat_turn.$action_beside_unarmed)."""
    templates: Mapping[str, str] = COMBAT["action_described"]
    name = str(action.get("name") or "")
    # An action the line names in other words than its own, said in those (contract combat_turn.$action_named).
    named: Mapping[str, str] = {
        **(COMBAT.get("action_named") or {}),
        **((COMBAT.get("action_beside_unarmed") or {}) if grappling else {}),
    }
    template = named.get(name) or templates.get(str(action.get("kind") or ""), templates["other"])
    summary = str(action.get("summary") or "")
    text = template.replace("{{name}}", name.lower() if action.get("kind") == "attack" else name)
    return text.replace("{{summary}}", summary) if summary else re.sub(r"\s*\(\{\{summary\}\}\)", "", text)


def combat_questions(
    options: Mapping[str, Any],
    name: str,
    who: str,
    by_line: bool = False,
    seen_as: Mapping[str, Sequence[str]] | None = None,
    sides: Mapping[str, str] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, str], dict[str, str]]:
    """The questions for one turn (action, target), asked together, and what each answer picks:
    (questions, action label → action id, target label → person id). None asked off its turn. ``by_line``:
    the person's own turn, their line read for which option it describes (contract action_question_line).
    ``seen_as``: each target's descriptions by person id (the wiki's unnamed_as and aliases), said beside its side, so a
    line that names someone as the party sees them aims at them (contract combat_turn.$target_seen_as). ``sides``: each
    target's side toward this combatant by person id (side_toward), else hostile or friendly from the VTT's flag."""
    if not options.get("turn") or not options.get("action_available"):
        return {}, {}, {}
    actions = [one for one in options.get("actions") or [] if one.get("id") and one.get("name")]
    # Reach checked (Zephyrex VTT ba2f55d): an action that needs a target and reaches no one is no legal choice, and
    # the decider chooses only from those (a melee weapon with no one adjacent, a spell with no one in range). Actions
    # without a target (Dash), and every action while reach is unchecked, stay as the VTT offers them.
    # A melee attack at someone a move brings within reach (Zephyrex VTT d0200cf's approach_targets) is as legal.
    if options.get("reach") == "checked":
        actions = [one for one in actions if not one.get("needs_target") or aimable(one)]
    if not actions:
        return {}, {}, {}
    hold = str(COMBAT["hold"])
    grappling = any(one.get("kind") == "unarmed" for one in actions)
    by_action = {str(one["name"]): str(one["id"]) for one in actions}
    questions: dict[str, dict[str, Any]] = {
        "action": {
            "type": "choice",
            "instructions": str(COMBAT["action_question_line" if by_line else "action_question"])
            .replace("{{name}}", name)
            .replace("{{who}}", who.strip() or name)
            .replace("{{hold}}", hold),
            # Hold described (Self Hosted AI's e2b bench, 2026-12-04: with it, 38/38 person's-turn actions against
            # 29/38 bare; every miss bare was a line naming an action never offered, a spell or a punch).
            # Each said in words, its numbers after (contract combat_turn.$action_described).
            "criteria": {
                **{str(one["name"]): described(one, grappling) for one in actions},
                hold: str(COMBAT["hold_line" if by_line else "hold_turn"]),
            },
        }
    }
    reachable = {target for one in actions for target in aimable(one)}
    targets = [one for one in options.get("targets") or [] if str(one.get("person_id")) in reachable]
    # The hostile first: a combatant aims at its enemies unless the story says otherwise.
    targets.sort(key=lambda one: not one.get("hostile"))
    by_target = {str(one["name"]): str(one["person_id"]) for one in targets if one.get("name")}
    said_as: Mapping[str, str] = COMBAT["target_described"]
    if by_target:
        unchecked = f" {COMBAT['reach_unchecked']}" if options.get("reach") == "unchecked" else ""
        questions["target"] = {
            "type": "choice",
            "instructions": str(COMBAT["target_question_line" if by_line else "target_question"]).replace(
                "{{name}}", name
            )
            + unchecked,
            # Each said as a side (contract combat_turn.$target_described).
            "criteria": {
                str(one["name"]): said_as[target_side(one, sides)].replace("{{name}}", name)
                + _seen_as((seen_as or {}).get(str(one.get("person_id"))) or (), str(one["name"]))
                for one in targets
                if one.get("name")
            },
        }
    return questions, by_action, by_target


def side_toward(own: str | None, theirs: str | None, hostile: bool) -> str:
    """Where a target stands toward a combatant: "hostile" when the two are enemies (the VTT's pairwise flag),
    "friendly" only when both hold the same side toward the party (friendly, or both hostile to it), else "apart".
    scen198's described, 2026-12-13: with no flag read as friendly, Garrow Venn's target question put the neutral
    landlady, the dice man and the bystanders "on Garrow Venn's side", and the half-orc the party had just fought among
    them."""
    if hostile:
        return "hostile"
    return "friendly" if own is not None and own == theirs and own in ("friendly", "hostile") else "apart"


def target_side(target: Mapping[str, Any], sides: Mapping[str, str] | None) -> str:
    """A target's side as worked out (side_toward), else the VTT's flag alone."""
    if sides is not None and str(target.get("person_id")) in sides:
        return sides[str(target.get("person_id"))]
    return "hostile" if target.get("hostile") else "friendly"


def _seen_as(descriptions: Sequence[str], name: str) -> str:
    """A target's other descriptions, said after its side ("on Garrow Venn's side; seen as the barrel-armed landlady"),
    or nothing when it has none but its name."""
    shown: list[str] = []
    for one in descriptions:
        text = str(one or "").strip()
        if text and text.casefold() != name.casefold() and text.casefold() not in (seen.casefold() for seen in shown):
            shown.append(text)
    return str(COMBAT["target_seen_as"]).replace("{{descriptions}}", ", ".join(shown)) if shown else ""


def _named_in(line: str, name: str) -> bool:
    """Whether ``line`` names ``name``: in full, or by its first word (``Dorn`` for Dorn Ironmantle), as a word."""
    words = [name.strip(), *([name.split()[0]] if len(name.split()) > 1 and len(name.split()[0]) > 2 else [])]
    return any(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", line, re.IGNORECASE) for word in words if word)


#: A possessive word ("Saffi's", "the ghoul's", curled or straight): it names whose something is.
_POSSESSIVE = re.compile(r"\b[\w-]+['\u2019]s\b")

#: Words a line uses that never single out a target (verbs of the attack, the weapon's hand, articles).
_PLAIN = {
    "with",
    "their",
    "them",
    "they",
    "then",
    "into",
    "onto",
    "from",
    "that",
    "this",
    "your",
    "will",
    "while",
    "attacks",
    "attack",
    "strikes",
    "strike",
    "swings",
    "swing",
    "hits",
    "hit",
    "slashes",
    "stabs",
    "shoots",
    "fires",
    "casts",
    "throws",
    "charges",
    "lunges",
    "again",
    "nearest",
    "nearer",
    "other",
    "another",
    # Where, not whom (build96's Tavern Start: "punches the half-orc's mate" landed on Saffi Lark, "who plays beside
    # the dice table", by "beside").
    "beside",
    "behind",
    "before",
    "after",
    "around",
    "across",
    "near",
    "toward",
    "towards",
    "under",
    "over",
    "about",
    "against",
    "among",
    "between",
    "through",
    "inside",
    "outside",
    "upon",
    "past",
}


def _words(text: str, owners: bool = True) -> set[str]:
    """A text's telling words: a hyphened word whole ("half-orc" is not "half-elf"), its possessive's ending dropped.
    ``owners`` False: what a target is called or told of leaves its owners out, since "the half-orc's two mates" are
    not the half-orc (scen201's Tavern Start, 2026-12-14: "kicks a stool into the half-orc's knees" tied Brannoc
    Two-Fists with Brannoc's Mates on "half-orc", and the seat's blow landed on the mates)."""
    found = re.findall(r"[a-z][a-z'\u2019-]*[a-z]", text.lower())
    kept = (word for word in found if owners or not re.search(r"['\u2019]s$", word))
    return {word for word in (re.sub(r"['\u2019]s$", "", one) for one in kept) if len(word) >= 4 and word not in _PLAIN}


def _singular(word: str) -> str:
    """A word's singular, roughly: "rivermen" riverman, "guards" guard, "thieves" thief, "bodies" body."""
    if word.endswith("men") and len(word) > 4:
        return word[:-3] + "man"
    if word.endswith("ves") and len(word) > 4:
        return word[:-3] + "f"
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith("ss") and len(word) > 4:
        return word[:-1]
    return word


def _matches(said: str, known: str) -> bool:
    """One line word against one target word: the same, singular or plural ("the nearest riverman" is one of Ysolde's
    Rivermen: run99's Pell swung at no one for ten rounds), or one the start of the other at five letters or more
    ("watchman" and "watch")."""
    if said == known or _singular(said) == _singular(known):
        return True
    short, long = sorted((said, known), key=len)
    return len(short) >= 5 and long.startswith(short)


def _owned(line: str, targets: Sequence[Mapping[str, Any]], about: Mapping[str, str]) -> set[str]:
    """The line's telling words, an owner left out when what it owns names a target: "knocks the half-orc's mate off his
    feet" aims at the mate, never the half-orc, while "the half-orc's knees" aims at the half-orc (scen201's Tavern
    Start, 2026-12-14, with Brannoc's Mates beside Brannoc Two-Fists)."""
    told = [
        _words(f"{one.get('name') or ''} {about.get(str(one['person_id']), '')}", owners=False)
        for one in targets
        if one.get("person_id")
    ]
    tokens = re.findall(r"[a-z][a-z'\u2019-]*[a-z]", line.lower())
    owners = {
        re.sub(r"['\u2019]s$", "", word)
        for at, word in enumerate(tokens)
        if re.search(r"['\u2019]s$", word)
        and any(_matches(after, known) for after in tokens[at + 1 : at + 3] for words in told for known in words)
    }
    return _words(line) - owners


def line_target(
    line: str,
    targets: Sequence[Mapping[str, Any]],
    about: Mapping[str, str],
    actor: str = "",
    called: Mapping[str, str] | None = None,
) -> str | None:
    """The one target the person's line names (build91's suite: "strikes the ghoul" was played on the bishop, "attacks
    the watchman" on Ysolde for ten rounds): each target read by its label and what the world says of them (``about``:
    name, aliases, summary, tags, by person id). The line's words that only the actor's name or every target share
    single out no one. None unless exactly one target scores highest."""
    # A target's full name said whole singles them out (scen106's corin: "at The Magistrate's Boatmen" tied with
    # Magistrate Corwin Aldous on "magistrate" and "boatmen", his summary naming his boatmen).
    whole = [
        str(one["person_id"])
        for one in targets
        if one.get("person_id")
        and str(one.get("name") or "").strip()
        and str(one.get("name")).strip().lower() != actor.strip().lower()
        # Said whole, and not as an owner ("at Magistrate Corwin Aldous's boat" aims at the boat, not at him).
        and re.search(rf"(?<!\w){re.escape(str(one['name']).strip())}(?!\w|['\u2019]s\b)", line, re.IGNORECASE)
    ]
    if len(whole) == 1:
        return whole[0]
    said = _owned(line, targets, about) - _words(actor)
    # What each is called (name, aliases, how the party sees them) decides before what the world says of them
    # (scen200's Tavern Start, 2026-12-14: "kicks a stool into the half-orc's knees" tied the half-orc dockhand with
    # Tobin Reddle, whose summary tells of the half-orc accusing him, and the seat's blow was never struck).
    if called:
        first = line_target(line, targets, called, actor)
        if first is not None:
            return first
    known = {
        str(one["person_id"]): _words(f"{one.get('name') or ''} {about.get(str(one['person_id']), '')}", owners=False)
        for one in targets
        if one.get("person_id")
    }
    if not said or not known:
        return None
    shared = set.intersection(*known.values()) if len(known) > 1 else set()
    scores = {
        who: sum(1 for word in said if any(_matches(word, one) for one in words - shared))
        for who, words in known.items()
    }
    best = max(scores.values())
    leaders = [who for who, score in scores.items() if score == best]
    return leaders[0] if best > 0 and len(leaders) == 1 else None


def aimable(action: Mapping[str, Any]) -> set[str]:
    """Whom an action can be aimed at this turn: those in reach, and those a move first brings within it (the VTT's
    approach_targets, melee attacks only)."""
    return {str(one) for one in [*(action.get("targets") or []), *(action.get("approach_targets") or [])]}


def action_choice(answers: Mapping[str, Any] | None) -> Any:
    """The action an answer picks: an action whenever the actions together outweigh holding, that action the likeliest
    of them; else hold. A turn's choices split one wish to strike across each weapon, so holding often led alone with a
    minority (scen106's silverrun: "attacks the nearest pirate", hold 0.45 against 0.55 split over six weapons, ten
    rounds in round 1). Self Hosted AI's offline score of the scen106 turns (2026-12-09), where the actor has a foe:
    150/150 AI turns and 31/32 person's turns summed, against 58/150 and 13/32 by the likeliest alone; any margin
    over hold only lost. An answer without scores keeps its choice."""
    answer = (answers or {}).get("action") or {}
    chosen = answer.get("choice")
    scores = answer.get("scores")
    hold = str(COMBAT["hold"])
    if not isinstance(scores, Mapping) or hold not in scores:
        return chosen
    acts = {
        str(name): float(score)
        for name, score in scores.items()
        if str(name) != hold and isinstance(score, (int, float))
    }
    if not acts:
        return chosen
    return max(acts, key=lambda name: acts[name]) if sum(acts.values()) >= float(scores[hold]) else hold


#: The action kinds that strike, shove or grab whom they're aimed at (the VTT's attacks, and its Grapple and Shoves:
#: Zephyrex VTT 43b6e05): never at a friend the line's own action doesn't name.
_STRIKES = ("attack", "unarmed")


def _unspoken(line: str) -> str:
    """The line without its quoted speech: what the person does, not what they say."""
    return re.sub(r"\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", " ", line)


def combat_pick(
    answers: Mapping[str, Any] | None,
    options: Mapping[str, Any],
    by_action: Mapping[str, str],
    by_target: Mapping[str, str],
    line: str | None = None,
    about: Mapping[str, str] | None = None,
    actor: str = "",
    called: Mapping[str, str] | None = None,
) -> dict[str, Any] | None:
    """The action to take ({action_id, target_ids}), or None to hold (or an answer outside the options). An attack on a
    friendly target is taken only when the person's own ``line`` names them (build89's suite, The Red Hand Bandits: a
    hay cart sent "into the two bandits by the well" came back as Sera Hallowell attacking Dorn Ironmantle, her own
    party's); an AI-run turn never strikes a friend."""
    chosen = action_choice(answers)
    action_id = by_action.get(str(chosen)) if chosen else None
    if action_id is None:
        return None
    action = next(one for one in options.get("actions") or [] if str(one.get("id")) == action_id)
    if not action.get("needs_target"):
        return {"action_id": action_id, "target_ids": []}
    aimed = ((answers or {}).get("target") or {}).get("choice")
    target = by_target.get(str(aimed)) if aimed else None
    # The person's own line names its target: that one, whatever the decision model chose.
    allowed = aimable(action)
    reachable = [one for one in options.get("targets") or [] if str(one.get("person_id")) in allowed]
    # A blow, shove or grab is aimed by what the line does, never by whom it speaks to (scen202's combat-trip).
    if line and action.get("kind") in _STRIKES:
        line = _unspoken(line)
    named = line_target(line, reachable, about or {}, actor, called) if line else None
    if named is None and line and action.get("kind") in _STRIKES:
        # An attack whose words fit a friend as well as a foe is aimed at the foe they fit (run105e's goblin ambush,
        # 2026-12-08: "shoots the nearest goblin with her longbow" fitted Snikkit and Grukka, the party's own goblin
        # guide, so no one was singled out and the fight sat in round 1 for ten turns). A friend is still struck only
        # when the line names them alone.
        named = line_target(line, [one for one in reachable if one.get("hostile")], about or {}, actor, called)
    if named is not None:
        target = named
    elif line:
        # A person's line that names no one in the fight is never aimed by a guess (run99's chaos-corin: "casts fire
        # bolt at the half-orc", no half-orc in the fight, struck Ysolde at 0.19 among seven): the decision's target
        # must be sure enough (contract decide_certainty "Combat: line target"), else nothing is resolved.
        sure = float(CONTRACT["decide_certainty"].get("Combat: line target", 0.0))
        probability = ((answers or {}).get("target") or {}).get("probability")
        if isinstance(probability, (int, float)) and float(probability) < sure:
            return None
    if target is None or target not in allowed:
        return None
    # Out of reach but a move away: the VTT moves them first, then strikes or dashes (Zephyrex VTT d0200cf; scen184's
    # jump-the-watchman: a shortsword at a watchman across the room "matched nothing" ten rounds running).
    taken: dict[str, Any] = {"action_id": action_id, "target_ids": [target]}
    if target not in {str(one) for one in action.get("targets") or []}:
        taken["approach"] = True
    aimed_at: Mapping[str, Any] = next(
        (one for one in options.get("targets") or [] if str(one.get("person_id")) == target), {}
    )
    if action.get("kind") in _STRIKES and aimed_at and not aimed_at.get("hostile"):
        # A friend is struck, shoved or grabbed only by the line's own action, never by what it says aloud (scen202's
        # combat-trip: "Brakka, he's all yours!" then "knocks the half-orc's mate off his feet" shoved Brakka, and the
        # VTT turned her on the seat for ten rounds).
        if not line or not line.strip() or (named != target and not _named_in(line, str(aimed_at.get("name") or ""))):
            return None
        # Named only as an owner, a friend is not the one struck (run100's Tavern Start, brannoc's jealous: "sees a
        # stranger with a hand on Saffi's knee ... and punches him" was played as Brannoc hitting Saffi Lark, his own
        # sweetheart, for 7): the line without its possessives must still name them.
        # A name that is itself possessive ("The Magistrate's Boatmen"), said whole, names them, not an owner (scen106's
        # corin, 2026-12-09: seven Fire Bolts "at The Magistrate's Boatmen" struck no one, "Boatmen" alone tying with
        # the magistrate whose summary mentions his boatmen).
        whole = str(aimed_at.get("name") or "")
        if _POSSESSIVE.search(whole) and re.search(rf"(?<!\w){re.escape(whole)}(?!\w)", line, re.IGNORECASE):
            return taken
        # A target's whole name as an owner goes whole ("at Magistrate Corwin Aldous's boat" leaves no "Magistrate
        # Corwin" behind to name him), then any other owner.
        plain = line
        for one in reachable:
            owner = str(one.get("name") or "").strip()
            if owner:
                plain = re.sub(rf"(?<!\w){re.escape(owner)}['\u2019]s\b", " ", plain, flags=re.IGNORECASE)
        plain = _POSSESSIVE.sub(" ", plain)
        if line_target(plain, reachable, about or {}, actor, called) != target and not _named_in(plain, whole):
            return None
    return taken


def aim_choices(
    answers: Mapping[str, Any] | None, options: Mapping[str, Any], by_action: Mapping[str, str]
) -> list[str]:
    """Whom the answer's action could be aimed at, by name, foes first: the person's question when their line names
    the action and not its target. None when no action was chosen or it takes no target."""
    chosen = action_choice(answers)
    action_id = by_action.get(str(chosen)) if chosen else None
    action = next((one for one in options.get("actions") or [] if str(one.get("id")) == action_id), None)
    if action is None or not action.get("needs_target"):
        return []
    allowed = aimable(action)
    reachable = [
        one for one in options.get("targets") or [] if str(one.get("person_id")) in allowed and one.get("name")
    ]
    ordered = [one for one in reachable if one.get("hostile")] + [one for one in reachable if not one.get("hostile")]
    return list(dict.fromkeys(str(one["name"]) for one in ordered))


def _stance_word(value: Any) -> str:
    """An attitude as its word: the word itself, or a record's attitude, disposition or stance (live run, build58,
    2026-11-24: the wiki's current attitude came as a record, and combat_check crashed with "unhashable type:
    'dict'", so no fight ever opened)."""
    if isinstance(value, Mapping):
        value = value.get("attitude") or value.get("disposition") or value.get("stance") or ""
    return value if isinstance(value, str) else ""


def combat_stances(
    people: Sequence[Mapping[str, Any]],
    party: Sequence[str],
    chat_dispositions: Mapping[str, Mapping[str, str]],
    attitudes: Mapping[str, Mapping[str, str]],
    named: Sequence[str],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Each combatant's stance from their own disposition toward the others (the operator, 2026-11-24:
    "Combat sides should be based on character disposition not blanket red team and blue team"): the
    chat's dispositions (the story's latest) over the wiki's current attitude, each read as a stance
    (contract stance_of). Returns (stances {id: {stance, hostile_to}}, the questions for those the fight line
    names, keyed disposition_<id>: the story may have turned them). Anyone with no stance is left to the VTT,
    which reads the wiki's rows and offers what it can't settle as open_choices. The party is friendly."""
    here = {str(one["id"]): str(one.get("name") or "") for one in people}
    party_ids = [one for one in (str(p) for p in party) if one in here]
    named_ids = {str(one) for one in named}
    stance_of: Mapping[str, str] = COMBAT["stance_of"]
    stances: dict[str, dict[str, Any]] = {}
    questions: dict[str, dict[str, Any]] = {}
    for who, name in here.items():
        toward: dict[str, str] = {}
        for source in (attitudes, chat_dispositions):
            regard = dict(source.get(who) or {})
            # The wiki's attitude toward the party as a whole ("party", 5bf4e75): toward each PC here, below any
            # pair of its own.
            party_word = _stance_word(regard.pop("party", ""))
            if party_word in stance_of:
                for pc in party_ids:
                    if pc != who:
                        toward.setdefault(pc, stance_of[party_word])
            for other, value in regard.items():
                word = _stance_word(value)
                if str(other) in here and str(other) != who and word in stance_of:
                    toward[str(other)] = stance_of[word]
        hostile_to = [other for other, stance in toward.items() if stance == "hostile"]
        if who in party_ids:
            stances[who] = {"stance": "friendly", "hostile_to": [one for one in hostile_to if one not in party_ids]}
            continue
        if toward:
            to_party = [toward[one] for one in party_ids if one in toward]
            stance = "hostile" if "hostile" in to_party else "friendly" if "friendly" in to_party else "neutral"
            stances[who] = {"stance": stance, "hostile_to": hostile_to}
        if who in named_ids:
            known = ", ".join(f"{toward[other]} toward {here[other]}" for other in toward)
            questions[f"disposition_{who}"] = {
                "type": "choice",
                "instructions": str(COMBAT["disposition_question"])
                .replace("{{name}}", name)
                .replace("{{known}}", str(COMBAT["disposition_known"]).replace("{{stances}}", known) if known else ""),
                "criteria": dict(COMBAT["stances"]),
            }
    return stances, questions


def answered_stances(
    stances: Mapping[str, Mapping[str, Any]],
    answers: Mapping[str, Any] | None,
    questions: Mapping[str, Any],
    party: Sequence[str],
) -> dict[str, dict[str, Any]]:
    """The stances with the decision model's answers in (one among the three stances only; any other answer
    leaves what was recorded, or nothing, so the VTT's own rule stands for them). Someone it answers hostile is
    hostile to the whole party, beside whomever else they were recorded hostile to."""
    found = {who: dict(stance) for who, stance in stances.items()}
    for key in questions:
        choice = ((answers or {}).get(key) or {}).get("choice")
        if choice not in COMBAT["stances"]:
            continue
        who = key.removeprefix("disposition_")
        hostile_to = list((found.get(who) or {}).get("hostile_to") or [])
        # "Against the party" is against all of it, the seat included (scen198 garrow, 2026-12-13: the wiki named
        # Brannoc hostile to the four authored PCs only, the decision model answered him "against the party", and his
        # foes stayed those four, so Garrow, the seat, was no foe of his).
        if choice == "hostile":
            hostile_to = list(dict.fromkeys([*hostile_to, *(str(one) for one in party if str(one) != who)]))
        found[who] = {"stance": str(choice), "hostile_to": hostile_to if choice == "hostile" else []}
    return found


def open_questions(choices: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """The VTT's open choices (a stance it couldn't settle: {person_id, name, toward, toward_name, reason,
    options}), one question each, among the VTT's own options only. Keyed open_<n>."""
    questions: dict[str, dict[str, Any]] = {}
    for index, choice in enumerate(choices):
        options = [str(one) for one in choice.get("options") or [] if str(one) in COMBAT["stances"]]
        if not options or not choice.get("person_id"):
            continue
        questions[f"open_{index}"] = {
            "type": "choice",
            "instructions": str(COMBAT["open_question"])
            .replace("{{name}}", str(choice.get("name") or "they"))
            .replace("{{toward}}", str(choice.get("toward_name") or "the others"))
            .replace("{{reason}}", str(choice.get("reason") or "")),
            "criteria": {one: str(COMBAT["stances"][one]) for one in options},
        }
    return questions


def defaulted_choices(
    choices: Sequence[Mapping[str, Any]], party: Sequence[str], named: Sequence[str]
) -> dict[str, dict[str, str]]:
    """The VTT's open choices that are never the decision model's (live run, 2026-11-24: it made the party's own
    Tam hostile to the seat, and the ferryman hostile to Tam, when the line named only the creature attacked):
    a party member toward another party member is friendly; anyone the fight's line doesn't name is neutral,
    a bystander. Keyed open_<n> as open_questions keys them; the rest are asked."""
    members = {str(one) for one in party}
    in_line = {str(one) for one in named}
    preset: dict[str, dict[str, str]] = {}
    for index, choice in enumerate(choices):
        options = [str(one) for one in choice.get("options") or []]
        who = str(choice.get("person_id") or "")
        toward = str(choice.get("toward") or "")
        if who in members and toward in members and "friendly" in options:
            preset[f"open_{index}"] = {"choice": "friendly"}
        elif who not in in_line and "neutral" in options:
            preset[f"open_{index}"] = {"choice": "neutral"}
    return preset


def turns_taken(
    named: Sequence[Mapping[str, Any]],
    answers: Mapping[str, Any] | None,
    stances: Sequence[str],
    level: float,
    party: Sequence[str] = (),
) -> list[tuple[str, str]]:
    """Mid-fight, who changes side and to what, as (person_id, stance): only a stance the contract knows, other than
    theirs, read at the level or above (contract decide_certainty "Combat: turn sides"); an answer with no probability
    is taken as it is. Below it they keep theirs (scen106's pell: the rivermen "hesitate", turned neutral at 0.41,
    and the fight ended with no one down). One hostile already, but not to all of ``party``, who reads hostile is
    taken too: they turn on the rest of it (scen106's brakka: the watchman, hostile to Fennick and Maelis, levelled
    his blade at Brakka, who drew steel, and stayed friendly to her through ten rounds)."""
    turns: list[tuple[str, str]] = []
    for one in named:
        answer = (answers or {}).get(f"disposition_{one['person_id']}")
        if not isinstance(answer, Mapping):
            continue
        picked = answer.get("choice")
        probability = answer.get("probability")
        spared = [str(other) for other in party if str(other) != str(one["person_id"])]
        spared = [other for other in spared if other not in {str(foe) for foe in one.get("hostile_to") or []}]
        if picked not in stances or (picked == one.get("disposition") and not (picked == "hostile" and spared)):
            continue
        if isinstance(probability, (int, float)) and float(probability) < level:
            continue
        turns.append((str(one["person_id"]), str(picked)))
    return turns


def settled(
    choices: Sequence[Mapping[str, Any]],
    answers: Mapping[str, Any] | None,
    hostile_now: Mapping[str, Sequence[str]],
) -> list[dict[str, Any]]:
    """The set_disposition calls the answers make: {person_id, disposition, hostile_to}, hostile_to their
    present enemies with the one this choice is toward added (hostile) or taken out (otherwise)."""
    calls: list[dict[str, Any]] = []
    for index, choice in enumerate(choices):
        picked = ((answers or {}).get(f"open_{index}") or {}).get("choice")
        if picked not in [str(one) for one in choice.get("options") or []] or picked not in COMBAT["stances"]:
            continue
        who = str(choice["person_id"])
        toward = str(choice.get("toward") or "")
        enemies = [str(one) for one in hostile_now.get(who) or [] if str(one) != toward]
        if picked == "hostile" and toward:
            enemies.append(toward)
        calls.append({"person_id": who, "disposition": str(picked), "hostile_to": enemies})
    return calls


_STRIKE = (
    r"(?:swings?|swung|throws?|threw|thrusts?|lunges?|jabs?|punch(?:es)?|kicks?|stabs?|slash(?:es)?|strikes?|struck|"
    r"attacks?|hurls?|fires?|shoots?|shot|charges?|leaps?|springs?|rush(?:es)?|brings?|drives?|smashes|slams?)"
)
#: A blow aimed "at" or "into" someone after a striking verb, or a verb that takes its target directly.
_AIMED = re.compile(rf"\b{_STRIKE}\b[^.!?]*?\b(?:at|into)\s+(?P<target>[^.!?,;:]+)", re.IGNORECASE)
_DIRECT = re.compile(
    r"\b(?:attacks?|stabs?|strikes?|struck|punch(?:es)?|kicks?|slash(?:es)?|tackles?|grabs?)\s+(?P<target>[^.!?,;:]+)",
    re.IGNORECASE,
)


def assaults(
    line: str, people: Sequence[Mapping[str, Any]], party: Sequence[str], seen: Any = None
) -> list[tuple[str, str]]:
    """Who the line has strike whom, as (attacker, target) ids: a sentence opening with someone's name (or how the
    party sees them) and a blow aimed at someone (run100's brakka, chat e203a515: "Brakka Ironmantle ... swings it at
    the half-orc" and "Brannoc Two-Fists swings a meaty fist at your head" opened no fight, as Brannoc, never named by
    the first and asked about by the second, came out friendly). "you" and "your" are the party. ``seen`` reads a
    target by how the party sees someone (BLL_AI_Combat.seen_as_in)."""
    party_ids = [str(one) for one in party]

    def names_of(one: Mapping[str, Any]) -> list[str]:
        return [str(one.get("name") or ""), *(str(alias) for alias in one.get("aliases") or [])]

    def opens(sentence: str, one: Mapping[str, Any]) -> bool:
        start = re.sub(r"^(?:the|a|an)\s+", "", sentence.lower())
        return any(
            name and start.startswith(re.sub(r"^(?:the|a|an)\s+", "", name.lower()) + " ") for name in names_of(one)
        )

    def hit(target: str) -> list[str]:
        if re.search(r"\b(?:you|your)\b", target, re.IGNORECASE):
            return party_ids
        from zephyrex.extensions.ai_chat.MapStep import _named  # type: ignore[import-not-found]

        by_name = [str(one["id"]) for one in people if _named(target, one)]
        return by_name or sorted(seen(target, people) if seen else [])

    found: list[tuple[str, str]] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", line):
        sentence = re.sub(r"^[\s\"'“”*_]+", "", sentence)
        attacker = next((one for one in people if opens(sentence, one)), None)
        if attacker is None:
            continue
        for match in (*_AIMED.finditer(sentence), *_DIRECT.finditer(sentence)):
            for target in hit(match.group("target")):
                pair = (str(attacker["id"]), target)
                if target != pair[0] and pair not in found:
                    found.append(pair)
    return found


def assailed(pairs: Sequence[tuple[str, str]], party: Sequence[str]) -> list[str]:
    """The people outside the party a line's blows set against it: whoever strikes one of the party, and whoever one
    of the party strikes."""
    members = {str(one) for one in party}
    against: list[str] = []
    for attacker, target in pairs:
        foe = attacker if attacker not in members and target in members else None
        foe = foe or (target if attacker in members and target not in members else None)
        if foe and foe not in against:
            against.append(foe)
    return against
