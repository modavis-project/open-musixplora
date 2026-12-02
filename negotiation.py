"""Select a supported representation using weighted HTTP media ranges."""


def representation(accept, choices):
    if not accept or len(accept) > 4096:
        return choices[0]
    ranges = []
    for idx, raw in enumerate(accept.lower().split(",")[:40]):
        token, *params = raw.strip().split(";")
        value = 1.0
        for param in params:
            key, sep, quality = param.strip().partition("=")
            if sep and key == "q":
                try:
                    value = float(quality)
                except ValueError:
                    value = 0
                if not 0 <= value <= 1:
                    value = 0
        ranges.append((token.strip(), value, idx))
    preferences = []
    for n, media in enumerate(choices):
        best = None
        for token, quality, idx in ranges:
            if token == media:
                specificity = 2
            elif token == media.partition("/")[0] + "/*":
                specificity = 1
            elif token == "*/*":
                specificity = 0
            else:
                continue
            rank = (specificity, -idx)
            if best is None or rank > best[0]:
                best = rank, quality
        if best is not None and best[1] > 0:
            preferences.append((best[1], best[0][0], -n, media))
    return max(preferences)[3] if preferences else choices[0]
