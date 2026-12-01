"""Titres, descriptions et tags YouTube (en anglais)."""

HOOKS = [
    "Wait for the drop… 🎧",
    "Turn the sound ON 🔊",
    "The ending hits different 🎧",
    "Can it escape before the drop? 👀",
    "Headphones recommended 🎧",
]


def youtube_title(title: str, artist: str) -> str:
    song = f"{title} - {artist}" if artist else title
    t = f"Can the ball escape? 🎵 {song} #shorts"
    if len(t) > 100:
        t = f"Can the ball escape? 🎵 {title} #shorts"
    return t[:100]


def youtube_description(title: str, artist: str, index: int = 0) -> str:
    hook = HOOKS[index % len(HOOKS)]
    credit = f"{title} by {artist}" if artist else title
    return (f"{hook}\n\n"
            f"🎵 Music: {credit}\n\n"
            "The music stays muffled until the ball breaks through the rings. "
            "Subscribe for a new song every day!\n\n"
            "#ballescape #satisfying #music #shorts #physics")


def youtube_tags(title: str, artist: str) -> list[str]:
    tags = [title, artist, f"{title} {artist}".strip(), "ball escape", "can the ball escape",
            "satisfying", "music", "bouncing ball", "physics simulation", "shorts"]
    out, total = [], 0
    for t in tags:
        if not t:
            continue
        t = t[:100]
        if total + len(t) > 480:
            break
        out.append(t)
        total += len(t)
    return out
