"""The showcase data file bound to the packet it presents.

Round 35 red team Minor 2. The showcase README states that
every figure and quoted line on the page comes from the one
real packet shipped in the repository under the examples
folder, and no shipped reading checked the data file
against that packet, so a falsified figure in the data file
passed every gate. This module is that reading. It parses
the data file by named field, and a field it cannot find
fails the reading rather than passing it, and it re-derives
every figure and quoted line from the packet manifest and
the packet text at run time, so the data file cannot drift
from the packet without a refusal here. The reading refuses
a facts block that carries a bound field twice, because the
page reads a repeated field at its last value while a first
match reading reads its first, and it reads the verified
field as a field value rather than as words standing
anywhere in the block. Every key this reading counts
stands counted in the bare spelling and under either
quote style alike, a quoted string standing in the key
position standing read as a key and never skipped as
a string, so a bound field or a tier key carried twice
under any mix of spellings refuses the reading, and
the one instance of a key stands read at its value
whichever spelling it carries. A key in a block
this reading counts is a name followed by a colon,
and a name standing where a key is expected with a
parenthesis after it refuses the reading outright,
in the plain form and behind the word get or the
word set or the word async and behind a star
alike, so a bound field or a tier key carried a
second time in the accessor form or the method
form refuses as one carried twice in a spelling
does. A name and its parenthesis standing after a
colon stand in the value position and are no key,
and standing inside a string or a comment they
stand read as nothing. The key position takes
whitespace and comments alike between a key and its
colon, and a comment standing where a separator stands
reads as whitespace in every place the readings scan
one, before a key and between a colon and its value
and between one entry and the next as between a key
and its colon, while the words inside a comment stand
read as nothing, no key and no value standing counted
from inside one. A bracket opening where a key is
expected, at the head of a block this reading counts
or after one of its commas, refuses the reading
outright whatever stands inside the brackets, the
walk reading no expression and counting no key and
no value from inside one, so a computed property
name refuses in every form of the device, the one
name form and the expression forms alike. A bracket
standing after a colon stands in the value position
and is no key, and an array or a nested shape
standing as a value moves no verdict. A spread element
standing where an entry is expected in a block this
reading counts, at its head or after one of its commas,
refuses the reading outright whatever its operand, an
object or a name or a call alike, because the reading
cannot see inside the operand and the page applies the
spread in its order, so a bound field or a tier key or
a fact key carried inside a spread element refuses as
one carried twice in a spelling does. A spread standing
inside a value, in a nested object or an array standing
as a value, is no entry of the block and moves no
verdict, no figure and no quoted line this reading binds
standing inside a value, and the one value whose
interior stands read, the facts array of a tier, refuses
a spread standing between its entries on its totality
as it refuses every character standing outside them, and
a spread standing inside one of its entries refuses on
the ground of this passage as a spread in any counted
block does. The tier blocks stand
located by their identifier under either quote style,
the spelling the tier set reading takes, and every
locator here takes its key over whitespace and
comments alike, and the tier locator reads an
identifier only where it stands outside a comment
and a string, a pattern standing inside one starting
no block and bounding none. It refuses a fact label repeated
inside one tier on the same ground, the page rendering its
facts in file order. It binds the four tier names against
the tier headings the packet itself prints, and it reads
the manifest excerpt its top level whole, every key the
excerpt carries standing in the manifest at the same value,
so a field added at a value the manifest does not carry
refuses the reading as a changed one does. The tier facts stand
read under a parse that normalizes quote style and
spacing and takes the entries of the facts array one by
one, every entry standing read in full or the reading
refusing, so a label repeated in a spelling the shipped
format does not use stands read and refused as one in
the shipped format is. A fact entry carries a label and
a value and no other key. The label set of each tier
stands held at exactly the labels this reading binds
for that tier, so a fact planted under a fresh label
refuses the reading as a dropped fact does, and the
packet facts block stands held the same way, its keys
at exactly the fields this reading binds. The tier set
of the data file stands read in file order and held at
the four tiers, so a fifth tier refuses the reading
whether or not it carries a tokens fact. One value on
the
page stands deliberately unbound, the call sites fact in
the second tier, because it is a prose paraphrase of the
packet outcome rather than a figure or a quoted line, and
the packet lines under it stand read by the packet checker
already. The page also renders the requirement sentence of
the README install heads up in its own install section,
and that sentence carries the git floor the extractor
enforces at its input door, so this module reads the page
itself beside its data file and holds the floor words of
the rendering against the sentence the README carries. A
floor figure or a floor wording on the page that differs
from that sentence refuses here as a falsified figure in
the data file does.
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "showcase" / "app" / "data" / "packet.ts"
PAGE_PATH = ROOT / "showcase" / "app" / "page.tsx"
README_PATH = ROOT / "README.md"
PACKET_DIR = ROOT / "examples" / "example-packet-991ac6a"
TIER_IDS = ("T0", "T1", "T2", "T3")


def strict_loads(text):
    """JSON read the way the shipped readers read it.

    A repeated key in an object refuses the read, so a
    manifest carrying two values for one field cannot
    stand behind a figure here.
    """

    def hook(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError("repeated key " + key)
            out[key] = value
        return out

    return json.loads(text, object_pairs_hook=hook)


def require(pattern, text, name, flags=0):
    match = re.search(pattern, text, flags)
    if match is None:
        raise AssertionError("no match for " + name)
    return match


def _skip_string(text, start):
    """The index just past the string opening at start."""
    quote = text[start]
    index = start + 1
    while index < len(text):
        if text[index] == "\\":
            index += 2
            continue
        if text[index] == quote:
            return index + 1
        index += 1
    raise AssertionError("an unterminated string stands")


def _skip_comment(text, index):
    """The index just past the comment opening at index."""
    if text.startswith("//", index):
        end = text.find("\n", index)
        return len(text) if end < 0 else end
    end = text.find("*/", index + 2)
    if end < 0:
        raise AssertionError("an unterminated comment stands")
    return end + 2


def _skip_separator(text, index):
    """The index past the separators standing at index.

    Whitespace and comments stand together as the
    separators of the data file its language, a comment
    in either form standing read as whitespace and its
    words read as nothing.
    """
    while index < len(text):
        if text[index] in " \t\r\n":
            index += 1
            continue
        if text.startswith("/*", index) or (
            text.startswith("//", index)
        ):
            index = _skip_comment(text, index)
            continue
        return index
    return index


def _paren_carried(text, index, word):
    """Whether the word at the key position carries a parenthesis.

    The word stands where a key is expected and no
    colon stands after it, the index standing just
    past the word. A parenthesis standing after the
    word itself carries it, and so does a parenthesis
    standing after a second name the word introduces,
    the word get or set or async standing before a
    bare or quoted name with a star standing before
    that name in the generator form, so the accessor
    forms and the method forms stand carried on the
    one rule.
    """
    probe = _skip_separator(text, index)
    if probe < len(text) and text[probe] == "(":
        return True
    if word not in ("get", "set", "async"):
        return False
    if probe < len(text) and text[probe] == "*":
        probe = _skip_separator(text, probe + 1)
    if probe < len(text) and text[probe] in "\"'":
        probe = _skip_string(text, probe)
    else:
        end = probe
        while end < len(text) and (
            text[end].isalnum() or text[end] == "_"
        ):
            end += 1
        if end == probe:
            return False
        probe = end
    probe = _skip_separator(text, probe)
    return probe < len(text) and text[probe] == "("


def _top_level_entries(text):
    """The properties at the top level of an object body.

    The walk skips string values whole and tracks the
    brace and bracket depth, so a name standing inside a
    nested object, an array or a string is no property
    of this object. A string standing in the key
    position, with a colon after its close and nothing
    between but whitespace and comments, stands read
    as a key of that name instead of skipped, so a key
    spelled under either quote style stands counted
    beside the same key spelled bare. A comment standing
    in the body stands skipped whole wherever it stands,
    its words read as nothing. The walk tracks where a
    key is expected, at the head of the body and after
    each comma standing at the top level, and a bracket
    opening in that position refuses the reading
    outright whatever stands inside the brackets, its
    content read as nothing, while a bracket standing
    after a colon stands in the value position and is
    no key and stands depth counted as any bracket does.
    A name standing where a key is expected with a
    parenthesis after it, in the plain form or behind
    the word get or set or async or a star, refuses
    the reading outright on the same ground, the
    parenthesis standing where the probe wants a
    colon, while a name and its parenthesis standing
    after a colon stand in the value position and
    move no verdict.
    A spread element standing where a key is expected,
    three dots at the head of the body or after a top
    level comma, refuses the reading outright whatever
    its operand, the refusal standing at the first dot
    before the operand stands read at all, while a
    spread standing after a colon stands in the value
    position and is no entry and a spread standing
    inside a nested shape stands depth counted with it.
    Each entry stands as a name and its value where the
    value is a string, and as a name and None where it
    is not.
    """
    entries = []
    depth = 0
    expect_key = True
    index = 0
    while index < len(text):
        char = text[index]
        if char == "/" and text[index + 1:index + 2] in (
            "/", "*"
        ):
            index = _skip_comment(text, index)
            continue
        if char in "\"'":
            stop = _skip_string(text, index)
            if depth == 0:
                probe = _skip_separator(text, stop)
                if probe < len(text) and text[probe] == ":":
                    name = text[index + 1:stop - 1]
                    probe = _skip_separator(text, probe + 1)
                    if probe < len(text) and (
                        text[probe] in "\"'"
                    ):
                        end = _skip_string(text, probe)
                        entries.append(
                            (name, text[probe + 1:end - 1])
                        )
                        expect_key = False
                        index = end
                        continue
                    entries.append((name, None))
                    expect_key = False
                    index = probe
                    continue
                if (
                    expect_key
                    and probe < len(text)
                    and text[probe] == "("
                ):
                    raise AssertionError(
                        "a key stands carried with "
                        "a parenthesis in the block"
                    )
            index = stop
            continue
        if char == "[" and depth == 0:
            if expect_key:
                raise AssertionError(
                    "a computed property name stands "
                    "in the block"
                )
            depth += 1
            index += 1
            continue
        if char in "{[":
            depth += 1
            index += 1
            continue
        if char in "}]":
            depth -= 1
            index += 1
            continue
        if depth == 0 and char == ",":
            expect_key = True
            index += 1
            continue
        if depth == 0 and char == ":":
            expect_key = False
            index += 1
            continue
        if (
            char == "."
            and depth == 0
            and expect_key
            and text[index:index + 3] == "..."
        ):
            raise AssertionError(
                "a spread element stands in the block"
            )
        if depth == 0 and (char.isalpha() or char == "_"):
            end = index
            while end < len(text) and (
                text[end].isalnum() or text[end] == "_"
            ):
                end += 1
            name = text[index:end]
            probe = _skip_separator(text, end)
            if probe < len(text) and text[probe] == ":":
                probe = _skip_separator(text, probe + 1)
                if probe < len(text) and text[probe] in "\"'":
                    stop = _skip_string(text, probe)
                    entries.append(
                        (name, text[probe + 1:stop - 1])
                    )
                    expect_key = False
                    index = stop
                    continue
                entries.append((name, None))
                expect_key = False
                index = probe
                continue
            if expect_key and _paren_carried(
                text, end, name
            ):
                raise AssertionError(
                    "a key stands carried with "
                    "a parenthesis in the block"
                )
            index = end
            continue
        index += 1
    return entries


def _array_objects(body):
    """The object spans at the top level of an array body.

    Every character of the body must stand inside one of
    the spans or in the separators and comments between
    them, so an entry the object reading cannot take
    refuses the reading instead of passing it unseen.
    """
    spans = []
    covered = [False] * len(body)
    depth = 0
    start = None
    index = 0
    while index < len(body):
        char = body[index]
        if char == "/" and body[index + 1:index + 2] in (
            "/", "*"
        ):
            stop = _skip_comment(body, index)
            for pos in range(index, stop):
                covered[pos] = True
            index = stop
            continue
        if char in "\"'":
            stop = _skip_string(body, index)
            if start is not None:
                for pos in range(index, stop):
                    covered[pos] = True
            index = stop
            continue
        if char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0 and start is not None:
                spans.append((start, index + 1))
                for pos in range(start, index + 1):
                    covered[pos] = True
                start = None
        index += 1
    if start is not None or depth != 0:
        raise AssertionError("an entry stands unclosed")
    for pos, char in enumerate(body):
        if not covered[pos] and char not in " \t\r\n,":
            raise AssertionError(
                "the array carries an entry "
                "the reading cannot take"
            )
    return spans


SEPARATOR = r"(?:\s|/\*[\s\S]*?\*/|//[^\n]*)*"

FACT_KEYS = (
    "label", "commitSubject", "base", "head", "filesChanged",
    "hunks", "addedLines", "deletedLines", "packetTokens",
    "packetLines", "verified",
)

TIER_FACT_LABELS = {
    "T0": (
        "Tokens in this packet", "Files", "The files",
        "The commit",
    ),
    "T1": (
        "Tokens in this packet", "Files", "Hunks",
        "Added lines", "Deleted lines",
    ),
    "T2": (
        "Tokens in this packet", "Files searched",
        "Test files found",
        "Call sites outside the changed files",
    ),
    "T3": (
        "Tokens in this packet", "Files",
        "Cap note printed in this packet",
        "Blame for the changed ranges",
    ),
}

TIER_OBJECT_KEYS = ("id", "name", "carries", "facts")


def refuse_repeated_fields(block, keys):
    """Refuse a facts block that carries a bound field twice.

    The page reads a repeated field at its last value
    while a first match reading reads its first, so a
    block carrying any bound field twice stands refused
    before any figure is read from it. The count stands
    taken through the walk, so a field carried twice
    under any mix of the bare spelling and the two
    quoted spellings stands counted twice.
    """
    names = facts_block_keys(block)
    repeated = [
        key for key in keys if names.count(key) > 1
    ]
    if repeated:
        raise AssertionError(
            "repeated field " + ", ".join(repeated)
        )


def facts_block_keys(block):
    """The keys of the packet facts block at its top level."""
    start = block.index("{")
    end = block.rindex("}")
    return [
        name for name, _value in
        _top_level_entries(block[start + 1:end])
    ]


def require_facts_keys(block):
    """Refuse a facts block its keys off the bound set.

    The block stands read whole, so a field the reading
    does not name refuses it as a field dropped from it
    does, and each key stands at most once.
    """
    keys = facts_block_keys(block)
    if len(keys) != len(set(keys)):
        raise AssertionError("a facts key stands repeated")
    if set(keys) != set(FACT_KEYS):
        raise AssertionError(
            "the facts block its keys stand "
            "off the bound set"
        )


def _id_search(text, pattern, start, limit=None):
    """The span of a match standing outside cover.

    The scan skips strings and comments whole, so an
    identifier pattern standing inside a comment or a
    string stands found by no search here.
    """
    if limit is None:
        limit = len(text)
    index = start
    while index < limit:
        char = text[index]
        if char in "\"'":
            index = _skip_string(text, index)
            continue
        if char == "/" and text[index + 1:index + 2] in (
            "/", "*"
        ):
            index = _skip_comment(text, index)
            continue
        match = re.match(pattern, text[index:limit])
        if match is not None:
            return index, index + match.end()
        index += 1
    return None


def tier_block_of(tiers_text, tier):
    """The block of one tier, located by its identifier.

    The identifier stands searched in either quote
    style, the spelling the tier set reading takes, so
    a tier spelled in single quotes stands located as
    one spelled in double quotes is, and the block runs
    to the next tier its identifier or to the close of
    the tiers array. The search stands outside comments
    and strings, so an identifier pattern standing
    inside a comment or a string starts no block and
    bounds none.
    """
    pattern = (
        r"id" + SEPARATOR + ":" + SEPARATOR
        + r"[\"']" + tier + r"[\"']"
    )
    found = _id_search(tiers_text, pattern, 0)
    if found is None:
        raise AssertionError(
            "no match for the block of tier " + tier
        )
    start, after = found
    close = tiers_text.find("\n];", start)
    limit = close if close >= 0 else len(tiers_text)
    following = _id_search(
        tiers_text,
        r"id" + SEPARATOR + ":" + SEPARATOR + r"[\"']T",
        after, limit,
    )
    ends = []
    if following is not None:
        ends.append(following[0])
    if close >= 0:
        ends.append(close)
    if not ends:
        return tiers_text[start:]
    return tiers_text[start:min(ends)]


def tier_key_value(block, key):
    """The one value of a key of a tier object.

    The key stands counted through the walk in every
    spelling it can carry, so a second instance spelled
    under quotes refuses the reading as a second
    instance spelled bare does, and the one instance
    stands read at its value whichever spelling it
    carries.
    """
    values = [
        value for name, value in _top_level_entries(block)
        if name == key
    ]
    if len(values) != 1 or values[0] is None:
        raise AssertionError(
            "the " + key + " key of a tier object "
            "stands unread or repeated"
        )
    return values[0]


def _facts_array_body(block):
    """The body of the facts array of one tier block."""
    match = require(
        r"(?m)^\s*[\"']?facts[\"']?" + SEPARATOR + ":",
        block, "the facts key",
    )
    start = _skip_separator(block, match.end())
    if start >= len(block) or block[start] != "[":
        raise AssertionError("the facts array stands unopened")
    depth = 0
    index = start
    while index < len(block):
        char = block[index]
        if char == "/" and block[index + 1:index + 2] in (
            "/", "*"
        ):
            index = _skip_comment(block, index)
            continue
        if char in "\"'":
            index = _skip_string(block, index)
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return block[start + 1:index]
        index += 1
    raise AssertionError("the facts array stands unclosed")


def tier_facts(block, tier):
    """The fact dictionary of one tier block, read whole.

    The page renders a tier its facts in file order, so
    a label carried twice would print both values, and
    a dictionary taking one of them in silence would
    pass a page carrying a figure the packet does not
    stand behind. The entries of the facts array stand
    read one by one under a parse that normalizes quote
    style and spacing, every entry standing read in full
    or the reading refusing, each entry carrying a label
    and a value and no other key, and the label set
    stands held at the labels this reading binds for
    the tier, so a fact under a fresh label refuses as
    a dropped fact does.
    """
    facts = {}
    body = _facts_array_body(block)
    for start, end in _array_objects(body):
        entries = _top_level_entries(body[start + 1:end - 1])
        props = {}
        for name, value in entries:
            if value is None:
                raise AssertionError(
                    "a fact of tier " + tier
                    + " carries no string value"
                )
            if name in props:
                raise AssertionError(
                    "repeated property " + name
                    + " in one fact of tier " + tier
                )
            props[name] = value
        if set(props) != {"label", "value"}:
            raise AssertionError(
                "a fact of tier " + tier
                + " carries keys off the label "
                + "and value pair"
            )
        label = props["label"]
        if label in facts:
            raise AssertionError(
                "repeated fact label " + label
                + " in tier " + tier
            )
        facts[label] = props["value"]
    if set(facts) != set(TIER_FACT_LABELS[tier]):
        raise AssertionError(
            "the fact labels of tier " + tier
            + " stand off the bound set"
        )
    return facts


def require_tier_object_keys(block, tier):
    """Refuse a tier object its keys off the four it carries.

    The object carries its identifier, its name, its
    carries prose and its facts, each at most once, and
    a further key refuses the reading.
    """
    keys = [
        name for name, _value in _top_level_entries(block)
    ]
    if len(keys) != len(set(keys)):
        raise AssertionError(
            "a key of tier " + tier + " stands repeated"
        )
    if set(keys) != set(TIER_OBJECT_KEYS):
        raise AssertionError(
            "the keys of tier " + tier
            + " stand off the four it carries"
        )


def data_tier_ids(tiers_text):
    """The tier identifiers of the data file in file order.

    The tiers array stands bounded at its close and its
    objects stand enumerated one by one, each giving up
    its identifier under the same tolerant reading the
    facts take, so a tier planted in either quote style
    stands counted.
    """
    start = tiers_text.index("export const tiers")
    start = tiers_text.index(
        "[", tiers_text.index("=", start)
    )
    close = tiers_text.index("\n];", start)
    body = tiers_text[start + 1:close]
    ids = []
    for span_start, span_end in _array_objects(body):
        entries = _top_level_entries(
            body[span_start + 1:span_end - 1]
        )
        found = [
            value for name, value in entries
            if name == "id"
        ]
        if len(found) != 1 or found[0] is None:
            raise AssertionError(
                "a tier of the data file carries "
                "no single identifier"
            )
        ids.append(found[0])
    return ids


def excerpt_top_level_problems(excerpt, manifest):
    """The excerpt its top level read whole against the manifest.

    Every key the excerpt carries must stand in the
    manifest at the same value, so a field added to the
    excerpt refuses where the manifest carries no such
    field or carries it at another value, and the tier
    set must stand at the four tiers exactly.
    """
    problems = []
    for key, value in excerpt.items():
        if key == "tiers":
            continue
        if key not in manifest:
            problems.append(key + " stands in no manifest")
        elif value != manifest[key]:
            problems.append(
                key + " disagrees with the manifest"
            )
    if set(excerpt.get("tiers", {})) != set(TIER_IDS):
        problems.append(
            "the excerpt tier set stands off the four tiers"
        )
    return problems


class TestShowcasePacket(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = DATA_PATH.read_text(encoding="utf-8")
        cls.manifest = strict_loads(
            (PACKET_DIR / "manifest.json").read_text(
                encoding="utf-8"
            )
        )
        cls.packet = (PACKET_DIR / "packet.md").read_text(
            encoding="utf-8"
        )
        cls.packet_lines = cls.packet.splitlines()
        files = cls.manifest["files"]
        cls.n_files = len(files)
        cls.n_hunks = sum(item["hunks"] for item in files)
        cls.n_added = sum(item["additions"] for item in files)
        cls.n_deleted = sum(
            item["deletions"] for item in files
        )
        start = cls.data.index("export const packetFacts")
        cls.facts = cls.data[
            start:cls.data.index("};", start) + 2
        ]
        refuse_repeated_fields(cls.facts, FACT_KEYS)
        require_facts_keys(cls.facts)
        cls.tiers_text = cls.data[
            cls.data.index("export const tiers"):
        ]
        short = cls.manifest["head"][:7]
        cls.subject = None
        for line in cls.packet_lines:
            match = re.match(r"^([0-9a-f]{7,}) (.+)$", line)
            if match and match.group(1) == short:
                cls.subject = match.group(2)
        if cls.subject is None:
            raise AssertionError("no commit line for the head")

    def fact_str(self, key):
        match = require(
            r"(?:\"{0}\"|'{0}'|{0})".format(key)
            + SEPARATOR + ":" + SEPARATOR
            + r"(?:\"([^\"]+)\"|'([^']+)')",
            self.facts, key,
        )
        if match.group(1) is not None:
            return match.group(1)
        return match.group(2)

    def fact_num(self, key):
        return int(
            require(
                r"(?:\"{0}\"|'{0}'|{0})".format(key)
                + SEPARATOR + ":" + SEPARATOR + r"(\d+)",
                self.facts, key,
            ).group(1)
        )

    def fact_bool(self, key):
        return require(
            r"(?:\"{0}\"|'{0}'|{0})".format(key)
            + SEPARATOR + ":" + SEPARATOR + r"(true|false)",
            self.facts, key,
        ).group(1) == "true"

    def tier_block(self, tier):
        return tier_block_of(self.tiers_text, tier)

    def block_facts(self, tier):
        return tier_facts(self.tier_block(tier), tier)

    def tier_name(self, tier):
        return tier_key_value(self.tier_block(tier), "name")

    def test_packet_facts_stand_against_the_manifest(self):
        manifest = self.manifest
        self.assertEqual(self.fact_str("label"),
                         manifest["label"])
        self.assertEqual(self.fact_str("base"),
                         manifest["base"])
        self.assertEqual(self.fact_str("head"),
                         manifest["head"])
        self.assertEqual(self.fact_num("filesChanged"),
                         self.n_files)
        self.assertEqual(self.fact_num("hunks"), self.n_hunks)
        self.assertEqual(self.fact_num("addedLines"),
                         self.n_added)
        self.assertEqual(self.fact_num("deletedLines"),
                         self.n_deleted)
        tokens = self.fact_num("packetTokens")
        self.assertEqual(
            tokens, manifest["budget"]["estimated_tokens"]
        )
        printed = require(
            r"Packet estimate in tokens: (\d+)", self.packet,
            "the packet estimate line",
        )
        self.assertEqual(tokens, int(printed.group(1)))
        self.assertEqual(self.fact_num("packetLines"),
                         len(self.packet_lines))
        self.assertEqual(
            self.fact_bool("verified"), manifest["verified"]
        )
        self.assertTrue(manifest["verified"])

    def test_commit_subject_stands_against_the_packet(self):
        self.assertEqual(
            self.fact_str("commitSubject"), self.subject
        )

    def test_repeated_packet_fields_refuse_the_reading(self):
        # Round 35 confirmation Minor 1. The binding read
        # the packet facts by first match and the verified
        # field by substring presence, while the page
        # reads a repeated field at its last value, so a
        # duplicated field with a false last value passed
        # the binding and falsified the page. The reading
        # now refuses a facts block carrying any bound
        # field twice, before any figure is read from it.
        refuse_repeated_fields(self.facts, FACT_KEYS)
        for plant in (
            "  packetTokens: 6097,\n",
            "  packetLines: 631,\n",
            "  verified: false,\n",
        ):
            mutated = self.facts[:-2] + plant + "};"
            with self.assertRaises(AssertionError):
                refuse_repeated_fields(mutated, FACT_KEYS)

    def test_quoted_packet_fields_refuse_the_reading(self):
        # Round 35 delta 2 confirmation Minor 1. A bound
        # field carried a second time under a quoted key
        # passed the whole reading, the walk skipping the
        # quoted name as a string, while the page reads
        # the repeated field at its last value and prints
        # the false figure. The walk now reads a quoted
        # string standing in the key position as a key, so
        # the repeated field refusal and the closed key
        # set count the field under every spelling, and a
        # quoted twin refuses in either order and in
        # either quote style.
        anchor = "packetTokens: 6096,\n"
        self.assertIn(anchor, self.facts)
        for plant in (
            '  "packetTokens": 6097,\n',
            "  'packetTokens': 6097,\n",
        ):
            mutated = self.facts.replace(
                anchor, anchor + plant, 1
            )
            self.assertNotEqual(mutated, self.facts)
            with self.assertRaises(AssertionError):
                refuse_repeated_fields(mutated, FACT_KEYS)
            with self.assertRaises(AssertionError):
                require_facts_keys(mutated)
        first = self.facts.replace(
            anchor, '  "packetTokens": 1,\n' + anchor, 1
        )
        self.assertNotEqual(first, self.facts)
        with self.assertRaises(AssertionError):
            refuse_repeated_fields(first, FACT_KEYS)
        label_anchor = require(
            r"  label: [\"']commit 991ac6ae80d3[\"'],\n",
            self.facts, "the label field",
        ).group(0)
        self.assertIn(label_anchor, self.facts)
        mutated = self.facts.replace(
            label_anchor,
            label_anchor
            + '  "label": "commit 000000000000",\n',
            1,
        )
        self.assertNotEqual(mutated, self.facts)
        with self.assertRaises(AssertionError):
            refuse_repeated_fields(mutated, FACT_KEYS)

    def test_quoted_packet_field_stands_read(self):
        # The one instance of a bound field spelled under
        # quotes stands read at its value, the spelling
        # the page its object literal takes as the same
        # key, so a field respelled in quotes at the true
        # figure passes the refusals and reads true, and
        # the same spelling at a false figure reads at
        # that figure, where the manifest comparison of
        # the packet facts test refuses it.
        anchor = "packetTokens: 6096,\n"
        respelled = self.facts.replace(
            anchor, '  "packetTokens": 6096,\n', 1
        )
        self.assertNotEqual(respelled, self.facts)
        refuse_repeated_fields(respelled, FACT_KEYS)
        require_facts_keys(respelled)
        probe = TestShowcasePacket()
        probe.facts = respelled
        self.assertEqual(probe.fact_num("packetTokens"), 6096)
        falsified = self.facts.replace(
            anchor, "  'packetTokens': 6097,\n", 1
        )
        self.assertNotEqual(falsified, self.facts)
        probe.facts = falsified
        self.assertEqual(probe.fact_num("packetTokens"), 6097)
        subject = self.facts.replace(
            "  commitSubject:\n", '  "commitSubject":\n', 1
        )
        self.assertNotEqual(subject, self.facts)
        probe.facts = subject
        self.assertEqual(
            probe.fact_str("commitSubject"), self.subject
        )

    def test_repeated_tier_fact_labels_refuse_the_reading(self):
        # The tier fact dictionary carried the mirrored
        # blindness, taking one value of a repeated label
        # in silence while the page renders its facts in
        # file order and would print both. A label carried
        # twice inside one tier now refuses, in either
        # order.
        block = tier_block_of(self.tiers_text, "T1")
        self.assertEqual(tier_facts(block, "T1")["Hunks"], "2")
        anchor = require(
            r"\{" + SEPARATOR
            + r"label: [\"']Files[\"'], "
            r"value: [\"']2[\"'] \},",
            block, "the files fact of the change tier",
        ).group(0)
        planted_first = block.replace(
            anchor,
            '{ label: "Hunks", value: "9" },\n      ' + anchor,
            1,
        )
        with self.assertRaises(AssertionError):
            tier_facts(planted_first, "T1")
        planted_last = block.replace(
            anchor,
            anchor + '\n      { label: "Hunks", value: "9" },',
            1,
        )
        with self.assertRaises(AssertionError):
            tier_facts(planted_last, "T1")

    def test_repeated_tier_fact_spellings_refuse(self):
        # Round 35 delta confirmation Minor 1. The tier
        # fact reading matched one exact format, so a
        # repeated label whose entry carried a space
        # before its comma, or single quotes in place of
        # double, or one extra property between its label
        # and its value was no entry to the reading at
        # all and passed whole while the page printed
        # the false figure beside the true one. The
        # entries now stand read under a tolerant parse,
        # and each of those spellings refuses, as a
        # repeated label carrying the true value does.
        block = tier_block_of(self.tiers_text, "T1")
        anchor = require(
            r"\{" + SEPARATOR
            + r"label: [\"']Hunks[\"'], "
            r"value: [\"']2[\"'] \},",
            block, "the hunks fact of the change tier",
        ).group(0)
        for plant in (
            '{ label: "Hunks" , value: "9" },',
            "{ label: 'Hunks', value: '9' },",
            '{ label: "Hunks", note: "x", value: "9" },',
            '{ label: "Hunks", value: "2" },',
        ):
            mutated = block.replace(
                anchor, anchor + "\n      " + plant, 1
            )
            self.assertNotEqual(mutated, block)
            with self.assertRaises(AssertionError):
                tier_facts(mutated, "T1")

    def test_tier_fact_label_sets_stand_closed(self):
        # Round 35 delta confirmation Minor 2. A fact
        # under a fresh label carrying a false figure
        # was read by no assertion and stood rendered on
        # the page against no packet figure at all. The
        # label set of each tier now stands held at
        # exactly the labels the reading binds, so an
        # added fact refuses the reading and a dropped
        # fact refuses it as well.
        for tier in TIER_IDS:
            self.assertEqual(
                set(self.block_facts(tier)),
                set(TIER_FACT_LABELS[tier]),
                tier,
            )
        block = tier_block_of(self.tiers_text, "T0")
        anchor = require(
            r"\{" + SEPARATOR
            + r"label: [\"']Files[\"'], "
            r"value: [\"']2[\"'] \},",
            block, "the files fact of the triage tier",
        ).group(0)
        added = block.replace(
            anchor,
            anchor + '\n      { label: "Reviewers", '
            'value: "99" },',
            1,
        )
        self.assertNotEqual(added, block)
        with self.assertRaises(AssertionError):
            tier_facts(added, "T0")
        block = tier_block_of(self.tiers_text, "T1")
        dropped_anchor = require(
            r"      \{" + SEPARATOR
            + r"label: [\"']Hunks[\"'], "
            r"value: [\"']2[\"'] \},\n",
            block, "the hunks fact of the change tier",
        ).group(0)
        dropped = block.replace(dropped_anchor, "", 1)
        self.assertNotEqual(dropped, block)
        with self.assertRaises(AssertionError):
            tier_facts(dropped, "T1")

    def test_packet_facts_key_set_stands_closed(self):
        # The facts block stands read whole, its keys at
        # exactly the fields the reading binds. A key
        # the reading does not name refuses the block as
        # a key dropped from it does.
        require_facts_keys(self.facts)
        added = self.facts[:-2] + "  reviewers: 99,\n};"
        with self.assertRaises(AssertionError):
            require_facts_keys(added)
        dropped = self.facts.replace(
            "  packetLines: 630,\n", "", 1
        )
        self.assertNotEqual(dropped, self.facts)
        with self.assertRaises(AssertionError):
            require_facts_keys(dropped)

    def test_tier_object_keys_stand_closed(self):
        # Each tier object carries its identifier, its
        # name, its carries prose and its facts, and a
        # further key standing in the object refuses the
        # reading of that tier.
        for tier in TIER_IDS:
            require_tier_object_keys(
                self.tier_block(tier), tier
            )
        block = tier_block_of(self.tiers_text, "T2")
        planted = re.sub(
            r"id: [\"']T2[\"'],",
            'id: "T2",\n    note: "x",',
            block, count=1,
        )
        self.assertNotEqual(planted, block)
        with self.assertRaises(AssertionError):
            require_tier_object_keys(planted, "T2")

    def test_quoted_tier_keys_refuse_the_reading(self):
        # Round 35 delta 2 confirmation Minor 2. A bound
        # key of a tier object carried a second time under
        # a quoted key passed the whole reading, the walk
        # skipping the quoted name as a string, while the
        # page renders the tier at its last values, its
        # heading falsified against the packet headings
        # and its identifier planted past the hunk viewer
        # its condition. The walk now counts the key under
        # every spelling, so the tier object closure, the
        # key value reading and the tier set reading each
        # refuse the quoted twin.
        block = tier_block_of(self.tiers_text, "T1")
        name_anchor = require(
            r"name" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1 The change[\"'],",
            block, "the name of the change tier",
        ).group(0)
        self.assertIn(name_anchor, block)
        for plant in (
            '"name": "T1 The changes",',
            "'name': 'T1 The changes',",
        ):
            mutated = block.replace(
                name_anchor, name_anchor + "\n    " + plant, 1
            )
            self.assertNotEqual(mutated, block)
            with self.assertRaises(AssertionError):
                require_tier_object_keys(mutated, "T1")
            with self.assertRaises(AssertionError):
                tier_key_value(mutated, "name")
        id_anchor = require(
            r"id" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1[\"'],",
            block, "the identifier of the change tier",
        ).group(0)
        self.assertIn(id_anchor, block)
        mutated = block.replace(
            id_anchor, id_anchor + '\n    "id": "T9",', 1
        )
        self.assertNotEqual(mutated, block)
        with self.assertRaises(AssertionError):
            require_tier_object_keys(mutated, "T1")
        with self.assertRaises(AssertionError):
            tier_key_value(mutated, "id")
        planted = self.tiers_text.replace(
            id_anchor, id_anchor + '\n    "id": "T9",', 1
        )
        self.assertNotEqual(planted, self.tiers_text)
        with self.assertRaises(AssertionError):
            data_tier_ids(planted)
        # The one name spelled under quotes stands read
        # at its value, as the one field of the facts
        # block does, the spelling the page takes as the
        # same key.
        respelled = block.replace(
            name_anchor, '"name": "T1 The change",', 1
        )
        self.assertNotEqual(respelled, block)
        self.assertEqual(
            tier_key_value(respelled, "name"),
            "T1 The change",
        )

    def test_single_quoted_tier_stands_located(self):
        # Round 35 delta 2 confirmation Note. The tier
        # block locator searched one exact double quoted
        # spelling of the identifier and refused a tier
        # spelled in single quotes in the safe direction,
        # while the tier set reading above it took that
        # spelling whole. The locator now searches the
        # identifier under either quote style, so the
        # single quoted tier stands located and its name
        # and its facts stand read from its own block, and
        # a facts key spelled under quotes in that block
        # stands located the same way.
        planted = self.tiers_text.replace(
            'id: "T2",', "id: 'T2',", 1
        )
        self.assertIn("id: 'T2',", planted)
        self.assertEqual(
            data_tier_ids(planted), list(TIER_IDS)
        )
        block = tier_block_of(planted, "T2")
        self.assertEqual(
            tier_key_value(block, "name"), "T2 Companions"
        )
        facts = tier_facts(block, "T2")
        self.assertEqual(
            set(facts), set(TIER_FACT_LABELS["T2"])
        )
        self.assertEqual(facts["Files searched"], "2")
        quoted_facts = block.replace(
            "facts: [", '"facts": [', 1
        )
        self.assertNotEqual(quoted_facts, block)
        require_tier_object_keys(quoted_facts, "T2")
        facts = tier_facts(quoted_facts, "T2")
        self.assertEqual(facts["Files searched"], "2")

    def test_comment_packet_field_twins_refuse(self):
        # Round 35 delta 3 confirmation Minor 1. A bound
        # field carried a second time with a comment
        # standing between its key and its colon passed
        # the whole reading, the walk meeting the comment
        # where its probe wanted the colon and the twin
        # standing as no entry at all, while the page
        # takes a comment as whitespace and reads the
        # repeated field at its last value and prints
        # the false figure. The separators of the reading
        # now take comments as whitespace, so the twin
        # stands counted in the bare spelling and under
        # either quote style and in the line comment
        # form, and the word of a comment forms no key
        # of its own on the way.
        anchor = "packetTokens: 6096,\n"
        self.assertIn(anchor, self.facts)
        for plant in (
            '  "packetTokens" /* twin */ : 6097,\n',
            "  packetTokens /* twin */ : 6097,\n",
            "  'packetTokens' /* twin */ : 6097,\n",
            '  "packetTokens" // twin\n  : 6097,\n',
            '  "packetTokens" //\n  : 6097,\n',
        ):
            mutated = self.facts.replace(
                anchor, anchor + plant, 1
            )
            self.assertNotEqual(mutated, self.facts)
            with self.assertRaises(AssertionError):
                refuse_repeated_fields(mutated, FACT_KEYS)
            with self.assertRaises(AssertionError):
                require_facts_keys(mutated)
        first = self.facts.replace(
            anchor,
            '  "packetTokens" /* twin */ : 1,\n' + anchor,
            1,
        )
        self.assertNotEqual(first, self.facts)
        with self.assertRaises(AssertionError):
            refuse_repeated_fields(first, FACT_KEYS)
        # A comment carrying a field of its own between
        # the entries forms no key, the words inside a
        # comment standing read as nothing.
        noted = self.facts.replace(
            "  verified: true,\n",
            "  verified: true,\n"
            "  /* packetTokens: 9999, */\n",
            1,
        )
        self.assertNotEqual(noted, self.facts)
        refuse_repeated_fields(noted, FACT_KEYS)
        require_facts_keys(noted)
        # The one field standing with a comment before
        # its colon stands read at its value, as the
        # page reads it.
        respelled = self.facts.replace(
            anchor, "  packetTokens /* note */ : 6096,\n", 1
        )
        self.assertNotEqual(respelled, self.facts)
        refuse_repeated_fields(respelled, FACT_KEYS)
        require_facts_keys(respelled)
        probe = TestShowcasePacket()
        probe.facts = respelled
        self.assertEqual(probe.fact_num("packetTokens"), 6096)

    def test_comment_tier_key_twins_refuse(self):
        # Round 35 delta 3 confirmation Minor 2. A bound
        # key of a tier object carried a second time with
        # a comment standing between its key and its colon
        # passed the whole reading the same way, the page
        # rendering the tier at its last values, its
        # heading falsified against the packet headings
        # and its identifier planted past the hunk viewer
        # its condition. The tier object closure and the
        # key value reading count the key over the same
        # separators, so the comment twins of the name
        # and the identifier refuse in the block comment
        # form and the line comment form alike.
        block = tier_block_of(self.tiers_text, "T1")
        name_anchor = require(
            r"name" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1 The change[\"'],",
            block, "the name of the change tier",
        ).group(0)
        for plant in (
            '"name" /* twin */ : "T1 The changes",',
            '"name" // twin\n    : "T1 The changes",',
        ):
            mutated = block.replace(
                name_anchor, name_anchor + "\n    " + plant, 1
            )
            self.assertNotEqual(mutated, block)
            with self.assertRaises(AssertionError):
                require_tier_object_keys(mutated, "T1")
            with self.assertRaises(AssertionError):
                tier_key_value(mutated, "name")
        id_anchor = require(
            r"id" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1[\"'],",
            block, "the identifier of the change tier",
        ).group(0)
        mutated = block.replace(
            id_anchor,
            id_anchor + '\n    "id" /* twin */ : "T9",',
            1,
        )
        self.assertNotEqual(mutated, block)
        with self.assertRaises(AssertionError):
            require_tier_object_keys(mutated, "T1")
        with self.assertRaises(AssertionError):
            tier_key_value(mutated, "id")

    def test_computed_keys_refuse_the_reading(self):
        # Round 35 delta 3 confirmation Note 1. A bound
        # name planted as a computed property name passed
        # in both blocks, the walk tracking the bracket
        # as depth and the name inside standing counted
        # by no reading, while the page evaluates the
        # computed name to the same key and prints the
        # false figure at its last value. A computed
        # property name standing at the top level of a
        # block the reading counts now refuses the
        # reading outright, the device standing named
        # on the face of the module.
        anchor = "packetTokens: 6096,\n"
        self.assertIn(anchor, self.facts)
        for plant in (
            "  [`packetTokens`]: 6097,\n",
            "  [`reviewers`]: 99,\n",
        ):
            mutated = self.facts.replace(
                anchor, anchor + plant, 1
            )
            self.assertNotEqual(mutated, self.facts)
            with self.assertRaises(AssertionError):
                refuse_repeated_fields(mutated, FACT_KEYS)
            with self.assertRaises(AssertionError):
                require_facts_keys(mutated)
        block = tier_block_of(self.tiers_text, "T1")
        name_anchor = require(
            r"name" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1 The change[\"'],",
            block, "the name of the change tier",
        ).group(0)
        mutated = block.replace(
            name_anchor,
            name_anchor + '\n    [`name`]: "T1 The changes",',
            1,
        )
        self.assertNotEqual(mutated, block)
        with self.assertRaises(AssertionError):
            require_tier_object_keys(mutated, "T1")
        with self.assertRaises(AssertionError):
            tier_key_value(mutated, "name")

    def test_computed_expression_keys_refuse(self):
        # Round 35 delta 4 confirmation Minor 1. A bound
        # field carried a second time under a computed
        # key in an expression form passed the whole
        # reading, the probe taking a bracket holding
        # one name and falling through to the depth
        # count on the operator and the parenthesis,
        # while the page evaluates the computed name to
        # the bound field and reads the repeated field
        # at its last value and prints the false figure.
        # A bracket opening where a key is expected now
        # refuses the reading outright whatever stands
        # inside it, so the expression forms refuse
        # beside the one name form, in either order, and
        # a computed key carrying a name the reading
        # does not bind refuses on the same ground.
        anchor = "packetTokens: 6096,\n"
        self.assertIn(anchor, self.facts)
        for plant in (
            '  ["packet" + "Tokens"]: 6097,\n',
            '  [("packetTokens")]: 6097,\n',
            '  [`packet${"Tokens"}`]: 6097,\n',
            '  [packetTokens]: 6097,\n',
            '  ["packetTokens"]: 6097,\n',
            '  [["packetTokens"]]: 6097,\n',
            '  [ /* x */ "packetTokens"]: 6097,\n',
            '  ["rev" + "iewers"]: 99,\n',
        ):
            mutated = self.facts.replace(
                anchor, anchor + plant, 1
            )
            self.assertNotEqual(mutated, self.facts)
            with self.assertRaises(AssertionError):
                refuse_repeated_fields(mutated, FACT_KEYS)
            with self.assertRaises(AssertionError):
                require_facts_keys(mutated)
        first = self.facts.replace(
            anchor,
            '  ["packet" + "Tokens"]: 1,\n' + anchor,
            1,
        )
        self.assertNotEqual(first, self.facts)
        with self.assertRaises(AssertionError):
            refuse_repeated_fields(first, FACT_KEYS)

    def test_computed_expression_tier_keys_refuse(self):
        # Round 35 delta 4 confirmation Minor 2. A bound
        # key of a tier object carried a second time
        # under a computed key in an expression form
        # passed the whole reading on the same ground,
        # the closure counting the key once and the key
        # value reading reading the true name, while the
        # page renders the tier at its last values and
        # its heading stands falsified against the
        # packet headings. The bracket opening refuses
        # in the tier object as in the facts block, for
        # the name and for the identifier alike.
        block = tier_block_of(self.tiers_text, "T1")
        name_anchor = require(
            r"name" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1 The change[\"'],",
            block, "the name of the change tier",
        ).group(0)
        self.assertIn(name_anchor, block)
        for plant in (
            '["na" + "me"]: "T1 The changes",',
            '[("name")]: "T1 The changes",',
        ):
            mutated = block.replace(
                name_anchor, name_anchor + "\n    " + plant,
                1,
            )
            self.assertNotEqual(mutated, block)
            with self.assertRaises(AssertionError):
                require_tier_object_keys(mutated, "T1")
            with self.assertRaises(AssertionError):
                tier_key_value(mutated, "name")
        id_anchor = require(
            r"id" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1[\"'],",
            block, "the identifier of the change tier",
        ).group(0)
        self.assertIn(id_anchor, block)
        mutated = block.replace(
            id_anchor,
            id_anchor + '\n    ["i" + "d"]: "T9",',
            1,
        )
        self.assertNotEqual(mutated, block)
        with self.assertRaises(AssertionError):
            require_tier_object_keys(mutated, "T1")
        with self.assertRaises(AssertionError):
            tier_key_value(mutated, "id")
        planted = self.tiers_text.replace(
            id_anchor,
            id_anchor + '\n    ["i" + "d"]: "T9",',
            1,
        )
        self.assertNotEqual(planted, self.tiers_text)
        with self.assertRaises(AssertionError):
            data_tier_ids(planted)

    def test_brackets_in_value_position_stand_read(self):
        # A bracket standing after a colon stands in
        # the value position and is no key, so an array
        # or a nested object standing as a value stands
        # depth counted and moves no verdict, and a
        # bracket standing inside such a value stands
        # depth counted with it. The refusal binds the
        # top level of a block the reading counts, at
        # its head and after its commas, where a key is
        # expected.
        entries = _top_level_entries(
            'label: "x", facts: [1, 2]'
        )
        self.assertEqual(
            [name for name, _value in entries],
            ["label", "facts"],
        )
        entries = _top_level_entries(
            'label: "x", meta: { packetTokens: 1 }'
        )
        self.assertEqual(
            [name for name, _value in entries],
            ["label", "meta"],
        )
        entries = _top_level_entries(
            'label: "x", '
            'meta: { ["packet" + "Tokens"]: 1 }'
        )
        self.assertEqual(
            [name for name, _value in entries],
            ["label", "meta"],
        )
        with self.assertRaises(AssertionError):
            _top_level_entries(
                'label: "x", ["packet" + "Tokens"]: 1'
            )

    def test_computed_keys_inside_fact_entries_refuse(self):
        # A computed key standing inside a fact entry
        # refuses on the same ground, the entry standing
        # read by the same walk with a key expected at
        # its head and after each of its commas, where
        # the expression forms once refused on the whole
        # property set of the entry alone. The manifest
        # excerpt stands read as a JSON text under the
        # strict reader, where no computed key can stand
        # at all, and a computed key planted in that
        # text refuses the read itself.
        block = tier_block_of(self.tiers_text, "T1")
        anchor = require(
            r"\{" + SEPARATOR
            + r"label: [\"']Hunks[\"'], "
            r"value: [\"']2[\"'] \},",
            block, "the hunks fact of the change tier",
        ).group(0)
        for plant in (
            '{ ["lab" + "el"]: "Hunks", value: "9" },',
            '{ label: "Hunks", [("value")]: "9" },',
            '{ label: "Hunks", value: "9", '
            '["note"]: "x" },',
        ):
            mutated = block.replace(
                anchor, anchor + "\n      " + plant, 1
            )
            self.assertNotEqual(mutated, block)
            with self.assertRaises(AssertionError):
                tier_facts(mutated, "T1")
        with self.assertRaises(ValueError):
            strict_loads(
                '{"verified": true, ["pr"]: 42}'
            )

    def test_accessor_packet_fields_refuse_the_reading(self):
        # Round 35 delta 5 confirmation Minor 1. A bound
        # field carried a second time as a getter passed
        # the whole reading, the walk reading a bare word
        # as a key only when a colon stands after it, so
        # the word get and the bound name standing with
        # a parenthesis where the probe wants a colon
        # stood as no entry, while the page reads the
        # property through the getter at its last
        # definition and prints the false figure and the
        # falsified flag. A name standing where a key is
        # expected with a parenthesis after it now
        # refuses the reading outright, so the accessor
        # twins refuse in either order and under a
        # quoted name, the setter form refuses on the
        # same ground, and a getter carrying the true
        # value refuses on the form alone, the safe
        # direction, no shipped data carrying any name
        # in that position with a parenthesis after it.
        anchor = "packetTokens: 6096,\n"
        self.assertIn(anchor, self.facts)
        for plant in (
            "  get packetTokens() { return 6097 },\n",
            '  get "packetTokens"() { return 6097 },\n',
            "  set packetTokens(value) { },\n",
            "  get packetTokens() { return 6096 },\n",
        ):
            mutated = self.facts.replace(
                anchor, anchor + plant, 1
            )
            self.assertNotEqual(mutated, self.facts)
            with self.assertRaises(AssertionError):
                refuse_repeated_fields(mutated, FACT_KEYS)
            with self.assertRaises(AssertionError):
                require_facts_keys(mutated)
        first = self.facts.replace(
            anchor,
            "  get packetTokens() { return 1 },\n"
            + anchor,
            1,
        )
        self.assertNotEqual(first, self.facts)
        with self.assertRaises(AssertionError):
            refuse_repeated_fields(first, FACT_KEYS)
        verified_anchor = "  verified: true,\n"
        self.assertIn(verified_anchor, self.facts)
        mutated = self.facts.replace(
            verified_anchor,
            verified_anchor
            + "  get verified() { return false },\n",
            1,
        )
        self.assertNotEqual(mutated, self.facts)
        with self.assertRaises(AssertionError):
            refuse_repeated_fields(mutated, FACT_KEYS)
        with self.assertRaises(AssertionError):
            require_facts_keys(mutated)

    def test_accessor_tier_keys_refuse_the_reading(self):
        # Round 35 delta 5 confirmation Minor 2. A bound
        # key of a tier object carried a second time as
        # a getter passed the whole reading on the same
        # ground, the closure counting the key once and
        # the key value reading reading the true value,
        # while the page renders the tier at the getter
        # its value, its heading falsified against the
        # packet headings and its identifier planted
        # past the hunk viewer its condition. The
        # parenthesis refusal stands in the tier object
        # as in the facts block, for the name and for
        # the identifier alike, and the tier set reading
        # refuses the identifier twin on the same walk.
        block = tier_block_of(self.tiers_text, "T1")
        name_anchor = require(
            r"name" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1 The change[\"'],",
            block, "the name of the change tier",
        ).group(0)
        self.assertIn(name_anchor, block)
        for plant in (
            'get name() { return "T1 The changes" },',
            'get "name"() { return "T1 The changes" },',
            "set name(value) { },",
        ):
            mutated = block.replace(
                name_anchor,
                name_anchor + "\n    " + plant,
                1,
            )
            self.assertNotEqual(mutated, block)
            with self.assertRaises(AssertionError):
                require_tier_object_keys(mutated, "T1")
            with self.assertRaises(AssertionError):
                tier_key_value(mutated, "name")
        id_anchor = require(
            r"id" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1[\"'],",
            block, "the identifier of the change tier",
        ).group(0)
        self.assertIn(id_anchor, block)
        mutated = block.replace(
            id_anchor,
            id_anchor + '\n    get id() { return "T9" },',
            1,
        )
        self.assertNotEqual(mutated, block)
        with self.assertRaises(AssertionError):
            require_tier_object_keys(mutated, "T1")
        with self.assertRaises(AssertionError):
            tier_key_value(mutated, "id")
        planted = self.tiers_text.replace(
            id_anchor,
            id_anchor + '\n    get id() { return "T9" },',
            1,
        )
        self.assertNotEqual(planted, self.tiers_text)
        with self.assertRaises(AssertionError):
            data_tier_ids(planted)

    def test_parenthesis_key_forms_and_value_position(self):
        # The method forms of the device refuse on the
        # one rule beside the accessor forms, the plain
        # form and the async form and the generator
        # form with a star before the name, in either
        # block. A name and its parenthesis standing in
        # the value position are no key and move no
        # verdict, and a name and its parenthesis
        # standing inside a string or a comment stand
        # read as nothing, and a parenthesis after a
        # bound name inside a fact entry refuses on the
        # walk as the entry its property set refused it
        # before.
        anchor = "packetTokens: 6096,\n"
        self.assertIn(anchor, self.facts)
        for plant in (
            "  packetTokens() { return 6097 },\n",
            "  async packetTokens() { return 6097 },\n",
            "  *packetTokens() { yield 6097 },\n",
        ):
            mutated = self.facts.replace(
                anchor, anchor + plant, 1
            )
            self.assertNotEqual(mutated, self.facts)
            with self.assertRaises(AssertionError):
                refuse_repeated_fields(mutated, FACT_KEYS)
            with self.assertRaises(AssertionError):
                require_facts_keys(mutated)
        block = tier_block_of(self.tiers_text, "T1")
        name_anchor = require(
            r"name" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1 The change[\"'],",
            block, "the name of the change tier",
        ).group(0)
        mutated = block.replace(
            name_anchor,
            name_anchor
            + '\n    name() { return "T1 The changes" },',
            1,
        )
        self.assertNotEqual(mutated, block)
        with self.assertRaises(AssertionError):
            require_tier_object_keys(mutated, "T1")
        with self.assertRaises(AssertionError):
            tier_key_value(mutated, "name")
        entries = _top_level_entries(
            'label: "x", call: print()'
        )
        self.assertEqual(
            [name for name, _value in entries],
            ["label", "call"],
        )
        entries = _top_level_entries(
            'label: "get packetTokens() '
            '{ return 6097 }"'
        )
        self.assertEqual(
            [name for name, _value in entries],
            ["label"],
        )
        noted = self.facts.replace(
            "  verified: true,\n",
            "  verified: true,\n"
            "  /* get packetTokens() "
            "{ return 9999 } */\n",
            1,
        )
        self.assertNotEqual(noted, self.facts)
        refuse_repeated_fields(noted, FACT_KEYS)
        require_facts_keys(noted)
        entry_anchor = require(
            r"\{" + SEPARATOR
            + r"label: [\"']Hunks[\"'], "
            r"value: [\"']2[\"'] \},",
            block, "the hunks fact of the change tier",
        ).group(0)
        mutated = block.replace(
            entry_anchor,
            entry_anchor
            + '\n      { label: "Hunks", '
            'get value() { return "9" } },',
            1,
        )
        self.assertNotEqual(mutated, block)
        with self.assertRaises(AssertionError):
            tier_facts(mutated, "T1")

    def test_spread_packet_fields_refuse_the_reading(self):
        # Round 35 delta 6 confirmation Minor 1. A bound
        # field carried a second time inside a spread
        # element standing in the facts block passed the
        # whole reading, the walk depth counting the
        # spread its braces and reading no entry from
        # inside them, while the page applies the spread
        # in its order and the carried field stands at
        # its last value and prints the false figure.
        # A spread element standing where an entry is
        # expected now refuses the reading outright
        # whatever its operand, so the inline form and
        # the named form and the call form refuse in
        # either order, and a spread carrying only a
        # name the reading does not bind and a spread
        # carrying a bound field at its true value
        # refuse on the form alone.
        anchor = "packetTokens: 6096,\n"
        self.assertIn(anchor, self.facts)
        for plant in (
            "  ...{ packetTokens: 6097 },\n",
            "  ...plantedFacts,\n",
            "  ...factsCall(),\n",
            "  ...{ verified: false },\n",
            "  ...{ reviewers: 99 },\n",
            "  ...{ packetTokens: 6096 },\n",
        ):
            mutated = self.facts.replace(
                anchor, anchor + plant, 1
            )
            self.assertNotEqual(mutated, self.facts)
            with self.assertRaises(AssertionError):
                refuse_repeated_fields(mutated, FACT_KEYS)
            with self.assertRaises(AssertionError):
                require_facts_keys(mutated)
        first = self.facts.replace(
            anchor,
            "  ...{ packetTokens: 1 },\n" + anchor,
            1,
        )
        self.assertNotEqual(first, self.facts)
        with self.assertRaises(AssertionError):
            refuse_repeated_fields(first, FACT_KEYS)
        with self.assertRaises(AssertionError):
            require_facts_keys(first)

    def test_spread_tier_keys_refuse_the_reading(self):
        # Round 35 delta 6 confirmation Minor 2. A bound
        # key of a tier object carried a second time
        # inside a spread element passed the whole
        # reading on the same ground, the closure
        # counting the key once and the key value reading
        # reading the true value, while the page renders
        # the tier at the spread its value and its
        # heading stands falsified against the packet
        # headings. The spread refusal stands in the
        # tier object as in the facts block, for the
        # name and for the identifier alike, and the
        # tier set reading refuses it over the whole
        # tiers text.
        block = tier_block_of(self.tiers_text, "T1")
        name_anchor = require(
            r"name" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1 The change[\"'],",
            block, "the name of the change tier",
        ).group(0)
        self.assertIn(name_anchor, block)
        for plant in (
            '...{ name: "T1 The changes" },',
            "...plantedName,",
        ):
            mutated = block.replace(
                name_anchor, name_anchor + "\n    " + plant,
                1,
            )
            self.assertNotEqual(mutated, block)
            with self.assertRaises(AssertionError):
                require_tier_object_keys(mutated, "T1")
            with self.assertRaises(AssertionError):
                tier_key_value(mutated, "name")
        id_anchor = require(
            r"id" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1[\"'],",
            block, "the identifier of the change tier",
        ).group(0)
        self.assertIn(id_anchor, block)
        mutated = block.replace(
            id_anchor,
            id_anchor + '\n    ...{ id: "T9" },',
            1,
        )
        self.assertNotEqual(mutated, block)
        with self.assertRaises(AssertionError):
            require_tier_object_keys(mutated, "T1")
        with self.assertRaises(AssertionError):
            tier_key_value(mutated, "id")
        planted = self.tiers_text.replace(
            id_anchor,
            id_anchor + '\n    ...{ id: "T9" },',
            1,
        )
        self.assertNotEqual(planted, self.tiers_text)
        with self.assertRaises(AssertionError):
            data_tier_ids(planted)

    def test_spread_fact_entries_and_value_position(self):
        # A spread element standing inside a fact entry
        # refuses on the same ground, the entry standing
        # read by the same walk with an entry expected
        # at its head and after each of its commas, so a
        # label carried through a spread and a value
        # carried through a spread refuse beside the
        # whole property set the entries already refuse
        # on. A spread standing between the entries of
        # the facts array refuses on the totality of the
        # array reading, as it stood. A spread standing
        # inside a value stands read as part of that
        # value and moves no verdict, the readings
        # binding no figure and no quoted line from
        # inside a value, and the walk returns the
        # entries of such a block whole.
        block = tier_block_of(self.tiers_text, "T1")
        anchor = require(
            r"\{" + SEPARATOR
            + r"label: [\"']Hunks[\"'], "
            r"value: [\"']2[\"'] \},",
            block, "the hunks fact of the change tier",
        ).group(0)
        for plant in (
            '{ ...{ label: "Hunks" }, value: "9" },',
            '{ label: "Hunks", ...{ value: "9" } },',
        ):
            mutated = block.replace(
                anchor, anchor + "\n      " + plant, 1
            )
            self.assertNotEqual(mutated, block)
            with self.assertRaises(AssertionError):
                tier_facts(mutated, "T1")
        spread_entry = block.replace(
            anchor, anchor + "\n      ...plantedEntry,", 1
        )
        self.assertNotEqual(spread_entry, block)
        with self.assertRaises(AssertionError):
            tier_facts(spread_entry, "T1")
        entries = _top_level_entries(
            'label: "x", meta: { ...{ packetTokens: 1 } }'
        )
        self.assertEqual(
            [name for name, _value in entries],
            ["label", "meta"],
        )
        entries = _top_level_entries(
            'label: "x", list: [...[1, 2]]'
        )
        self.assertEqual(
            [name for name, _value in entries],
            ["label", "list"],
        )
        with self.assertRaises(AssertionError):
            _top_level_entries(
                'label: "x", ...{ packetTokens: 1 }'
            )
        with self.assertRaises(AssertionError):
            _top_level_entries('...planted, label: "x"')

    def test_comments_read_as_whitespace(self):
        # The page takes a comment as whitespace in every
        # position, so a comment standing in a separator
        # position over true values stands read as
        # whitespace by every reading here, and the same
        # comment standing over a falsified value leaves
        # the falsification standing read and refused on
        # its ground. The positions driven are the facts
        # array between its entries and inside an entry,
        # the facts key before its colon, the tiers array
        # between its objects, and the facts block before
        # a key and between a colon and its value.
        block = tier_block_of(self.tiers_text, "T1")
        control = tier_facts(block, "T1")
        anchor = require(
            r"\{" + SEPARATOR
            + r"label: [\"']Hunks[\"'], "
            r"value: [\"']2[\"'] \},",
            block, "the hunks fact of the change tier",
        ).group(0)
        noted = block.replace(
            anchor, anchor + "\n      /* note */", 1
        )
        self.assertNotEqual(noted, block)
        self.assertEqual(tier_facts(noted, "T1"), control)
        marked = block.replace(
            anchor, anchor + '\n      /* ] } " */', 1
        )
        self.assertNotEqual(marked, block)
        self.assertEqual(tier_facts(marked, "T1"), control)
        facts_anchor = require(
            r"facts" + SEPARATOR + r": \[",
            block, "the facts key of the change tier",
        ).group(0)
        keyed = block.replace(
            facts_anchor, "facts /* note */ : [", 1
        )
        self.assertNotEqual(keyed, block)
        self.assertEqual(tier_facts(keyed, "T1"), control)
        labelled = block.replace(
            anchor,
            '{ label /* note */ : "Hunks", value: "2" },',
            1,
        )
        self.assertNotEqual(labelled, block)
        self.assertEqual(tier_facts(labelled, "T1"), control)
        falsified = block.replace(
            anchor,
            anchor + '\n      { label /* note */ : '
            '"Hunks", value: "9" },',
            1,
        )
        self.assertNotEqual(falsified, block)
        with self.assertRaises(AssertionError):
            tier_facts(falsified, "T1")
        tier_anchor = require(
            r"  \{\n    id" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T2[\"'],",
            self.tiers_text,
            "the object of the design tier",
        ).group(0)
        noted_tiers = self.tiers_text.replace(
            tier_anchor, "  /* note */\n" + tier_anchor, 1
        )
        self.assertNotEqual(noted_tiers, self.tiers_text)
        self.assertEqual(
            data_tier_ids(noted_tiers), list(TIER_IDS)
        )
        patterned = self.tiers_text.replace(
            tier_anchor,
            '  /* id: "T9", */\n' + tier_anchor,
            1,
        )
        self.assertNotEqual(patterned, self.tiers_text)
        self.assertEqual(
            data_tier_ids(patterned), list(TIER_IDS)
        )
        self.assertEqual(
            tier_key_value(
                tier_block_of(patterned, "T1"), "name"
            ),
            "T1 The change",
        )
        before = self.facts.replace(
            "packetTokens: 6096,\n",
            "/* note */ packetTokens: 6096,\n",
            1,
        )
        self.assertNotEqual(before, self.facts)
        refuse_repeated_fields(before, FACT_KEYS)
        require_facts_keys(before)
        valued = self.facts.replace(
            "packetTokens: 6096,\n",
            '  "packetTokens": /* note */ 6097,\n',
            1,
        )
        self.assertNotEqual(valued, self.facts)
        probe = TestShowcasePacket()
        probe.facts = valued
        self.assertEqual(probe.fact_num("packetTokens"), 6097)

    def test_data_file_tier_set_stands_at_the_four(self):
        # Round 35 delta confirmation Minor 3. A fifth
        # tier planted in the data file passed the whole
        # reading when it carried no tokens fact, because
        # the data file its own tier set stood read by
        # neither binding. The tier set now stands read
        # in file order and held at the four tiers, so
        # the planted tier refuses with a tokens fact and
        # without one, and a renamed tier refuses as well.
        self.assertEqual(
            data_tier_ids(self.tiers_text), list(TIER_IDS)
        )
        tier4 = (
            "  {\n"
            '    id: "T4",\n'
            '    name: "T4 Extra",\n'
            '    carries: "A planted tier the packet '
            'does not carry.",\n'
            "    facts: [\n"
            '      { label: "Files", value: "99" },\n'
            "    ],\n"
            "  },\n"
        )
        planted = self.tiers_text.replace(
            "\n];", "\n" + tier4 + "];", 1
        )
        self.assertNotEqual(planted, self.tiers_text)
        self.assertNotEqual(
            data_tier_ids(planted), list(TIER_IDS)
        )
        tier4_tokens = tier4.replace(
            '{ label: "Files", value: "99" },',
            '{ label: "Tokens in this packet", '
            'value: "9,999" },\n'
            '      { label: "Files", value: "99" },',
        )
        planted = self.tiers_text.replace(
            "\n];", "\n" + tier4_tokens + "];", 1
        )
        self.assertNotEqual(
            data_tier_ids(planted), list(TIER_IDS)
        )
        renamed = re.sub(
            r"id: [\"']T2[\"'],", 'id: "T9",',
            self.tiers_text, count=1,
        )
        self.assertNotEqual(renamed, self.tiers_text)
        self.assertNotEqual(
            data_tier_ids(renamed), list(TIER_IDS)
        )

    def test_tier_names_stand_against_the_packet_headings(self):
        # Round 35 confirmation Minor 4, first limb. The
        # four tier names are the packet its own section
        # headings, quoted lines under the showcase readme
        # its claim, and the reading never read them. They
        # now stand bound to the headings the packet
        # prints, in tier order.
        headings = [
            line[3:] for line in self.packet_lines
            if re.match(r"## T\d ", line)
        ]
        self.assertEqual(
            [self.tier_name(tier) for tier in TIER_IDS],
            headings,
        )
        name_anchor = require(
            r"name" + SEPARATOR + ":" + SEPARATOR
            + r"[\"']T1 The change[\"']",
            self.tiers_text, "the name of the change tier",
        ).group(0)
        planted = self.tiers_text.replace(
            name_anchor, 'name: "T1 The changes"', 1
        )
        self.assertNotEqual(
            [
                require(
                    r"name: [\"']([^\"']+)[\"']",
                    tier_block_of(planted, tier),
                    "the tier name",
                ).group(1)
                for tier in TIER_IDS
            ],
            headings,
        )

    def test_tier_facts_stand_against_the_manifest(self):
        manifest = self.manifest
        printed = re.findall(
            r"label: [\"']Tokens in this packet[\"'], "
            r"value: [\"']([^\"']+)[\"']",
            self.tiers_text,
        )
        self.assertEqual(
            printed,
            [
                format(
                    manifest["tiers"][tier]["emitted_tokens"],
                    ",",
                )
                for tier in TIER_IDS
            ],
        )
        t0 = self.block_facts("T0")
        self.assertEqual(
            t0["Files"],
            str(manifest["tiers"]["T0"]["files"]),
        )
        self.assertEqual(
            t0["The files"],
            " and ".join(
                item["path"] for item in manifest["files"]
            ),
        )
        self.assertEqual(t0["The commit"], self.subject)
        t1 = self.block_facts("T1")
        self.assertEqual(t1["Files"], str(self.n_files))
        self.assertEqual(t1["Hunks"], str(self.n_hunks))
        self.assertEqual(t1["Added lines"], str(self.n_added))
        self.assertEqual(
            t1["Deleted lines"], str(self.n_deleted)
        )
        t2 = self.block_facts("T2")
        self.assertEqual(
            t2["Files searched"],
            str(manifest["tiers"]["T2"]["files"]),
        )
        t3 = self.block_facts("T3")
        self.assertEqual(
            t3["Files"],
            str(manifest["tiers"]["T3"]["files"]),
        )

    def test_companion_and_history_facts_stand(self):
        manifest = self.manifest
        t2 = self.block_facts("T2")
        section = self.packet[
            self.packet.index(
                "### Test files that mention the "
                "changed code"
            ):self.packet.index("## T3 History")
        ]
        heads = re.findall(r"^#### (\S+)$", section, re.M)
        self.assertEqual(
            t2["Test files found"], " and ".join(heads)
        )
        t3 = self.block_facts("T3")
        self.assertEqual(
            t3["Cap note printed in this packet"],
            manifest["cap_notes"][0],
        )
        cap = require(
            r"^Cap note: (.+)\.$", self.packet,
            "the packet cap note line", re.M,
        )
        self.assertEqual(
            t3["Cap note printed in this packet"],
            cap.group(1),
        )
        blame_text = self.packet[
            self.packet.index(
                "### Blame summary for changed ranges"
            ):self.packet.index(
                "### Recent evolution of changed functions"
            )
        ]
        rows = re.findall(
            r"^(.+?) ([0-9a-f]{7,}) lines (\d+)$",
            blame_text, re.M,
        )
        self.assertEqual(len(rows), self.n_files)
        self.assertEqual(len({row[0] for row in rows}), 1)
        self.assertEqual(
            t3["Blame for the changed ranges"],
            "%s, %s lines and %s lines"
            % (rows[0][0], rows[0][2], rows[1][2]),
        )

    def test_manifest_excerpt_values_stand(self):
        excerpt = strict_loads(
            require(
                r"export const manifestExcerpt = "
                r"`(\{.*?\})`;",
                self.data, "the manifest excerpt", re.S,
            ).group(1)
        )
        manifest = self.manifest
        for key in (
            "extractor", "version", "mode", "label", "base",
            "head", "verified", "discrepancies",
        ):
            self.assertEqual(excerpt[key], manifest[key], key)
        for tier in TIER_IDS:
            self.assertEqual(
                excerpt["tiers"][tier],
                {
                    "emitted_tokens": manifest["tiers"][tier]
                    ["emitted_tokens"],
                    "files": manifest["tiers"][tier]["files"],
                },
                tier,
            )
        # The top level stands read whole, so a field the
        # excerpt adds refuses as a field it changes does,
        # whether the manifest carries that field at
        # another value or carries no such field at all.
        self.assertEqual(
            excerpt_top_level_problems(excerpt, manifest), []
        )
        planted = dict(excerpt)
        planted["pr"] = 42
        self.assertNotEqual(
            excerpt_top_level_problems(planted, manifest), []
        )
        planted = dict(excerpt)
        planted["tiers"] = dict(excerpt["tiers"])
        planted["tiers"]["T4"] = {
            "emitted_tokens": 1, "files": 1,
        }
        self.assertNotEqual(
            excerpt_top_level_problems(planted, manifest), []
        )

    def test_recount_lines_stand_at_the_packet_close(self):
        printed = require(
            r"export const recountLines = `(.*?)`;",
            self.data, "the recount lines", re.S,
        ).group(1)
        lines = [
            line for line in printed.splitlines() if line
        ]
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0], "Recount passed")
        close = self.packet[
            self.packet.index("## Verification recount"):
        ]
        close_lines = [
            line for line in close.splitlines() if line
        ]
        positions = []
        for line in lines:
            self.assertIn(line, close_lines)
            positions.append(close_lines.index(line))
        self.assertEqual(positions, sorted(positions))
        covered = require(
            r"The recount covered (\d+) files with their "
            r"statuses and old paths, (\d+) hunks, and "
            r"(\d+) added lines and (\d+) deleted lines",
            self.packet, "the recount covered line",
        )
        self.assertEqual(
            tuple(
                int(covered.group(index))
                for index in range(1, 5)
            ),
            (
                self.n_files, self.n_hunks, self.n_added,
                self.n_deleted,
            ),
        )

    def test_hunk_excerpt_lines_stand_in_the_packet_hunk(self):
        hunk_file = require(
            r'export const hunkFile = "([^"]+)"', self.data,
            "the hunk file",
        ).group(1)
        self.assertIn(
            hunk_file,
            [item["path"] for item in self.manifest["files"]],
        )
        header = require(
            r'export const hunkHeader = "([^"]+)"', self.data,
            "the hunk header",
        ).group(1)
        section = self.packet[
            self.packet.index("## T1 The change"):
            self.packet.index("## T2 Companions")
        ]
        part = section[section.index("### " + hunk_file):]
        body = []
        header_line = None
        in_fence = False
        for line in part.splitlines():
            if line.startswith("```"):
                if in_fence:
                    break
                in_fence = True
                continue
            if not in_fence:
                continue
            if line.startswith("@@"):
                header_line = line
                continue
            if header_line is not None and line[:1] in (
                " ", "+", "-",
            ):
                body.append(line)
        self.assertIsNotNone(header_line)
        self.assertEqual(
            header,
            header_line[:header_line.index("@@", 2) + 2],
        )

        def entries(name):
            start = self.data.index(
                "export const " + name
            )
            block = self.data[
                start:self.data.index("];", start)
            ]
            found = [
                (match.start(), match.group(1),
                 match.group(2))
                for match in re.finditer(
                    r"(ctx|add)\(String\.raw`([^`]*)`\)",
                    block,
                )
            ]
            spread = block.find("...hunkShort")
            if spread < 0:
                return [
                    (kind, text)
                    for _pos, kind, text in found
                ]
            before = [
                (kind, text)
                for pos, kind, text in found if pos < spread
            ]
            after = [
                (kind, text)
                for pos, kind, text in found if pos > spread
            ]
            return before, after

        def restored(pairs):
            return [
                (" " if kind == "ctx" else "+") + text
                for kind, text in pairs
            ]

        def contiguous(run, whole):
            return any(
                whole[index:index + len(run)] == run
                for index in range(
                    len(whole) - len(run) + 1
                )
            )

        short = entries("hunkShort")
        self.assertTrue(
            contiguous(restored(short), body),
            "the short hunk excerpt",
        )
        before, after = entries("hunkWide")
        self.assertTrue(
            contiguous(restored(before + short + after),
                       body),
            "the wide hunk excerpt",
        )


class TestShowcaseRequirementSentence(unittest.TestCase):
    """The requirement sentence the page renders, held to the README.

    The install section of the page renders the requirement
    sentence of the README install heads up, git floor and
    all, and no reading held the rendering against the
    sentence, so a floor planted on the page alone passed
    every gate. This class is that reading. It takes the
    requirement clause from the README itself, in the
    flattened form the gate scripts pin reads prose in, and
    it requires the page to carry that clause whole in its
    own flattened rendering and to state no other git floor
    beside it.
    """

    CLAUSE = (
        r"Every route needs Python \d+\.\d+ or newer and "
        r"git (\d+\.\d+) or newer"
    )

    @classmethod
    def setUpClass(cls):
        cls.readme_flat = " ".join(
            README_PATH.read_text(encoding="utf-8").split()
        )
        cls.page_flat = " ".join(
            PAGE_PATH.read_text(encoding="utf-8").split()
        )
        match = re.search(cls.CLAUSE, cls.readme_flat)
        if match is None:
            raise AssertionError(
                "no requirement clause in the README"
            )
        cls.clause = match.group(0)
        cls.floor = match.group(1)

    def test_the_page_renders_the_requirement_clause_whole(self):
        self.assertIn(self.clause, self.page_flat)

    def test_the_page_states_no_other_git_floor(self):
        floors = re.findall(
            r"git (\d+\.\d+) or newer", self.page_flat
        )
        self.assertEqual(floors, [self.floor])


if __name__ == "__main__":
    unittest.main()
