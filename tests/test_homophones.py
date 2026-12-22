"""
Commonly confused real words: possessive/contraction pairs beyond its/it's, and the
homophone rules in `typen.core.homophones`. Each case is typed through a real session so
the retroactive (look-ahead) path is exercised exactly as in the daemon. Every rule has a
matching "leave it alone" case, because a correct sentence must never be rewritten.
"""

from __future__ import annotations

import pytest
from tests.test_core_standard import _type_string

from typen.core.engine import TypenEngine
from typen.core.homophones import resolve_current_homophone, resolve_retro_homophone
from typen.core.its_resolver import decide_pronoun_form
from typen.input.session_state import InputSessionManager
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager


@pytest.fixture(scope="module")
def resources() -> ResourceManager:
    return ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)


def _typed(resources: ResourceManager, text: str) -> str:
    session = InputSessionManager(engine=TypenEngine(resources))
    return _type_string(session, text).lower()


FIXES = [
    # your / you're
    ("your going to love it ", "you're going to love it "),
    ("your the best ", "you're the best "),
    ("your good to go ", "you're good to go "),
    ("your kidding me ", "you're kidding me "),
    ("you're car is red ", "your car is red "),
    ("you're own fault ", "your own fault "),
    # their / they're
    ("their going home ", "they're going home "),
    ("their not here ", "they're not here "),
    ("they're house is big ", "their house is big "),
    # whose / who's
    ("whose going to the party ", "who's going to the party "),
    ("whose coming tonight ", "who's coming tonight "),
    ("who's car is this ", "whose car is this "),
    ("who's turn is it ", "whose turn is it "),
    # its / it's: ordinals and 'normal' are now decided by the third word
    ("its normal to feel tired ", "it's normal to feel tired "),
    # lets / let's
    ("lets go home ", "let's go home "),
    ("so lets see ", "so let's see "),
    ("it let's you type ", "it lets you type "),
    # affect / effect
    ("it had a big affect on me ", "it had a big effect on me "),
    ("the side affects are bad ", "the side effects are bad "),
    ("this will effect the result ", "this will affect the result "),
    ("it doesn't effect me ", "it doesn't affect me "),
    # accept / except
    ("i except your offer ", "i accept your offer "),
    ("everyone accept for me ", "everyone except for me "),
    # quiet / quite
    ("it was quiet good ", "it was quite good "),
    ("that's quiet a lot ", "that's quite a lot "),
    ("please be quite. ", "please be quiet. "),
    ("peace and quite ", "peace and quiet "),
    # weather / whether
    ("i dont know weather or not ", "i don't know whether or not "),
    ("i wonder weather it works ", "i wonder whether it works "),
    ("the whether is nice ", "the weather is nice "),
    # to / too
    ("it is way to much ", "it is way too much "),
    ("it's to late now ", "it's too late now "),
    ("i want too go home ", "i want to go home "),
    ("we went too the shop ", "we went to the shop "),
    ("me to. ", "me too. "),
    ("i have too much work ", "i have too much work "),
    ("we went too far ", "we went too far "),
    ("it was going too fast ", "it was going too fast "),
    ("i had to many drinks ", "i had too many drinks "),
    # then / than
    ("than we left ", "then we left "),
    ("back than it was fine ", "back then it was fine "),
    # were / where / we're
    ("were are you ", "where are you "),
    ("were is my phone ", "where is my phone "),
    ("i know were you live ", "i know where you live "),
    ("they we're happy ", "they were happy "),
    ("they where going home ", "they were going home "),
    # breath / breathe
    ("take a deep breathe ", "take a deep breath "),
    ("just breath in ", "just breathe in "),
    ("i can't breath ", "i can't breathe "),
    # advice / advise
    ("can you advice me ", "can you advise me "),
    ("please advice ", "please advise "),
    ("thanks for the advise ", "thanks for the advice "),
    # lose / loose
    ("i dont want to loose my keys ", "i don't want to lose my keys "),
    ("the knot came lose ", "the knot came loose "),
    ("a lose fit ", "a loose fit "),
    # lead / led, past / passed, new / knew, here / hear
    ("she has lead the team ", "she has led the team "),
    ("it was lead by experts ", "it was led by experts "),
    ("he past the test ", "he passed the test "),
    ("we walked passed the shop ", "we walked past the shop "),
    ("i new that ", "i knew that "),
    ("a brand knew car ", "a brand new car "),
    ("i can here you ", "i can hear you "),
    ("come over hear. ", "come over here. "),
    # supposed / used / due / allowed / piece
    ("you are suppose to wait ", "you are supposed to wait "),
    ("i'm getting use to it ", "i'm getting used to it "),
    ("it was do to the rain ", "it was due to the rain "),
    ("you are not aloud ", "you are not allowed "),
    ("a peace of cake ", "a piece of cake "),
]

KEEPS = [
    "i like your car ",
    "your and my house ",
    "your good friend ",
    "give it your all. ",
    "about your going away ",
    "the man whose dog barked ",
    "who's there ",
    "it lets you type ",
    "she lets the dog out ",
    "it's next to the door ",
    "its normal behaviour ",
    "it's high time ",
    "the effect was huge ",
    "to effect change ",
    "it will affect the result ",
    "everything except the blue one ",
    "i accept the terms ",
    "it was quiet at night ",
    "keep quiet please ",
    "to quiet the crowd ",
    "quite good ",
    "the weather is nice ",
    "whether or not ",
    "i spoke to many people ",
    "talk to many people ",
    "i talked to many people ",
    "i have to go ",
    "the places where we met ",
    "over there where the trees are ",
    "it was quiet so i slept ",
    "let me know whether you can come ",
    "he led the team to victory ",
    "the past few days ",
    "it's too late ",
    "me too ",
    "better than ever ",
    "more than we expected ",
    "rather than that ",
    "were you there ",
    "you were right ",
    "where are you ",
    "i'll show you where parking is ",
    "take a breath ",
    "breathe in ",
    "good advice ",
    "i advise you ",
    "listen to advice from experts ",
    "don't lose it ",
    "a loose fit ",
    "she will lead the team ",
    "the lead singer ",
    "in the past ",
    "he passed the test ",
    "we got passed the ball ",
    "a new car ",
    "i knew that ",
    "come here ",
    "come hear the band ",
    "i can hear you ",
    "peace of mind ",
    "a piece of cake ",
    "we use to-do lists ",
    "read aloud ",
    "i could of course ",
]


@pytest.mark.parametrize(("typed", "expected"), FIXES)
def test_confusable_is_fixed(resources: ResourceManager, typed: str, expected: str) -> None:
    assert _typed(resources, typed) == expected


@pytest.mark.parametrize("typed", KEEPS)
def test_correct_sentence_is_left_alone(resources: ResourceManager, typed: str) -> None:
    assert _typed(resources, typed) == typed.lower()


def test_pronoun_pairs_share_the_its_evidence_model() -> None:
    assert decide_pronoun_form("your", None, "going") == "you're"
    assert decide_pronoun_form("you're", "love", "car") == "your"
    assert decide_pronoun_form("their", None, "not") == "they're"
    assert decide_pronoun_form("whose", None, "coming") == "who's"
    assert decide_pronoun_form("who's", None, "fault") == "whose"
    # ambiguous follower waits for the third word
    assert decide_pronoun_form("your", None, "beautiful") is None
    assert decide_pronoun_form("your", None, "beautiful", "face") is None
    assert decide_pronoun_form("your", None, "beautiful", clause_end=True) == "you're"
    # coordination and possessive gerunds are not contraction evidence
    assert decide_pronoun_form("your", None, "and") is None
    assert decide_pronoun_form("your", "about", "going") is None


def test_homophone_rules_are_pure() -> None:
    assert resolve_current_homophone("whether", "the", "", " ") == "weather"
    assert resolve_current_homophone("whether", "know", "", " ") is None
    assert resolve_retro_homophone("", "weather", "or") == "whether"
    assert resolve_retro_homophone("it", "lets", "you") is None
    assert resolve_retro_homophone("", "lets", "go") == "let's"
    assert resolve_retro_homophone("it", "let's", "you") == "lets"
