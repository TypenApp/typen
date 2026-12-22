"""
Playful "vocabulary age" data: approximate first-attestation years for words that carry an
era with them, plus the era labels. The rest of the vocabulary age comes from how rare the
words you use are (see `metrics.vocabulary_age`). This is a bundled, hand-curated table
(no network lookup, no per-user data) and is a game, not linguistics.
"""

from __future__ import annotations

from typing import Final

# Year each word is first recorded in English, roughly (c. dates rounded).
ERA_YEARS: Final[dict[str, int]] = {
    # Old and medieval English
    "thou": 900, "thee": 900, "thy": 900, "thine": 900, "hath": 900, "doth": 900,
    "hither": 900, "thither": 900, "whither": 900, "whence": 1100, "thence": 1100,
    "hence": 1200, "ere": 900, "betwixt": 1000, "anon": 1100, "nay": 1200, "yea": 900,
    "forsooth": 1300, "verily": 1300, "whilst": 1300, "perchance": 1350, "albeit": 1380,
    "wherefore": 1250, "henceforth": 1380, "heretofore": 1400, "hitherto": 1400,
    "notwithstanding": 1380, "wherein": 1200, "whereby": 1300, "thereof": 1200,
    "behold": 900, "beseech": 1200, "alas": 1250, "woe": 900, "knight": 900, "castle": 1100,
    "feast": 1200, "sword": 900, "dragon": 1200, "quest": 1300, "realm": 1290, "yonder": 1300,
    "morrow": 1200, "fortnight": 900, "maiden": 900, "kingdom": 900, "oath": 900,
    # Tudor / Elizabethan / early modern
    "methinks": 1500, "prithee": 1580, "naught": 1000, "aught": 1000,
    "twixt": 1500, "oft": 1300, "amongst": 1500, "mayhap": 1530,
    "ado": 1300, "wherewithal": 1520, "peruse": 1480, "bedlam": 1400, "gadzooks": 1650,
    "swashbuckler": 1560, "pedantic": 1590, "assassination": 1600, "dwindle": 1590, "premeditated": 1600,
    # Georgian / Victorian "gaslight": 1810,
    "telegram": 1850, "telegraph": 1794, "locomotive": 1815, "railway": 1800, "steamship": 1810,
    "photograph": 1839, "hansom": 1840,
    "scientist": 1833, "dinosaur": 1841, "bicycle": 1868, "telephone": 1840,
    "typewriter": 1868, "phonograph": 1877, "hullo": 1880,
    # 20th century
    "automobile": 1890, "aeroplane": 1870, "airplane": 1900, "cinema": 1890, "radio": 1900,
    "television": 1900, "jazz": 1912, "robot": 1920, "penicillin": 1929, "radar": 1940, "software": 1958, "microwave": 1930, "laser": 1960, "internet": 1974, "email": 1982, "website": 1993,
    "online": 1950, "offline": 1950, "download": 1977, "upload": 1980,
    "database": 1962, "app": 1985, "pixel": 1969, "modem": 1958, "spreadsheet": 1982,
    # 21st century
    "blog": 1999, "podcast": 2004, "selfie": 2002, "emoji": 1997, "hashtag": 2007,
    "smartphone": 1995, "wifi": 1999, "bluetooth": 1997, "youtube": 2005, "facebook": 2004,
    "twitter": 2006, "tweet": 2006, "retweet": 2009, "instagram": 2010, "tiktok": 2016,
    "cryptocurrency": 2011, "blockchain": 2008, "bitcoin": 2008,
    "ghosting": 2014, "doomscrolling": 2018, "unfriend": 2003,
    "streaming": 1970, "livestream": 2007, "chatbot": 1994, "chatgpt": 2022, "ai": 1955,
    "crowdfunding": 2006, "influencer": 2008, "meme": 1976, "vlog": 2000, "gif": 1987,
    "covid": 2020, "emojis": 1997, "wifi-enabled": 2005,
}

# Era labels by blended year, oldest first: (exclusive upper bound, label, blurb).
ERAS: Final[tuple[tuple[int, str, str], ...]] = (
    (1500, "Medieval", "Your words have been round the block since before printing."),
    (1700, "Elizabethan", "You would hold your own at the Globe Theatre."),
    (1900, "Victorian", "A well-bred turn of phrase with a dash of the parlour."),
    (1990, "Modern", "Plain-spoken, well-travelled, and fit for a newspaper."),
    (10_000, "Contemporary", "Fresh off the press, straight from today's feeds."),
)


def era_for_year(year: int) -> tuple[str, str]:
    """(label, blurb) for a blended vocabulary year."""
    for bound, label, blurb in ERAS:
        if year < bound:
            return label, blurb
    return ERAS[-1][1], ERAS[-1][2]
