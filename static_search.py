"""Build edition-bound search data readable on an ordinary static web host."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import gzip
from itertools import groupby
import json
from pathlib import Path
import re
import sqlite3
import tempfile

from build_portable_records import registered_edition
from catalogue import Catalogue, FAMILIES, folded, opened
from editions import selected
import snapshot_access as places
from zlib import crc32


FORMAT = "openMusiXplora-static-search/1"
CARD_PAGE = 512
LEXICAL_PAGE_BYTES = 256 * 1024
EXACT_BUCKETS = 512
SHORT_BUCKETS = 256
TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
QUALITY = {"names": 1, "terms": 2, "history": 2, "identifiers": 3}


def compact(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def write_gzip(path, data):
    path.write_bytes(gzip.compress(data, compresslevel=5, mtime=0))


def postings(ordered):
    """Encode each sorted ordinal delta plus its 2-bit field priority."""
    last = 0
    values = []
    for number, quality in sorted(ordered.items()):
        values.append(4 * (number - last) + quality)
        last = number
    return values


class Buckets:
    """Small balanced files for complete keys, including literal IDs and vocabulary membership."""
    def __init__(self, folder, name, count):
        self.folder, self.name, self.count = folder, name, count
        self.buffers = [bytearray(b"[") for _ in range(count)]

    def add(self, bucket_key, key, values):
        data = self.buffers[crc32(bucket_key.encode()) % self.count]
        data.extend(compact([key, values]))
        data.append(44)

    def finish(self):
        for n, data in enumerate(self.buffers):
            if data[-1:] == b",":
                data.pop()
            data.append(93)
            write_gzip(self.folder / f"{self.name}-{n}.json.gz", data)
        self.buffers.clear()


class Lexicon:
    """Bound lexical page sizes and index their first and last word for prefix queries."""
    def __init__(self, folder):
        self.folder, self.pages = folder, []
        self.data = bytearray()
        self.first = self.last = None

    def flush(self):
        if self.data:
            self.data[-1] = 93
            write_gzip(self.folder / f"terms-{len(self.pages)}.json.gz", self.data)
            self.pages.append([self.first, self.last])
            self.data.clear()

    def add(self, word, values):
        if not self.data:
            self.data.append(91)
            self.first = word
        self.last = word
        self.data.extend(compact([word, values]))
        self.data.append(44)
        if len(self.data) >= LEXICAL_PAGE_BYTES:
            self.flush()


def card_rows(cat):
    with opened(cat.index) as index:
        rows = [tuple(row) for row in index.execute("SELECT n,id,type,label,status FROM cards")]
    for _, _, card in places.extra_search_entries(cat):
        rows.append((None, card["id"], card["type"], card["label"], card["record_status"]))
    family_order = {family: i for i, family in enumerate(FAMILIES)}
    return sorted(rows, key=lambda r: (family_order[r[2]], r[1]))


def all_words(cat, ordinals, primary_words, supplemental):
    """FTS5 exposes the indexed projection even though its full-text table is contentless."""
    with closing(sqlite3.connect(":memory:", uri=True)) as db:
        db.execute("attach ? as catalogue", (cat.index.resolve().as_uri() + "?mode=ro&immutable=1",))
        db.execute("create virtual table temp.word_index using fts5vocab(catalogue,ft,instance)")
        cursor = db.execute("select term,doc,col from word_index")
        extras = iter(sorted(supplemental))
        extra = next(extras, None)
        for word, occurrence in groupby(cursor, key=lambda r: r[0]):
            while extra is not None and extra < word:
                yield extra, supplemental[extra]
                extra = next(extras, None)
            matches = {}
            if word == extra:
                matches.update(supplemental[extra])
                extra = next(extras, None)
            for _, source_number, column in occurrence:
                n = ordinals[source_number]
                priority = 0 if word in primary_words[n] else QUALITY[column]
                if priority < matches.get(n, 4):
                    matches[n] = priority
            yield word, matches
        while extra is not None:
            yield extra, supplemental[extra]
            extra = next(extras, None)


def write_words(cat, folder, ordinals, primary_words, supplemental):
    lexicon = Lexicon(folder)
    short = Buckets(folder, "prefix", SHORT_BUCKETS)
    prefixes = {}
    for word, matches in all_words(cat, ordinals, primary_words, supplemental):
        if len(word) >= 4:
            lexicon.add(word, postings(matches))
        for prefix in list(prefixes):
            if not word.startswith(prefix):
                short.add(prefix, prefix, postings(prefixes.pop(prefix)))
        for length in range(1, min(3,len(word)) + 1):
            target = prefixes.setdefault(word[:length], {})
            for n, priority in matches.items():
                if priority < target.get(n, 4):
                    target[n] = priority
    for prefix, matches in prefixes.items():
        short.add(prefix, prefix, postings(matches))
    short.finish()
    lexicon.flush()
    return lexicon.pages


def generate(root, folder):
    edition = registered_edition(root)
    cat = Catalogue(root)
    exact = Buckets(folder, "keys", EXACT_BUCKETS)
    ordinals, by_id = {}, {}
    supplemental = defaultdict(dict)
    counts = Counter()
    primary_words = []
    cards = card_rows(cat)
    for n, (source_n, ident, family, label, status) in enumerate(cards):
        if ident in by_id:
            raise ValueError("Repeated original ID in static catalogue: " + repr(ident))
        by_id[ident] = n
        label_key = folded(label)
        words = frozenset(TOKEN.findall(label_key))
        primary_words.append(words)
        exact.add(folded(ident), "i" + ident, [n])
        exact.add(label_key, "l" + label_key, [n])
        if source_n is None:
            for token in words:
                supplemental[token][n] = 0
            for token in TOKEN.findall(folded(ident)):
                supplemental[token].setdefault(n, 3)
        else:
            ordinals[source_n] = n
        counts[family] += 1
    for start in range(0, len(cards), CARD_PAGE):
        page = [[ident, label, status] for _,ident,_,label,status in cards[start:start+CARD_PAGE]]
        write_gzip(folder / f"cards-{start // CARD_PAGE}.json.gz", compact(page))

    with opened(cat.index) as index:
        for value, group in groupby(index.execute("SELECT key,n FROM exact ORDER BY key,n"), key=lambda r:r[0]):
            exact.add(value, "a"+value, sorted(ordinals[r[1]] for r in group))
        for value, group in groupby(index.execute("SELECT concept,n FROM membership ORDER BY concept,n"), key=lambda r:r[0]):
            exact.add(value, "v"+value, sorted(ordinals[r[1]] for r in group))
    for value, identifiers in cat.concordance_search.items():
        exact.add(value, "a"+value, sorted(by_id[ident] for ident in identifiers if ident in by_id))
    for ident, place in places.snapshot()["places"].items():
        if ident not in by_id:
            continue
        for item in place.get("identifiers", []):
            for key in (item.get("value"), item.get("uri")):
                if key:
                    norm = folded(key)
                    exact.add(norm, "a"+norm, [by_id[ident]])
        for name in place.get("names", []):
            if isinstance(name, dict):
                name = name.get("value") or name.get("label")
            if isinstance(name, str):
                for word in TOKEN.findall(folded(name)):
                    supplemental[word].setdefault(by_id[ident], 1)
    exact.finish()
    pages = write_words(cat, folder, ordinals, primary_words, supplemental)
    vocabulary = sorted(json.loads(edition.vocabulary.read_bytes()), key=lambda item: item["id"])
    write_gzip(folder / "vocabulary.json.gz", compact(vocabulary))
    manifest = {"format": FORMAT, "edition": {"id":edition.id,"number":edition.number}, "total":len(cards),
                "families":list(FAMILIES), "counts":{f:counts[f] for f in FAMILIES}, "pageSize":CARD_PAGE,
                "exactBuckets":EXACT_BUCKETS,"shortBuckets":SHORT_BUCKETS,"termPages":pages,
                "vocabularyCount":len(vocabulary)}
    (folder / "index.json").write_bytes(compact(manifest) + b"\n")
    return manifest


def build(edition_root, discovery_dir):
    root, target = Path(edition_root).resolve(), Path(discovery_dir).resolve()
    if target.exists() or target.is_relative_to(root):
        raise ValueError("Use a new discovery directory outside the retained edition")
    with tempfile.TemporaryDirectory(prefix=".discovery-", dir=target.parent) as temp:
        stage = Path(temp) / "data"
        stage.mkdir()
        with selected(registered_edition(root)):
            result = generate(root, stage)
        stage.rename(target)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    data = build(args.edition, args.destination)
    print(json.dumps({k:data[k] for k in ("edition", "total", "counts", "vocabularyCount")}))
