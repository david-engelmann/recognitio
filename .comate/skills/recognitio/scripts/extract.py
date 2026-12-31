#!/usr/bin/env python3
"""Recognitio extractor.

Assembles a verified review packet (the pericope) for a pull request, a
commit range, or a single commit, using only the local git clone. The
extractor never trusts a hosted API diff. It resolves refs locally, builds
tiered context, and recounts files, statuses, hunks and lines with
separate git invocations before it will call a packet verified. Any
disagreement fails closed.

Every git invocation runs with its output format pinned, so ambient
configuration in the clone or in the user's global config cannot reshape
the diff under the packet. Every invocation also refuses replace
objects, so a replace ref planted in the clone cannot swap the objects
the packet is built from while the packet keeps the real head's name.
No invocation runs a driver program a repository or the caller's
environment defines. The diff family, blame, the line history reader,
the blob reader and the companion search all refuse text conversion,
the diff family also refuses external diff drivers, and configuration
the caller supplies through the environment never reaches a child
process at all.
File paths reach git as literal pathspecs, never as patterns. Path data
moves through NUL delimited output, so quoted, spaced and Unicode
paths survive end to end. All subprocess output is handled as bytes
first, so binary files and non UTF-8 content cannot crash the run.

The output directory is written only by a finished run. Arguments are
checked before any output path is touched, and the inputs are resolved
and read before the directory is opened. The output location is
resolved once and pinned for the whole run, the pair is staged beside
its final names inside that directory and moved into place with
renames under an exclusive lock, and a second run naming the same
directory is refused while the first is working. A run that fails
after its inputs were read leaves a failure receipt in place of the
old packet only where no standing verified packet stands and
leaves a standing verified packet untouched, and a run that is
refused or interrupted leaves whatever already stood in the
directory untouched.
"""

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover, the shipped hosts carry fcntl
    fcntl = None

try:
    import select
except ImportError:  # pragma: no cover, the shipped hosts carry select
    select = None

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
EXTRACTOR_VERSION = "1.3.0"
SOURCE_EXTS = {".py", ".js", ".jsx", ".ts", ".tsx", ".rs", ".go"}
MAX_CALL_SITES_PER_FUNCTION = 5
MAX_TEST_FILES = 10
MAX_MATCH_LINES_PER_TEST_FILE = 5
MAX_IMPORT_LINES_PER_FILE = 20
MAX_DEFINITIONS_PER_NAME = 3
MAX_HISTORY_FILES = 3
MAX_BLAME_RANGES = 10
MAX_BLAME_SUMMARY_LINES = 10
MAX_LOG_L_FUNCTIONS = 3
MAX_LOG_L_CHARS = 4000
MAX_RANGE_DIFF_CHARS = 8000
MAX_PR_BODY_CHARS = 4000
MAX_PRIOR_PRS = 5
MAX_PRIOR_PR_LIST = 30
MAX_SPEC_REFERENCES = 5
MAX_FINDINGS_ACCOUNTED = 100
# The companion search carries its gathered terms in batches under
# this cap, one search per batch. The cost of one search grows
# faster than its term count against the fixed per command limit
# below, and the reassignment of its returned lines grows with the
# product of its candidate lines and its term count. Measured on
# this repo tree at its 357ba2d4 head under load, with the most
# common words in the tree as the terms, one search for 100 terms
# took 56.1 seconds in the search process and 8.6 seconds in the
# reassignment, while one search for 25 terms took 7.9 seconds and
# 2.7 seconds. A batch at this cap therefore sits an order of
# magnitude under the per command limit on the worst terms this
# tree offers, and a range of any size completes as more batches
# rather than as one search that outgrows the limit.
MAX_BULK_SEARCH_TERMS = 25

# The change size bounds. A change whose changed files measure
# past these bounds is refused at input reading, before any diff
# body is read, because the cost of the reading tiers grows with
# the bytes of the change itself and a run past these bounds has
# no stated span a caller can wait against. Measured against the
# shapes the drives of this tree certify, the largest single file
# standing in a verified packet measures about ten megabytes and
# the heaviest whole change, counting the old side and the new
# side of every changed file together, measures about twenty
# megabytes, so each bound stands at about twice the heaviest
# certified shape of its kind. The refusal names the remedy the
# budget refusal already speaks, the change split into smaller
# ranges, in the words that refusal uses.
MAX_CHANGED_FILE_BYTES = 20000000
MAX_CHANGE_TOTAL_BYTES = 40000000

STATUS_NAMES = {
    "A": "added",
    "M": "modified",
    "D": "deleted",
    "R": "renamed",
    "C": "copied",
    "T": "typechange",
    "U": "unmerged",
    "X": "unknown",
}

FUNC_PATTERNS = [
    re.compile(r"(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"(?:pub(?:\([^)]*\))?\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"func\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"function\s+([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:async\s*)?(?:\(|function)"),
]

CLASS_PATTERN = re.compile(r"class\s+([A-Za-z_][A-Za-z0-9_]*)")

# A definition may carry a leading module system prefix that no
# definition pattern names. The export word of the ES module shape
# and its re-export form are stripped from a line before the
# definition patterns read it, in the name gathering, in the
# definition check and in the span search alike, so a name defined
# behind the prefix is gathered and searched for exactly as a name
# defined without it. The strip takes the prefix at the start of
# the stripped line and nothing else, so a line that merely
# mentions the word in its body keeps its reading.
_DEFINITION_PREFIX_RE = re.compile(
    r"^(?:export\s+(?:default\s+)?|export\s*\{\s*\}\s*from\s+\S+\s+)"
)

IMPORT_PATTERNS = {
    ".py": re.compile(r"^\s*(import\s+\S|from\s+\S+\s+import)"),
    ".js": re.compile(r"^\s*(import\s|const\s+.*=\s*require\(|let\s+.*=\s*require\(|var\s+.*=\s*require\()"),
    ".jsx": re.compile(r"^\s*(import\s|const\s+.*=\s*require\(|let\s+.*=\s*require\(|var\s+.*=\s*require\()"),
    ".ts": re.compile(r"^\s*(import\s|const\s+.*=\s*require\()"),
    ".tsx": re.compile(r"^\s*(import\s|const\s+.*=\s*require\()"),
    ".rs": re.compile(r"^\s*(pub\s+)?use\s"),
    ".go": re.compile(r"^\s*(import\s|\"[^\"]+\")"),
}

# Files whose diff is replaced by a named placeholder in the packet.
# The manifest still counts their lines and hunks in full, and the
# packet header names every one of them with its reason.
LOCKFILE_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "Cargo.lock",
    "poetry.lock",
    "Pipfile.lock",
    "Gemfile.lock",
    "composer.lock",
    "go.sum",
    "flake.lock",
    "packages.lock.json",
}
# Files whose whole purpose is to steer the agent that loads the
# tree. A change to one changes agent behaviour rather than merely
# describing code, so the packet flags it in the triage list and in
# the manifest instead of listing it exactly like ordinary code.
# The set is name based and deterministic. It covers the agent
# guidance names hosts load at any depth, the Copilot instructions
# file name, the path specific Copilot instructions files under
# .github/instructions, the Cursor rules names, the Claude
# rules files under .claude/rules, and the plugin surfaces
# below in is_instruction_path, the output styles and the
# plugin agent files at the plugin root.
INSTRUCTION_BASENAMES = {
    "AGENTS.md",
    "CLAUDE.md",
    "SKILL.md",
    "GEMINI.md",
    "copilot-instructions.md",
    ".cursorrules",
}
GENERATED_SUFFIXES = (
    ".pb.go",
    "_pb2.py",
    "_pb2_grpc.py",
    ".min.js",
    ".min.css",
    ".generated.ts",
    ".generated.tsx",
)

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
ISSUE_REF_RE = re.compile(r"#(\d+)\b")
FINDING_RE = re.compile(r"^(.*?):(\d+):\s?(.*)$")

# Pin the output format of every git invocation. Ambient configuration,
# whether it sits in the clone under review or in the user's global
# config, must not be able to reshape the data the packet is built from
# or the data the recount reads.
GIT_PIN = [
    "-c", "core.quotepath=false",
    "-c", "diff.noprefix=false",
    "-c", "diff.mnemonicPrefix=false",
    "-c", "color.ui=false",
    "-c", "color.diff=false",
    "-c", "color.grep=false",
    "-c", "color.status=false",
    "-c", "grep.column=false",
    "-c", "diff.interHunkContext=0",
    # A rename limit of zero is no limit in git, so inexact rename
    # and copy detection always runs in full. Pinning it here, on
    # the command line, overrides any diff.renameLimit a clone or
    # a global config carries, which would otherwise switch the
    # inexact pass off in silence and read copies as additions and
    # renames as a deletion beside an addition.
    "-c", "diff.renameLimit=0",
    # The diff algorithm is histogram on every reader, not only on
    # the body diffs that carry the flag in their argument list.
    # The numstat family, the name status family, the stat
    # fallback and the line history reader obey this pin, so the
    # counts the manifest is built from and the bodies the packet
    # shows are one reading of the change under one algorithm,
    # whatever algorithm a clone or a global config prefers.
    "-c", "diff.algorithm=histogram",
    # A submodule pointer move is a change in the packet. An
    # ambient ignore setting at all would delete it in silence
    # from every diff the fetch reads, and a display setting of
    # diff or log would rewrite its body with content from inside
    # the submodule or break the run outright, so the ignore
    # behaviour is pinned to the value that reports pointer moves
    # and the display is pinned to the short form.
    "-c", "diff.ignoreSubmodules=none",
    "-c", "diff.submodule=short",
    # Shortened hashes stand at seven characters on every surface
    # that prints one, the oneline commit lists, the index lines
    # inside diff bodies and the range diff output alike, so a
    # packet stamped in one clone is not refused in another over
    # display width alone.
    "-c", "core.abbrev=7",
    # Commit subjects are recoded to UTF-8 on every log reading.
    # A commit that declares a legacy encoding otherwise hands the
    # packet raw legacy bytes under an ambient log output
    # encoding, and the shipped packet is then not a valid UTF-8
    # document at all.
    "-c", "i18n.logOutputEncoding=UTF-8",
    # Attributes come from the tree under review alone. The user
    # attributes file, named by configuration or standing at its
    # default location, is switched off by the empty value, the
    # attribute tree configuration is switched off the same way,
    # and every diff reading invocation also carries an attribute
    # source pin naming the reviewed tree, which overrides the
    # attribute source variable in the caller environment. The
    # clone info attributes file is the one source no pin can
    # confine, because git gives it the highest precedence of any
    # attribute source, so a clone carrying one is refused where
    # the inputs are resolved rather than read under it.
    "-c", "core.attributesFile=",
    "-c", "attr.tree=",
]
# Every invocation that can produce or read diff text also refuses
# external diff drivers and textconv filters, both of which can
# rewrite the text of a change. A textconv driver is named by the
# attributes of the tree under review and defined in configuration,
# so an unpinned reader would run a program the reviewed party or
# the caller's environment chose and would read its output as
# evidence. Blame applies a textconv filter by default, so it
# carries these flags beside the diff family, the line history
# reader and the blob reader. The companion search takes the
# textconv refusal alone, because it has no external diff form.
DIFF_FLAGS = ["--no-ext-diff", "--no-textconv"]


class GitError(Exception):
    pass


class Proc:
    """A finished subprocess with text output decoded byte safely."""

    def __init__(self, returncode, stdout, stderr):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def display_path(path):
    """Render a path as one safe line of packet text.

    A path is data the reviewed party controls and it can carry a
    newline. Written raw into a heading or a list it would print
    forged packet sections in the packet's own voice and it would
    split one record across lines. Control characters are escaped
    instead, so a crafted name stays one inert line everywhere the
    packet names a file. The manifest keeps the true path as data.
    """
    if path is None:
        return ""
    out = []
    for char in str(path):
        if char == "\\":
            out.append("\\\\")
        elif char == "\n":
            out.append("\\n")
        elif char == "\r":
            out.append("\\r")
        elif char == "\t":
            out.append("\\t")
        elif ord(char) < 32 or ord(char) == 127:
            out.append("\\x%02x" % ord(char))
        elif char in ("\u0085", "\u2028", "\u2029"):
            # Unicode line separators split lines for many readers
            # even though they are not newline characters, so a
            # name carrying one would print a second line that
            # looks like packet structure to those readers.
            out.append("\\u%04x" % ord(char))
        elif 0xD800 <= ord(char) <= 0xDFFF:
            # A name carrying a byte that is not valid UTF-8
            # rides through the git readings as a surrogate
            # escape, and a packet printing it raw is not itself
            # valid UTF-8, so no reader could decode the packet
            # that names the file. The byte is spelled with the
            # same escape the separators above take, so the name
            # stands in the packet as inert text and the manifest
            # keeps the true path as data.
            out.append("\\u%04x" % ord(char))
        elif char in (
            "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
            "\u2066", "\u2067", "\u2068", "\u2069",
            "\u200b", "\u200c", "\u200d", "\u200e", "\u200f",
            "\u2060", "\ufeff",
        ):
            # Bidirectional controls reorder the text that follows
            # them in any ordinary renderer, and zero width marks
            # hide inside a name, so a name carrying one would
            # display as a different name than the file the packet
            # names. They are escaped like the separators above.
            out.append("\\u%04x" % ord(char))
        else:
            out.append(char)
    return "".join(out)


def terminal_control_character(text):
    """The first terminal control character in a text, or None.

    A terminal acts on the escape character and its sequence
    family instead of printing them, so a text carrying one can
    show a reader colours and a cleared screen and a changed
    window title and a clickable link whose target the link text
    does not name, and a line whose head its own tail overwrites.
    The text a reader then sees is not the text the recount
    counted. The refused set is the escape character, the C0
    controls other than tab and newline and the vertical tab
    and the form feed, and the delete
    character. A carriage return is refused only where
    it stands alone, because a carriage return standing ahead of
    a newline is the CRLF ending a genuine file can carry, while
    a carriage return inside a line is the overwrite shape
    itself. Tab stands because it is ordinary source text, and
    newline stands because it is the line structure of the text
    itself. The vertical tab and the form feed stand beside
    them, because a terminal prints both as spacing and acts
    on neither, and genuine source text carries both, the form
    feed as a page break in a comment. The C1 controls stand outside the set, because in a
    packet they arrive as UTF-8 characters no terminal acts on
    as controls, the single bytes that name them in an eight
    bit encoding cannot stand in a packet the check can decode
    at all, and the next line character among them can stand in
    a genuine file name whose diff header prints it raw and
    whose packet stamps today. The packet check carries its own
    copy of this reading, and the two copies are held to one
    behaviour by the agreement test in the packet check test
    suite.
    """
    for index, char in enumerate(text):
        code = ord(char)
        if char == "\r":
            if index + 1 < len(text) and text[index + 1] == "\n":
                continue
            return char
        if code < 32 and char not in ("\t", "\n", "\x0b", "\x0c"):
            return char
        if code == 127:
            return char
    return None


SURROGATE_BYTE_RE = re.compile("[\udc80-\udcff]")


def surrogate_byte_name(char):
    """The bracketed name of one surrogate escaped byte."""
    return "[0x%02X]" % (ord(char) - 0xDC00)


def sanitize_packet_text(text):
    """Keep raw NUL bytes and undecodable bytes out of packet text.

    A blob that turns from binary to text is shown through a text
    diff, and the old side of that diff can carry raw NUL bytes
    into a document every downstream tool reads as Markdown text.
    The byte is named instead of carried, which changes no line
    count because the replacement holds no newline. A byte that
    is not valid UTF-8 rides through the git readings under a
    surrogate escape, and a packet carrying that escape is not
    itself valid UTF-8, so the escape is named by its byte the
    same way, and every surface that builds, prices or recounts
    packet text sees the one canonical spelling this function
    returns.
    """
    if not text:
        return text
    text = text.replace("\x00", "[NUL]")
    if SURROGATE_BYTE_RE.search(text):
        text = SURROGATE_BYTE_RE.sub(
            lambda match: surrogate_byte_name(match.group(0)), text
        )
    return text


# The control bytes a binary signature can carry, named the way
# the NUL naming above names NUL. A blob that turns from binary
# to text is shown through a text diff whose old side prints the
# binary form's own bytes as text, and a genuine binary signature
# carries control bytes beside its NULs, so the binary transition
# reading names every control byte it can meet instead of
# refusing the whole run on a byte its own sanitiser exists to
# name. Tab and newline stand unnamed because they are the text
# structure itself, and a carriage return standing ahead of a
# newline stands with them as a CRLF ending.
BINARY_CONTROL_NAMES = {
    0x00: "[NUL]", 0x01: "[SOH]", 0x02: "[STX]", 0x03: "[ETX]",
    0x04: "[EOT]", 0x05: "[ENQ]", 0x06: "[ACK]", 0x07: "[BEL]",
    0x08: "[BS]", 0x0B: "[VT]", 0x0C: "[FF]", 0x0E: "[SO]",
    0x0F: "[SI]", 0x10: "[DLE]", 0x11: "[DC1]", 0x12: "[DC2]",
    0x13: "[DC3]", 0x14: "[DC4]", 0x15: "[NAK]", 0x16: "[SYN]",
    0x17: "[ETB]", 0x18: "[CAN]", 0x19: "[EM]", 0x1A: "[SUB]",
    0x1B: "[ESC]", 0x1C: "[FS]", 0x1D: "[GS]", 0x1E: "[RS]",
    0x1F: "[US]", 0x7F: "[DEL]",
}


def sanitize_binary_transition_text(text):
    """Name the control bytes of a binary form shown as text.

    Only the per file text reading of a file that changed from
    binary content to text passes through here. Ordinary text
    keeps the ordinary refusal for its control characters,
    because a genuine text file carrying an escape or a lone
    carriage return is a different fault than a binary signature
    standing on the deleted side of a transition diff. A carriage
    return standing ahead of a newline keeps its CRLF reading,
    and one standing alone is named like the rest.
    """
    if not text:
        return text
    text = sanitize_packet_text(text)
    out = []
    index = 0
    while index < len(text):
        char = text[index]
        code = ord(char)
        if char == "\r":
            if index + 1 < len(text) and text[index + 1] == "\n":
                out.append(char)
            else:
                out.append("[CR]")
            index += 1
            continue
        name = BINARY_CONTROL_NAMES.get(code)
        if name is not None:
            out.append(name)
        else:
            out.append(char)
        index += 1
    return "".join(out)


# Credential shaped values are masked wherever packet text is
# printed. A private key block, an AWS access key shape, and a
# GitHub token shape are secrets by shape in any file that
# carries them, so the packet names the shape and withholds the
# value. The mask holds no newline and keeps a leading diff
# marker, so line counts and diff structure stand unchanged.
PRIVATE_KEY_BEGIN_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----")
PRIVATE_KEY_END_RE = re.compile(
    r"-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----")
AWS_KEY_RE = re.compile(r"(?:AKIA|ASIA)[0-9A-Z]{16}")
GITHUB_TOKEN_RE = re.compile(
    r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
)
KEY_BODY_LINE_RE = re.compile(r"[A-Za-z0-9+/]+={0,2}")
REDACTED_KEY_LINE = "[redacted private key]"
REDACTED_VALUE = "[redacted credential]"


def mask_credential_text(text):
    """Mask credential shaped values in printed packet text.

    A key block standing whole in the text is masked from
    its opening line to its closing line. A severed key
    block tail is masked as well, a run of key body lines
    closing at a block closing line with no opening line
    above it in the text, because the body lines are key
    material whether or not the opening line stands in the
    text. Key body lines standing with neither an opening
    line above them nor a closing line below them in the
    text engage no masking here, because a run of base64
    shaped lines alone is ordinary text in too many shapes
    to price as a key.
    """
    if not text:
        return text
    out = []
    in_key_block = False
    for line in text.split("\n"):
        prefix = ""
        body = line
        if body[:1] in ("+", "-", " ") and (
            PRIVATE_KEY_BEGIN_RE.search(body)
            or PRIVATE_KEY_END_RE.search(body)
            or in_key_block
        ):
            prefix, body = body[:1], body[1:]
        if in_key_block:
            if PRIVATE_KEY_END_RE.search(body):
                in_key_block = False
            out.append(prefix + REDACTED_KEY_LINE)
            continue
        if PRIVATE_KEY_BEGIN_RE.search(body):
            in_key_block = True
            out.append(prefix + REDACTED_KEY_LINE)
            continue
        if PRIVATE_KEY_END_RE.search(line):
            run = []
            index = len(out) - 1
            while index >= 0:
                printed = out[index]
                content = printed[1:] \
                    if printed[:1] in ("+", "-", " ") else printed
                if not key_body_line(content):
                    break
                run.append(index)
                index -= 1
            if run:
                for index in run:
                    marker = out[index][:1] \
                        if out[index][:1] in ("+", "-", " ") else ""
                    out[index] = marker + REDACTED_KEY_LINE
                closing = prefix \
                    if PRIVATE_KEY_END_RE.search(body) else ""
                out.append(closing + REDACTED_KEY_LINE)
                continue
        body = AWS_KEY_RE.sub(REDACTED_VALUE, body)
        body = GITHUB_TOKEN_RE.sub(REDACTED_VALUE, body)
        out.append(prefix + body)
    return "\n".join(out)


def text_carries_credential_shape(text):
    """Whether a text carries a credential shape in its body.

    The three shapes the value mask reads, a private key
    block opening, an AWS access key and a GitHub token, are
    secrets by shape in any file that carries them, so a body
    carrying one is credential bearing whatever name the
    file stands under. A severed key block tail carries the
    shape as well, a run of key body lines closing at a
    block closing line with no opening line above it,
    because the body lines are key material whether or not
    the opening line stands in the file. Key body lines
    standing with neither an opening nor a closing line in
    the body engage no reading here, because a run of base64
    shaped lines alone is ordinary text in too many shapes
    to price as a key.
    """
    return bool(
        PRIVATE_KEY_BEGIN_RE.search(text)
        or severed_key_block_spans(text.split("\n"))
        or AWS_KEY_RE.search(text)
        or GITHUB_TOKEN_RE.search(text)
    )


HUNK_HEADER_RE = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: (.*))?$"
)


def key_block_spans(lines):
    """The inclusive line spans the private key blocks cover.

    A span opens at a block opening line and closes at its
    block closing line. A block no closing line ends runs to
    the last line of the file, because the mask withholds a
    block body from its opening onward on the same reading.
    """
    spans = []
    start = None
    for index, line in enumerate(lines):
        if start is None:
            if PRIVATE_KEY_BEGIN_RE.search(line):
                start = index
        elif PRIVATE_KEY_END_RE.search(line):
            spans.append((start, index))
            start = None
    if start is not None:
        spans.append((start, len(lines) - 1))
    return spans


def key_body_line(line):
    """Whether a line reads as the body line of a key block.

    A key body line is base64 text and nothing else, at
    least eight characters of the base64 alphabet with its
    padding, a carriage return the line ending carries set
    aside. Prose and code lines carry spaces and marks the
    alphabet does not, so the reading prices the shape of a
    key body and not the shape of ordinary text.
    """
    text = line.rstrip("\r")
    return len(text) >= 8 and \
        KEY_BODY_LINE_RE.fullmatch(text) is not None


def severed_key_block_spans(lines):
    """The inclusive line spans the severed key blocks cover.

    A severed block is the tail of a key block standing with
    no opening line above it, a run of key body lines closing
    at a block closing line, and its span opens at the first
    line of the run and closes at the closing line. A closing
    line a whole block span covers closes that block and
    opens no severed span. A run standing under an opening
    line is no severed block, because the whole block
    reading covers it, and key body lines standing with no
    closing line below them open no span, because a run of
    base64 shaped lines alone is ordinary text in too many
    shapes to price as a key.
    """
    spans = []
    covered = key_block_spans(lines)
    for index, line in enumerate(lines):
        if not PRIVATE_KEY_END_RE.search(line):
            continue
        if any(low <= index <= high for low, high in covered):
            continue
        start = index - 1
        while start >= 0 and key_body_line(lines[start]):
            start -= 1
        start += 1
        if start < index:
            spans.append((start, index))
    return spans


def label_line_index(lines, start, label):
    """The index of the line a hunk header label names, or None.

    The label is the function context line git read above the
    hunk, so the search walks upward from the line above the
    hunk opening and takes the nearest line that matches. A
    carriage return the line ending carries is not part of
    the line for the match.
    """
    wanted = label.rstrip("\r")
    index = start - 2
    while index >= 0:
        if lines[index].rstrip("\r") == wanted:
            return index
        index -= 1
    return None


def mask_hunk_header_labels(repo, diff_base, head, entry, chunk):
    """Mask credential shapes standing in hunk header labels.

    A hunk header can carry a line of the file as its function
    context label, and a line of a private key block standing
    there prints in clear where the value mask never looks,
    because the mask reads body lines and a label is not one.
    A label standing on a key block line is replaced whole by
    the redacted key line, and a label carrying an AWS access
    key or a GitHub token shape is masked in place, while an
    ordinary function label prints untouched. Whether a label
    stands on a key block line is read from the file bodies
    themselves, because the block opening can stand outside
    the hunk the label heads, so no reading of the chunk
    alone can settle it. A severed key block tail counts
    as a block here as well, its spans read from the same
    bodies, because its body lines are key material whether
    or not an opening line stands in the file. The bodies
    are read only for an entry whose chunk carries a
    labelled header.
    """
    lines = chunk.split("\n")
    labeled = []
    for index, line in enumerate(lines):
        match = HUNK_HEADER_RE.match(line)
        if match and match.group(5):
            labeled.append((index, match))
    if not labeled:
        return chunk
    sides = {}
    for side, ref, path in (
        ("old", diff_base, entry.get("old_path") or entry["path"]),
        ("new", head, entry["path"]),
    ):
        data = file_bytes(repo, ref, path)
        if data is None:
            sides[side] = (None, [])
        else:
            body_lines = decode_bytes(data).split("\n")
            spans = key_block_spans(body_lines)
            spans += severed_key_block_spans(body_lines)
            sides[side] = (body_lines, spans)
    for index, match in labeled:
        label = match.group(5)
        old_count = int(match.group(2)) if match.group(2) else 1
        order = ("old", "new") if old_count else ("new", "old")
        masked = None
        for side in order:
            body_lines, spans = sides[side]
            if body_lines is None:
                continue
            start = int(match.group(1)) if side == "old" \
                else int(match.group(3))
            found = label_line_index(body_lines, start, label)
            if found is None:
                continue
            if any(low <= found <= high for low, high in spans):
                masked = REDACTED_KEY_LINE
            break
        if masked is None:
            if PRIVATE_KEY_BEGIN_RE.search(label) or \
                    PRIVATE_KEY_END_RE.search(label):
                masked = REDACTED_KEY_LINE
            else:
                masked = GITHUB_TOKEN_RE.sub(
                    REDACTED_VALUE,
                    AWS_KEY_RE.sub(REDACTED_VALUE, label),
                )
        if masked != label:
            lines[index] = lines[index][:match.start(5)] + masked
    return "\n".join(lines)


def mask_chunk_key_block_bodies(repo, diff_base, head, entry, chunk):
    """Mask key block body lines standing in a diff chunk.

    The value mask tracks a key block from an opening line
    standing in the printed text, so a hunk that opens below
    the opening of a block prints the block its body lines
    in clear as context and changed lines, and a severed key
    block tail, whose opening line stands nowhere in the
    file, prints the same way. This pass reads the block
    spans from the file bodies themselves, whole blocks and
    severed tails alike, and replaces every chunk body line
    whose place in its file falls inside a span with the
    redacted key line, keeping the line its diff marker so
    line counts and diff structure stand unchanged. A
    context line is read at both its places, an added line
    at its new place and a removed line at its old place,
    and a body line standing outside every span prints
    untouched. The bodies are read only for a chunk carrying
    a line that could stand inside a block, a block boundary
    line or a key body shaped line, so an ordinary chunk
    pays no body read.
    """
    lines = chunk.split("\n")
    candidate = False
    for line in lines:
        body = line[1:] if line[:1] in ("+", "-", " ") else line
        if PRIVATE_KEY_BEGIN_RE.search(body) or \
                PRIVATE_KEY_END_RE.search(body) or \
                key_body_line(body):
            candidate = True
            break
    if not candidate:
        return chunk
    sides = {}
    for side, ref, path in (
        ("old", diff_base, entry.get("old_path") or entry["path"]),
        ("new", head, entry["path"]),
    ):
        data = file_bytes(repo, ref, path)
        if data is None:
            sides[side] = []
        else:
            body_lines = decode_bytes(data).split("\n")
            spans = key_block_spans(body_lines)
            spans += severed_key_block_spans(body_lines)
            sides[side] = spans
    if not sides["old"] and not sides["new"]:
        return chunk
    old_place = None
    new_place = None
    for index, line in enumerate(lines):
        if line.startswith("diff --git "):
            old_place = None
            new_place = None
            continue
        match = HUNK_HEADER_RE.match(line)
        if match:
            old_place = int(match.group(1)) - 1
            new_place = int(match.group(3)) - 1
            continue
        if old_place is None or line == "":
            continue
        marker = line[:1]
        if marker == "-":
            places = (("old", old_place),)
            old_place += 1
        elif marker == "+":
            places = (("new", new_place),)
            new_place += 1
        elif marker == " ":
            places = (("old", old_place), ("new", new_place))
            old_place += 1
            new_place += 1
        else:
            continue
        for side, place in places:
            if any(
                low <= place <= high for low, high in sides[side]
            ):
                lines[index] = marker + REDACTED_KEY_LINE
                break
    return "\n".join(lines)


def decode_bytes(data):
    """Decode subprocess bytes without ever failing.

    Surrogate escapes carry undecodable bytes through as data, so CRLF
    endings and legacy encodings survive into the packet unchanged.
    """
    return data.decode("utf-8", "surrogateescape")


def companion_lines(text):
    """The lines of one decoded companion carrier.

    The byte search counts lines by newline alone, so the
    companion reading splits on the newline alone as well. A
    split on every boundary the string rules know would cut a
    legacy encoded carrier at its accented bytes and renumber
    every line after the first, and the context blocks would
    then print rows under line numbers the search never used.
    A carriage return standing at a line end is part of the
    line ending and not of the line. A vertical tab or a form
    feed standing inside a row is named in brackets where it
    stands, the same naming the packet builder gives a NUL,
    because the packet level terminal reading admits both
    characters as spacing while the packet check recount reads
    companion lines through this same split, so the named form
    is the one form both sides count.
    """
    rows = text.split("\n")
    if rows and rows[-1] == "":
        rows.pop()
    cleaned = []
    for row in rows:
        if row.endswith("\r"):
            row = row[:-1]
        cleaned.append(
            row.replace("\x0b", "[VT]").replace("\x0c", "[FF]")
        )
    return cleaned


def companion_read_text(data):
    """Decode one companion carrier file for its context lines.

    Companion evidence is read through this one reader by the call
    sites tier and by the packet check recount alike, so a carrier
    the two disagree on cannot slip between them. Bytes that are
    valid UTF-8 read as themselves. A file standing in UTF-16 with
    a byte order mark reads as its decoded text, but only when the
    decoded text still reads as text. The still text reading asks
    the decoded text to encode as UTF-8, to hold no control
    character other than the ones text itself uses, the tab and
    the line breaks and the NUL a string value can carry, and to
    hold at least one character from a script this skill is
    written for, a Latin letter or a Greek letter or a Cyrillic
    letter or a kana or a Hangul syllable standing beside no
    character from the ideograph extension block, or a Han
    character from the common ideograph block with every
    character of the text standing in that block or as a
    space or as a digit or as one of the characters code
    text is punctuated with and no character from the
    extension
    block beside it, because a mark standing in front of a
    plain body pairs its bytes into wide characters across
    scripts and blocks, into kana beside ideographs and
    into symbols and unassigned points no text mixes in,
    and some pair in any long plain body lands in the
    control range besides. The control reading refuses only
    the control characters no source text carries, the
    escape and the bell and their kin, because the tab and
    the line breaks and the form feed and the vertical tab
    and the NUL a string value can carry all stand in
    genuine text, the form feed as a page break in a
    comment and the rest inside values.
    Genuine UTF-16 text written for this skill to read stands
    in one of those scripts, and it can hold a literal NUL
    inside a string value. Anything else is converted byte
    for byte into characters of that byte value, so a legacy encoded
    carrier, one accented byte in a Latin 1 comment being the
    common shape, keeps every line it carries and its ASCII lines
    read exactly as written. Returns None only when no bytes stand,
    or when the bytes carry a NUL outside a UTF-16 reading, because
    a carrier with a NUL in it is a binary file and no line of it is
    source evidence however its bytes align.
    """
    if data is None:
        return None
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        try:
            decoded = data.decode("utf-16")
        except UnicodeDecodeError:
            decoded = None
        accepted = False
        if decoded is not None:
            try:
                decoded.encode("utf-8")
                has_extension = any(
                    "\u3400" <= char <= "\u4dbf" for char in decoded
                )
                accepted = not any(
                    unicodedata.category(char) == "Cc"
                    and char not in "\x00\t\n\r\x0b\x0c"
                    for char in decoded
                ) and (
                    any(
                        unicodedata.name(char, "").startswith(
                            ("LATIN ", "GREEK ", "CYRILLIC ")
                        )
                        for char in decoded
                    )
                    or (
                        not has_extension
                        and any(
                            unicodedata.name(char, "").startswith(
                                ("HIRAGANA ", "KATAKANA ", "HANGUL ")
                            )
                            for char in decoded
                        )
                    )
                    or (
                        not has_extension
                        and any(
                            "\u4e00" <= char <= "\u9fff"
                            for char in decoded
                        )
                        and all(
                            "\u4e00" <= char <= "\u9fff"
                            or char.isspace()
                            or char.isdigit()
                            or char in "=+*(){}[]<>:;,.!?/\\_-\"'`#@$%^&|~"
                            for char in decoded
                        )
                    )
                )
            except UnicodeEncodeError:
                accepted = False
        if accepted:
            return decoded
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


# Git location variables are scrubbed from the child environment. An
# exported GIT_DIR defeats git -C, so an extractor launched from a git
# hook or a configured shell would silently read a different
# repository, and the recount would read that same repository and
# still agree with the packet. The replace object controls are
# scrubbed for the same reason and then pinned off outright in
# run_process. A replace ref in the clone under review redirects
# every object read to a different object, so assembly and recount
# would agree perfectly about the wrong tree under the real head's
# name, and no output pin can see it.
GIT_LOCATION_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_NAMESPACE",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_REPLACE_REF_BASE",
    # The graft file variable is forced on in the child
    # environment and never dropped, so the parity plant
    # derives it from the scrub list here and holds the
    # forced value to account rather than to absence. The
    # pin names an empty file the run controls, so a caller
    # supplied grafts file never reaches a child either.
    # Left to the caller, the variable would hand every
    # child a grafts file of the caller's choosing, which
    # rewrites the parentage of the history the packet
    # certifies while the packet keeps the real head name,
    # and a clone carrying its own grafts file is refused
    # where the inputs are resolved.
    "GIT_GRAFT_FILE",
)

# Driver and configuration variables are scrubbed beside the location
# variables. Configuration supplied through the environment can define
# a textconv or external diff driver outright, with no entry in any
# config file a reviewer could read first, and the remaining names hand
# a child process a program to run in place of its pager, its diff
# renderer or its own subcommands. None of them may reach a child.
GIT_DRIVER_ENV_VARS = (
    "GIT_EXTERNAL_DIFF",
    "GIT_DIFF_OPTS",
    "GIT_PAGER",
    "GIT_EXEC_PATH",
)
GIT_CONFIG_ENV_PREFIX = "GIT_CONFIG"

# Attribute source variables are scrubbed beside the driver family.
# The attribute source variable names a tree whose attributes every
# child would read in place of the reviewed tree, and the global
# and system attribute variables name files outside the reviewed
# tree that would reshape its markings the same way. The diff
# readings carry an attribute source pin of their own as well, so
# either layer alone confines the markings to the reviewed tree.
GIT_ATTR_ENV_VARS = (
    "GIT_ATTR_SOURCE",
    "GIT_ATTR_GLOBAL",
    "GIT_ATTR_SYSTEM",
)

# Pathspec mode variables are scrubbed for the same reason. The
# wrapper hands every pathspec to git under the literal pathspecs
# flag, and a caller shell that exports the case insensitive or
# glob pathspec mode for its own work makes git refuse that
# combination outright, which fails extraction closed on exactly
# the attribute marked files whose per file readings carry a
# pathspec. No pathspec mode from the caller may reach a child.
GIT_PATHSPEC_ENV_VARS = (
    "GIT_LITERAL_PATHSPECS",
    "GIT_GLOB_PATHSPECS",
    "GIT_ICASE_PATHSPECS",
    "GIT_NOGLOB_PATHSPECS",
)


def scrubbed_child_env():
    """The environment every child process runs under."""
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in GIT_LOCATION_VARS
        and key not in GIT_DRIVER_ENV_VARS
        and key not in GIT_ATTR_ENV_VARS
        and key not in GIT_PATHSPEC_ENV_VARS
        and not key.startswith(GIT_CONFIG_ENV_PREFIX)
    }
    # The second belt behind the --no-replace-objects flag every git
    # invocation carries. Whichever layer a future call site forgets,
    # the other still refuses replacement objects.
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    # The system attributes file stands outside the reviewed tree
    # beside the user attributes file the pin list switches off,
    # so its readings are refused here as well.
    env["GIT_ATTR_NOSYSTEM"] = "1"
    # Every child reads grafts from the one empty file this run
    # controls, never from the clone under review. The graft
    # refusal at input resolution reads the clone file once, and
    # before this pin a graft planted after that reading was
    # honoured by the calls that assemble and recount the packet,
    # which then certified the grafted parentage under the real
    # head name. The replace refusal needed no such pin because
    # its flag rides on every invocation. The graft file variable
    # stands scrubbed above, so the spelling set here is the only
    # one a child can see.
    graft_pin = _graft_pin_path()
    if graft_pin is not None:
        env["GIT_GRAFT_FILE"] = graft_pin
    return env


# One empty grafts file stands created on first use and held for
# the life of the process, so the graft pin below always names a
# file that stands in place. The empty file grafts nothing. A
# failure to create it leaves the pin unset, in which shape the
# upfront graft refusal and the scrub of the caller variable
# still stand.
_GRAFT_PIN_PATH = None


def _graft_pin_path():
    """Create the run's empty grafts file once and return its path."""
    global _GRAFT_PIN_PATH
    if _GRAFT_PIN_PATH is None:
        try:
            import tempfile
            handle, path = tempfile.mkstemp(
                prefix="recognitio-grafts-"
            )
            os.close(handle)
            _GRAFT_PIN_PATH = path
        except OSError:
            return None
    return _GRAFT_PIN_PATH


# Every child process gets a timeout, the network calls to the GitHub
# CLI included. A stalled call must fail the run, never hang it. The
# value is a stall guard and not a work budget. It stands far above
# the slowest legitimate command the run makes, which is one batched
# companion search at the MAX_BULK_SEARCH_TERMS cap, measured at
# about 11 seconds for the worst terms this repo tree offers under
# load, so a call still working at this limit is read as stalled
# rather than slow, and the batching cap is what keeps that reading
# true as ranges grow.
PROCESS_TIMEOUT_SECONDS = 120

# The batch reader its stall bound takes the same figure and the
# same basis as the runner bound above. The batch process is a
# child like any other, and a wait for more of its bytes that
# stands still for this long is read as stalled rather than slow,
# so the reading path fails the run in the runner its timeout
# voice instead of blocking past every stated bound.
BATCH_READ_TIMEOUT_SECONDS = PROCESS_TIMEOUT_SECONDS


COMMAND_DISPLAY_LIMIT = 512


def command_display(argv):
    """The spelling of a command as an error message names it.

    A command whose full spelling runs past the display limit
    is named by its opening parts and its size instead. The
    bulk companion search carries every gathered pattern as
    an argument, so its full spelling runs to tens of
    thousands of characters, and a failure receipt that
    carried that spelling in full measured 197,551 bytes on
    the lifetime range of this repo, all but 687 bytes of it
    the one command string. The opening parts name the call
    and the counts name its shape, and the patterns
    themselves stand in the change the run was reading, so
    no evidence is lost by the bound.
    """
    parts = [str(part) for part in argv]
    joined = " ".join(parts)
    if len(joined) <= COMMAND_DISPLAY_LIMIT:
        return joined
    opening = joined[:COMMAND_DISPLAY_LIMIT]
    opening = opening[:opening.rfind(" ")]
    return "%s ... (%d arguments, %d characters in full)" % (
        opening, len(parts), len(joined),
    )


def run_process(argv, cwd=None):
    env = scrubbed_child_env()
    try:
        return subprocess.run(
            list(argv), cwd=str(cwd) if cwd is not None else None,
            capture_output=True, env=env,
            timeout=PROCESS_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise GitError(
            "command timed out after %d seconds: %s"
            % (
                PROCESS_TIMEOUT_SECONDS,
                command_display(argv),
            )
        ) from exc
    except OSError as exc:
        # A missing executable, the GitHub CLI most often, is a run
        # failure in the tool's own voice, never a raw traceback. The
        # caller routes GitError to the failure receipt and exit 2.
        raise GitError(
            "could not run %s: %s" % (argv[0], exc)
        ) from exc


def run_argv(argv, cwd, check, label):
    result = run_process(argv, cwd=cwd)
    proc = Proc(
        result.returncode,
        decode_bytes(result.stdout),
        decode_bytes(result.stderr),
    )
    if check and proc.returncode != 0:
        raise GitError(
            "%s failed with exit %d: %s"
            % (label, proc.returncode, proc.stderr.strip())
        )
    return proc


def run_git(repo, args, check=True, global_flags=()):
    # --no-replace-objects refuses replace refs, so the objects read
    # are the objects the recorded refs name. --literal-pathspecs
    # makes every pathspec in the invocation a literal path, so a
    # file named with glob characters is measured as itself and never
    # as a pattern that borrows a neighbour's diff.
    # --no-pager stands beside the replace and pathspec refusals, so
    # a pager program named by clone config, global config or the
    # environment can never run for an invocation whose output the
    # packet reads as data.
    argv = (
        ["git", "--no-pager", "--no-replace-objects",
         "--literal-pathspecs"]
        + list(global_flags)
        + ["-C", str(repo)] + GIT_PIN + list(args)
    )
    proc = run_argv(argv, None, check, "git " + " ".join(args))
    # Git reports a skipped rename detection pass on standard error
    # while still exiting zero, so checking the exit code alone
    # discards the one warning that says the diff under the packet
    # was degraded. Surface it as a run failure instead, so it
    # reaches the failure receipt and no stamped packet can rest on
    # a detection pass that never ran.
    lowered = proc.stderr.lower()
    if "rename detection was skipped" in lowered or \
            "exhaustive rename detection" in lowered:
        raise GitError(
            "git reported that rename detection was skipped, so the "
            "diff cannot be trusted as a complete reading of the "
            "change: %s" % proc.stderr.strip()
        )
    return proc


def run_cmd(cwd, args, check=True):
    return run_argv(list(args), cwd, check, " ".join(args))


def rev_parse(repo, ref):
    return run_git(repo, ["rev-parse", "--verify", ref + "^{commit}"]).stdout.strip()


def rev_parse_input(repo, ref):
    """Resolve one revision the caller named as an input.

    A revision that does not resolve meets the runner raw form
    with git words inside it and no sentence of this tool, so
    the failure stands reworded here at the input door in the
    shape the partial clone rewording speaks, the tool sentence
    first naming the revision, the ground, and the remedy, with
    the git failure standing in full below it. Revisions the
    tool resolves for its own bookkeeping keep the plain
    reading, because a failure there is an internal fault and
    not a name the caller gave.
    """
    try:
        return rev_parse(repo, ref)
    except GitError as exc:
        raise GitError(
            "the revision %s does not resolve to a commit in "
            "this repository, so no packet can be built from "
            "it. Check the spelling, and if the revision lives "
            "in another clone fetch it into this one first, "
            "then run again. The git failure underneath stands "
            "in full below. %s" % (ref, exc)
        ) from exc


def merge_base(repo, left, right):
    result = run_git(
        repo, ["merge-base", left, right], check=False
    )
    if result.returncode != 0 or not result.stdout.strip():
        # Two endpoints with no common ancestor have no merge
        # base, and git answers that case with a bare failure
        # and no words of its own. The refusal names the case
        # itself, because a packet built between unrelated
        # histories would read as a change it is not.
        raise GitError(
            "the endpoints %s and %s share no history, so they "
            "have no merge base and no packet can be built "
            "between them. Name two revisions that share an "
            "ancestor, then run again" % (left[:12], right[:12])
        )
    return result.stdout.strip()


def is_shallow(repo):
    out = run_git(repo, ["rev-parse", "--is-shallow-repository"]).stdout.strip()
    return out == "true"


ESTIMATE_METHOD = (
    "per shape token estimate, priced by character class"
)


def estimate_tokens(text):
    """The per shape token estimate of one text, in whole tokens.

    The old rule counted characters and divided by four, and it
    mispriced whole shape families by multiples. CJK text carries
    about one real token per character and was priced at a quarter
    of one, base64 and hex text carry about seven real tokens per
    ten characters and were priced at two and a half, and a run of
    spaces carries almost no real tokens and was priced at full
    character rate. This estimate prices each character class at
    the rate that class carries in a real tokenizer, in thousandths
    of a token, and states its shape rates here so the number a
    budget spends can be read against them. A digit bearing run of
    characters is priced at 600 thousandths per character, at 800
    when it stands alone, and at 1500 in all when it runs to two
    characters, because a real tokenizer splits short hex and
    number pairs finer than long ones. A run of hex letters is
    priced at 700 per character. A plain letter run is priced at a
    base of 600 plus 120 per character and 200 more per character
    past eight, because a real tokenizer splits long runs finer
    than short words. A run of eight or more copies of one
    character is priced at 500 per character when the character
    is not a digit, because a real tokenizer merges repeats of
    a letter only a little on most letters, at about one token
    per two characters, while its best merging letters merge
    eight copies into one token. A repeated digit run is priced by the digit
    rule instead, at 600 per character, because a real tokenizer
    splits digit runs into groups of at most three digits before
    any merge step, so a digit run costs at least one token per
    three characters and no merge price can stand for it. A run
    carrying digit groups embedded in letter stretches is
    priced at one token per three digits in each group plus
    the letter rate on each stretch, the letter rate standing
    at the plain letter rate with a floor of a quarter token
    per letter, when the run carries at least eight letters
    in all, when no word in it is spelled with a capital
    after a small letter, and when every digit group stands
    in a letter stretch of at least four or at an edge of the
    run beside such a stretch, because a real tokenizer reads
    an embedded group at that rate between the letter tokens
    of a spelled run, while a run spelled with capitals
    inside its words keeps the digit rule below and a run of
    unspelled letters prices under whichever of these
    readings reaches it and stands on the named limit below
    wherever the tokenizer splits its letters one by one. A
    run whose every character is a hex character and which
    carries at least one letter and whose digit groups earn
    the embedded price prices at the greater of that price
    and the hex rate of 700 per character, because a hash
    fragment reads as hex pairs, while a hex run earning no
    embedded price keeps the isolated or digit price below,
    so an alternating run of the same characters keeps the
    price its pair splits earn. A run
    carrying an isolated digit, one digit standing apart from
    every other digit in its run, is priced at 750 per character
    with a floor of one token per digit it carries and one token
    per group of three characters in its letter stretches,
    because the
    pre-tokeniser splits digit groups from letter groups at every
    boundary and a run broken by isolated digits merges nowhere,
    as the measured identifier family carrying isolated digits
    shows at between two thirds and one token per character.
    A character outside ASCII is priced
    by its encoded length, one whole token at two bytes or fewer,
    1200 thousandths at three bytes and 2400 thousandths at four
    bytes, because a tokenizer works on the encoded bytes and the
    widest characters carry the most tokens. A newline is priced
    at one whole token, blank space at 20 per character with a
    short blank run carrying a tab priced at 300 in all, and any
    other ASCII mark at 800. On the
    shape families the audit measured, prose, code, CJK, base64,
    hex in both its forms, identifier heavy text, punctuation
    dense text and short lines, a fresh measurement with the cl100k tokenizer put the
    real count between 0.49 and 1.35 times this estimate, so
    on those families the estimate never underprices by a
    multiple and never overprices one by more than about
    twice. Nine families stand outside that band as named
    limits, and six of them underprice by a multiple at
    their worst measured shapes, the repeated mark or
    whitespace family at up to 50 times, the unspelled
    letter family at up to about 5.1 times, the digit
    group family at up to about 3.6 times, the space run
    word family at up to about 2.64 times, the byte level
    script family at up to about 2.5 times and the emoji
    joiner family at up to about 2.22 times. A run
    of unspelled letters, a keyboard walk or a run of rare
    letters standing alone or beside a digit group, prices
    under the letter or embedded or digit readings while a
    real tokenizer splits such letters one by one, so its real
    count can stand up to about 5.1 times the estimate, the
    worst measured shape standing space separated at that
    figure. A run of hex letters spelling an ordinary
    word carries no digits and prices at the hex rate while a
    real tokenizer reads the word whole, and a run of one
    repeated letter on a best merging letter prices at the
    repeated rate while a real tokenizer merges eight copies
    into one token, so the real count of either can stand
    down to about 0.24 times the estimate. A text built from
    one short hex string repeated prices every period at the
    hex rate while a real tokenizer merges a period whole
    once it repeats, so its real count can stand down to
    about 0.23 times the estimate, the worst measured shape
    a letter only period the tokenizer merges into one token
    per period, with the full digit and letter block repeated
    standing at about 0.446 times the estimate. A text built
    from one repeated mark or whitespace character prices
    at the mark or blank rate while a real tokenizer merges such
    runs far harder or splits them finer, so its real count
    can stand far outside the band in either direction, down
    to about 0.02 times the estimate on a repeated dash and
    up to about 3.1 times on a repeated tab. A run that
    mixes the blank characters stands further out still,
    space and tab alternating at up to 25 times the
    estimate, because a tokenizer merges neither kind into
    the other, and any run carrying a carriage return at
    up to 50 times, because a carriage return merges with
    nothing, so every character of such a run pays its own
    token while the run prices at a fiftieth of a token a
    character, and no blank run can stand past that
    figure, since no token carries less than one
    character. Word text whose
    words stand separated by runs of two or more spaces
    prices the words at the prose rate and the runs near the
    blank rate while a real tokenizer pays about a token a
    word beside its run, so its real count can stand up to
    about 2.64 times the estimate, the worst measured shapes
    standing at the shortest words, single letters separated
    by space runs at that figure and short common words just
    under it, while a run of spaces standing alone merges
    harder the longer it stands, reading about one half of
    the estimate at a few hundred characters and about 0.4
    times the estimate at a few thousand, inside the
    repeated mark or whitespace span above. A text built from digit groups
    standing separated by spaces prices each group under
    the digit readings and the spaces near the blank rate
    while a real tokenizer pays about a token for a group
    beside its spaces, so its real count can stand up to
    about 3.6 times the estimate, the worst measured shape
    standing at single digits separated by runs of two
    spaces, with single digits at one space at about 2.4
    times the estimate and two digit groups at about 1.9
    times, and a group of three digits at about 1.6 times
    at two spaces while it holds inside the band above at
    one space, because the tokenizer splits a digit group
    at three digits just as the digit readings price it.
    A run of one repeated underscore
    character prices at the repeated
    rate through the word run reading, while a real
    tokenizer merges such runs far harder, so its real
    count can stand down to about 0.031 times the estimate
    on a pure run, at about 0.14 times on lines of forty
    underscores, and at about 0.40 times on lines of eight
    underscores, the separator line shape of plain text
    documents standing as the ordinary carrier of the run.
    Ordinary prose in a script whose characters a real
    tokenizer carries at the byte level rather than as
    whole character tokens prices by the encoded length
    rule above, at one whole token for a two byte character
    and 1200 thousandths for a three byte character, while
    the tokenizer runs near one token per byte on such
    scripts, so its real count can stand up to about 2.5
    times the estimate. The worst measured shapes stand
    at that figure, in Ethiopic and in Cherokee and in
    Mongolian and in Yi syllables, with Canadian
    Aboriginal syllabics between about 2.36 and that
    figure across the words measured, Armenian at about
    2.0 times, Georgian and Myanmar and Sinhala and Lao
    and halfwidth kana at about 1.67 times, Tibetan
    between about 1.72 and 1.79 times, and keycap
    presentation sequences at about 1.56 times as a
    narrower carrier of the same mechanism. Chinese text
    and Korean text hold inside the band above, because
    the tokenizer carries whole character tokens for
    them, so the family is exactly the scripts no whole
    character token carries, and translated documents
    and localisation files and comments written in those
    scripts stand as its ordinary carriers. A text built
    from emoji signs joined by the zero width joiner
    character prices each sign by the encoded length
    rule above while a real tokenizer pays for the
    joined signs and the joiners apart, so its real
    count can stand up to about 2.22 times the estimate.
    The worst measured shapes stand at bare joins of two
    three byte signs a real tokenizer carries at the
    byte level, a medical symbol joined to a scales
    symbol or a gear symbol or to itself, at that
    figure, and the whole driven population of such
    signs paired each with itself, eighteen hundred
    signs and more across the symbol ranges, stands at
    that same figure, because a sign its real cost
    cannot pass its byte count while the joiner pays
    two tokens against its three byte price, so no join
    of single signs stands past the pair figure and
    longer chains decline from about 2.17 times toward
    about 2.08 times as they lengthen. Mixed pairs of a
    three byte sign with a two token sign stand at
    about 1.94 times, selector carrying joins at about
    1.88 times or under, and the profession sequences
    carrying the variation selector at about 1.5 times,
    and chat exports and fixture data and reaction text
    stand as the ordinary carriers of the family.
    It is still an estimate and not a tokenizer, and every surface
    that names a budget names this method beside it.
    """
    total = 0
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char == "\n":
            total += 1000
            index += 1
            continue
        if char in " \t\r":
            end = index
            while end < length and text[end] in " \t\r":
                end += 1
            run = text[index:end]
            cost = 20 * len(run)
            if "\t" in run and len(run) <= 8:
                cost = max(cost, 300)
            total += cost
            index = end
            continue
        if ord(char) >= 128:
            encoded = len(char.encode("utf-8", "surrogateescape"))
            total += {1: 1000, 2: 1000, 3: 1200, 4: 2400}.get(
                encoded, 2400
            )
            index += 1
            continue
        if char.isalnum() or char == "_":
            end = index
            while end < length:
                nxt = text[end]
                if not (nxt.isalnum() or nxt == "_") or ord(nxt) >= 128:
                    break
                end += 1
            run = text[index:end]
            size = len(run)
            if len(set(run)) == 1 and size >= 8:
                # A run of one repeated digit is priced by the
                # digit rule below and never reaches this branch,
                # because a real tokenizer splits a digit run into
                # groups of at most three digits before any merge
                # step, so each group costs at least one token and
                # a digit run costs at least one token per three
                # characters. A repeated non digit character prices
                # at half a token per character, because a real
                # tokenizer merges a repeated letter at about one
                # token per two characters on most letters, while
                # its best merging letters merge eight copies into
                # one token and stand on the named limit below the
                # band, and the half token price stands inside the
                # measured band on every other letter.
                if run[0].isdigit():
                    total += 600 * size
                else:
                    total += 500 * size
            elif any(item.isdigit() for item in run):
                digit_count = sum(1 for item in run if item.isdigit())
                # A digit group standing in a letter stretch of
                # at least four, or at an edge of the run beside
                # such a stretch, is an embedded group, the base64
                # and version suffix shape, when the run carries
                # at least eight letters in all and no word in it
                # is spelled with a capital after a small letter.
                # A real tokenizer reads one
                # such group at one token per three digits and
                # reads the letter stretches around it as letter
                # text, so a run whose digit groups are all
                # embedded prices at that group rate plus the
                # letter rate on each stretch, and never reaches
                # the isolated or flat digit prices below. A run
                # whose words are spelled with capitals inside
                # them keeps the digit rule below, because its
                # letter stretches are not read as plain words,
                # and a run of unspelled letters keeps it on the
                # named limit the docstring above states.
                digit_groups = []
                group_start = None
                for offset, item in enumerate(run):
                    if item.isdigit():
                        if group_start is None:
                            group_start = offset
                    elif group_start is not None:
                        digit_groups.append((group_start, offset))
                        group_start = None
                if group_start is not None:
                    digit_groups.append((group_start, size))
                # A run whose every character is a hex character
                # and carries at least one letter carries a hex
                # price beside its other prices, because a mixed
                # run like deadbeef1234 is a hash fragment and the
                # tokenizer reads its letters as hex pairs. The
                # run whose digit groups earn the embedded price
                # prices at the greater of that price and the hex
                # rate, so a hash fragment keeps the hex price,
                # while a run earning no embedded price keeps the
                # isolated or digit price below, so an alternating
                # run the tokenizer splits pair by pair keeps its
                # alternating price.
                embedded_cost = None
                hex_cost = None
                if all(
                    item in "0123456789abcdefABCDEF" for item in run
                ) and any(item.isalpha() for item in run):
                    hex_cost = 700 * size
                if digit_groups and (
                    size - digit_count >= 8
                    and not any(
                        item.isupper()
                        for offset, item in enumerate(run)
                        if not item.isdigit()
                        and offset
                        and run[offset - 1].islower()
                    )
                ):
                    embedded = True
                    for spot, (gs, ge) in enumerate(digit_groups):
                        before = gs - (
                            digit_groups[spot - 1][1] if spot else 0
                        )
                        after = (
                            digit_groups[spot + 1][0]
                            if spot + 1 < len(digit_groups)
                            else size
                        ) - ge
                        if before == 0 and after == 0:
                            embedded = False
                            break
                        if not (
                            (before >= 4 or before == 0)
                            and (after >= 4 or after == 0)
                        ):
                            embedded = False
                            break
                    if embedded:
                        embedded_cost = sum(
                            1000 * -(-(ge - gs) // 3)
                            for gs, ge in digit_groups
                        )
                        stretch_start = 0
                        for gs, ge in digit_groups + [(size, size)]:
                            stretch = gs - stretch_start
                            if stretch:
                                embedded_cost += max(
                                    600 + 120 * stretch
                                    + 200 * max(0, stretch - 8),
                                    250 * stretch,
                                )
                            stretch_start = ge
                if hex_cost is not None and embedded_cost is not None:
                    embedded_cost = max(embedded_cost, hex_cost)
                # An isolated digit is a digit the scan below
                # counts as standing apart. An interior digit
                # counts with exactly one non digit on each side
                # of it, the alternating pair shape, or with at
                # least two non digits on each side of it. An
                # edge digit counts with at least two non digits
                # on its inner side, in a run of three characters
                # or fewer or with at least two non digits on
                # its outer side as well. The first digit of a
                # lone digit pair standing inside a letter
                # stretch of at least four letters on each side
                # counts as well. A run whose every digit group
                # stands embedded was priced by the branch
                # above, which takes precedence over this price.
                # A run carrying even one isolated digit never
                # merges around it, because the pre-tokeniser
                # splits digit groups from letter groups at
                # every boundary, and the measured identifier
                # family carrying isolated digits stands between
                # two thirds and one whole token per character,
                # so the run prices at 750 per character with a
                # floor of one token per digit plus one token
                # per group of at least three characters standing
                # in a letter stretch of at least three. Sparser
                # shapes with no isolated digit keep the digit
                # rule below, whose shapes the audit band
                # measured inside its bounds.
                digit_positions = [
                    offset for offset, item in enumerate(run)
                    if item.isdigit()
                ]
                isolated = 0
                for spot, offset in enumerate(digit_positions):
                    prev_gap = (
                        offset if spot == 0
                        else offset - digit_positions[spot - 1] - 1
                    )
                    next_gap = (
                        size - offset - 1
                        if spot == len(digit_positions) - 1
                        else digit_positions[spot + 1] - offset - 1
                    )
                    inner = spot not in (0, len(digit_positions) - 1)
                    if inner and prev_gap == 1 and next_gap == 1:
                        # An interior digit with exactly one
                        # non digit on each side repeats as a
                        # period two digit and letter pair across
                        # the whole run, the alternating shape
                        # the measured family prices at one token
                        # per character.
                        isolated += 1
                    elif prev_gap >= 2 and next_gap >= 2:
                        isolated += 1
                    elif spot == 0 and next_gap >= 2 and (
                        size <= 3 or prev_gap >= 2
                    ):
                        isolated += 1
                    elif (
                        spot == len(digit_positions) - 1
                        and prev_gap >= 2
                        and (size <= 3 or next_gap >= 2)
                    ):
                        isolated += 1
                    elif (
                        spot == 0
                        and digit_count == 2
                        and next_gap == 0
                        and prev_gap >= 4
                        and size - digit_positions[-1] - 1 >= 4
                    ):
                        # A lone digit pair standing inside a
                        # long letter stretch, with at least
                        # four letters on each side of it, stands
                        # apart in the same way, the version
                        # suffix and infix shape.
                        isolated += 1
                if embedded_cost is not None:
                    total += embedded_cost
                elif isolated:
                    group_floor = 0
                    run_start = 0
                    for offset in digit_positions + [size]:
                        if offset - run_start >= 3:
                            group_floor += -(-(offset - run_start) // 3)
                        run_start = offset + 1
                    total += max(
                        750 * size,
                        1000 * (digit_count + group_floor),
                    )
                elif size == 1:
                    total += 800
                elif size == 2:
                    total += 1500
                else:
                    total += 600 * size
            elif size >= 2 and all(
                item in "abcdefABCDEF" for item in run
            ):
                total += 700 * size
            else:
                total += 600 + 120 * size + 200 * max(0, size - 8)
            index = end
            continue
        total += 800
        index += 1
    return total // 1000


PRIOR_PRS_HEADING = "### Prior pull requests touching these files"

PRIOR_PRS_CAVEAT = (
    "This passage was gathered live when this packet was "
    "built and stands as the extractor recorded it, and "
    "the packet checker does not recount it."
)


def prior_prs_passage(text):
    """The prior pull requests passage of a history tier text.

    The passage is the one part of the tier whose words come from
    the live GitHub state of the environment that built the
    packet, so the extractor records it in the manifest and the
    packet check settles a dropped history tier against that
    record instead of against the checking environment. The
    passage runs from its heading to the cap notes block that
    follows it, or to the end of the tier when no cap notes stand.
    """
    start = text.find(PRIOR_PRS_HEADING)
    if start == -1:
        return None
    end = text.find("\n### Cap notes", start)
    if end == -1:
        return text[start:]
    return text[start:end]


def settled_history_text(text, passage):
    """A rebuilt history tier with its passage settled from a record.

    The rebuilt tier is measured with the recorded passage standing
    where the rebuild put its own live passage, so the measure
    cannot move with the checking environment its GitHub state.
    """
    if passage is None:
        return text
    start = text.find(PRIOR_PRS_HEADING)
    if start == -1:
        return text
    end = text.find("\n### Cap notes", start)
    if end == -1:
        return text[:start] + passage
    return text[:start] + passage + text[end:]


def cap_text(text, limit, label, mark=True):
    if len(text) <= limit:
        return text, False
    if not mark:
        # The cap is stated once, in the cap notes block of the
        # tier that owns the text, so the text itself carries no
        # second wording of the same event inside its fence.
        return text[:limit], True
    return text[:limit] + "\n[recognitio] %s capped at %d characters.\n" % (label, limit), True


def render_notes(notes):
    """The cap notes of one tier, grouped under one labelled block.

    Every note carries the one wording, and a note the tier
    recorded more than once stands once in the packet. The
    manifest keeps the recorded list as it stands.
    """
    lines = []
    seen = []
    for note in notes:
        if note not in seen:
            seen.append(note)
    if not seen:
        return lines
    lines.append("### Cap notes")
    lines.append("")
    for note in seen:
        lines.append("Cap note: %s." % note)
        lines.append("")
    return lines


GIT_VERSION_FLOOR = (2, 41, 0)


def git_version(repo):
    """The version of the git this run would spend, or None.

    The reading is the version print of the git on the path,
    taken in its bare form with the check off, because the
    version is a property of the executable and not of any
    repository, and the bare form is the one every git
    answers. The reading takes its number from the version
    line of the print, the line that opens with the words
    git version, and from no other line, because a print
    can carry other numbers on other lines and only the
    version line names the version of the executable. It
    returns the version as a tuple of numbers beside the
    spelling the version line carried, so a refusal can
    name the version in the words git itself used. A git
    that answers with a failing exit, or whose print
    carries no version line, or whose version line carries
    no dotted version in the shape every git release
    prints, returns None, and the refusal at the input door
    prices that shape itself rather than letting it surface
    one step later as another program's words. A machine with no git
    on its path at all keeps the runner own could not run
    refusal, which already names that cause in the tool voice.
    """
    proc = run_argv(["git", "--version"], None, False, "git --version")
    if proc.returncode != 0:
        return None
    for line in proc.stdout.splitlines():
        if not line.startswith("git version"):
            continue
        match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", line)
        if match is None:
            return None
        version = tuple(
            int(part) if part is not None else 0
            for part in match.groups()
        )
        return version, match.group(0)
    return None


def refuse_old_git(repo):
    """Refuse a git older than the floor the readings rest on.

    Every diff reading the packet is built from passes the
    global option --attr-source, which arrived in git 2.41,
    so a git older than that floor dies at the first diff
    reading with its own unknown option text and no word of
    this tool naming the cause. The refusal stands at the
    input door, before any reading runs, and names the
    version found, the floor, and the remedy. A git whose
    version cannot be read at all stands refused on the
    ground stated for that shape, because a run that cannot
    prove its git carries the option would hand the user the
    same raw failure one step later, and this tool refuses
    what it cannot ground.
    """
    reading = git_version(repo)
    if reading is None:
        raise GitError(
            "the version of the git on this machine could not "
            "be read, and the extractor needs git 2.41 or "
            "newer, because its diff readings read attributes "
            "from the head tree through an option that arrived "
            "in git 2.41. Check that git --version answers "
            "with its version, then run again"
        )
    version, spelling = reading
    if version < GIT_VERSION_FLOOR:
        raise GitError(
            "the git on this machine is version %s, and the "
            "extractor needs git 2.41 or newer, because its "
            "diff readings read attributes from the head tree "
            "through an option that arrived in git 2.41. "
            "Upgrade git to 2.41 or newer, then run again"
            % spelling
        )


def refuse_shallow(repo):
    if is_shallow(repo):
        raise GitError(
            "the local clone is shallow, so its history is truncated and no "
            "packet built from it can be trusted. Fetch the full history "
            "first, for example with git fetch --unshallow, then run again"
        )


def _refuse_info_file(repo, name, mechanism, remedy):
    """Refuse a clone carrying one effective info directory file.

    The grafts refusal and the info attributes refusal share this
    one skeleton, because both refuse a file git reads from the
    clone info directory under its own rules and neither reading
    can be confined by a pin this run carries. The walk resolves
    the common directory through the shared helper, stats the
    path, refuses a named pipe in the caller's words, and raises
    on any effective line in the caller's words. A path that does
    not stand, or whose stat fails, returns in silence, and any
    other path that is not a regular file draws the same silent
    treatment, because a directory standing at one of these paths
    reads the same way in git as well.
    """
    common_path = common_dir_path(repo)
    if common_path is None:
        return
    target = common_path / "info" / name
    # Two tests stand before the read. A named pipe at this
    # path refuses the run outright, because git reads the
    # same path as its own file and opening a pipe would block
    # the git calls themselves, so no silent treatment can
    # save the run here. Any other path that is not a regular
    # file draws the same silent treatment the unreadable
    # path below has always drawn.
    try:
        target_mode = os.stat(target).st_mode
    except OSError:
        return
    if stat.S_ISFIFO(target_mode):
        raise GitError(
            "the clone carries a named pipe at %s and git "
            "reads that path as its %s, so the git calls this "
            "run makes would block on opening it. Remove the "
            "pipe, then run again" % (target, mechanism)
        )
    if not target.is_file():
        return
    try:
        text = target.read_text(
            encoding="utf-8", errors="surrogateescape"
        )
    except OSError:
        return
    effective = [
        line for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if effective:
        raise GitError(remedy % target)


def refuse_grafts(repo):
    """Refuse a clone carrying an effective graft.

    A graft rewrites the parentage git reports for a commit, so
    a packet built in a clone carrying one certifies the grafted
    change under the name of the real commit, and the recount
    reads through the same graft and agrees with it. Replace
    objects are refused for the same reason at every invocation,
    and the attributes file in the same info directory is refused
    beside this one. A grafts file holding only comments and
    blank lines grafts nothing and does not refuse the run. A
    graft handed in through the caller environment never reaches
    a child, because the graft file variable stands in the scrub
    list, so the file this refusal reads is the clone's own.
    """
    _refuse_info_file(
        repo,
        "grafts",
        "grafts file",
        "the clone carries grafts in %s and a graft rewrites "
        "the parentage of the history the packet certifies "
        "while the packet keeps the real head name, so no "
        "packet built in this clone can certify the change of "
        "the commit it names. Empty or remove that file, "
        "then run again",
    )


def refuse_info_attributes(repo):
    """Refuse a clone whose info attributes would reshape the packet.

    Git gives the attributes file inside the clone git directory
    the highest precedence of any attribute source, above the
    attributes of the tree under review itself, and no command
    line pin, configuration pin or environment scrub on this git
    can confine or disable that reading. A clone carrying an
    effective line in that file would hand the packet markings
    the reviewed tree never made while the packet credits the
    tree, so the run refuses in its own words instead. A file
    holding only comments and blank lines assigns nothing and
    does not refuse the run.
    """
    _refuse_info_file(
        repo,
        "attributes",
        "clone attributes file",
        "the clone carries attributes in %s and those attributes "
        "sit outside the reviewed tree while git reads them ahead "
        "of the tree attributes themselves, so no packet built in "
        "this clone can credit its markings to the tree under "
        "review. Empty or remove that file, then run again",
    )


def resolve_pr(repo, args, since_sha):
    view = run_cmd(
        repo,
        [
            "gh", "pr", "view", str(args.pr),
            "--json",
            "baseRefOid,headRefOid,title,body,state",
        ],
    )
    try:
        data = json.loads(view.stdout)
    except json.JSONDecodeError as exc:
        raise GitError("gh pr view returned unparseable JSON: %s" % exc)
    if not isinstance(data, dict):
        raise GitError(
            "gh pr view returned JSON that is not an object, so pull "
            "request %d cannot be resolved from it" % args.pr
        )
    resolved_refs = {}
    for key, target in (("baseRefOid", "base"), ("headRefOid", "head")):
        oid = data.get(key)
        if not oid:
            raise GitError(
                "gh did not return a %s for pull request %d" % (key, args.pr)
            )
        probe = run_git(repo, ["cat-file", "-e", oid + "^{commit}"], check=False)
        if probe.returncode != 0:
            raise GitError(
                "the %s %s of pull request %d is not in the local clone. "
                "Fetch it first, for example with gh pr checkout %d or git "
                "fetch, then run again" % (target, oid, args.pr, args.pr)
            )
        resolved_refs[target] = rev_parse(repo, oid)
    base = resolved_refs["base"]
    head = resolved_refs["head"]
    body = data.get("body") or ""
    pr_info = {
        "number": args.pr,
        "title": data.get("title") or "",
        "body": body,
        "spec_references": find_spec_references(body),
        # The state of the pull request under review, recorded
        # with the moment this fetch read it. The state is a
        # snapshot from this fetch and is never presented as a
        # live claim, and a record that carries no state names
        # it unknown rather than inventing one.
        "state": str(data.get("state") or "unknown").lower(),
        "state_as_of": datetime.now(timezone.utc).isoformat(),
    }
    return {
        "mode": "pr",
        "label": "pull request %d" % args.pr,
        "base": base,
        "head": head,
        "merge_base": merge_base(repo, base, head),
        "since": since_sha,
        "pr": pr_info,
    }


def find_all_spec_references(body):
    """Every link and issue reference a PR body carries, uncapped."""
    refs = []
    for match in URL_RE.finditer(body):
        ref = match.group(0).rstrip(".,;")
        if ref not in refs:
            refs.append(ref)
    for match in ISSUE_REF_RE.finditer(body):
        ref = "#" + match.group(1)
        if ref not in refs:
            refs.append(ref)
    return refs


def find_spec_references(body):
    """Collect the links and issue references a PR body carries.

    The list the manifest records is capped at
    MAX_SPEC_REFERENCES. The triage tier counts the uncapped
    list beside it, so a body carrying more references than
    the cap states the total it was cut from instead of
    letting the cap pass in silence.
    """
    return find_all_spec_references(body)[:MAX_SPEC_REFERENCES]


def resolve_range(repo, args, since_sha):
    spec = args.range
    if "..." in spec:
        left, right = spec.split("...", 1)
    elif ".." in spec:
        left, right = spec.split("..", 1)
    else:
        raise GitError("range must look like A..B or A...B, got %r" % spec)
    if not left or not right:
        raise GitError("range must name both ends, got %r" % spec)
    base = rev_parse_input(repo, left)
    head = rev_parse_input(repo, right)
    return {
        "mode": "range",
        "label": "range %s" % spec,
        "base": base,
        "head": head,
        "merge_base": merge_base(repo, base, head),
        "since": since_sha,
        "pr": None,
    }


def resolve_commit(repo, args, since_sha):
    head = rev_parse_input(repo, args.commit)
    parent = run_git(repo, ["rev-parse", "--verify", head + "^"], check=False)
    if parent.returncode == 0:
        base = parent.stdout.strip()
        return {
            "mode": "commit",
            "label": "commit %s" % head[:12],
            "base": base,
            "head": head,
            "merge_base": base,
            "since": since_sha,
            "pr": None,
        }
    # A root commit has no parent and no merge base. The diff runs
    # against the empty tree, and the manifest records the merge base
    # as absent rather than mislabelling a tree as a commit.
    return {
        "mode": "commit",
        "label": "commit %s" % head[:12],
        "base": None,
        "head": head,
        "merge_base": None,
        "since": since_sha,
        "pr": None,
    }


def resolve_inputs(repo, args):
    """Return a dict with mode, refs, merge base, label, since and pr."""
    refuse_old_git(repo)
    refuse_shallow(repo)
    refuse_grafts(repo)
    refuse_info_attributes(repo)
    since_sha = rev_parse_input(repo, args.since) if args.since else None
    if args.pr is not None:
        return resolve_pr(repo, args, since_sha)
    if args.range:
        return resolve_range(repo, args, since_sha)
    if args.commit:
        return resolve_commit(repo, args, since_sha)
    raise GitError("one of --pr, --range, or --commit is required")


def parse_name_status_z(text):
    """Parse NUL delimited name-status output into file entries."""
    fields = text.split("\0")
    while fields and fields[-1] == "":
        fields.pop()
    files = []
    index = 0
    while index < len(fields):
        code = fields[index]
        index += 1
        letter = code[:1]
        entry = {
            "status_code": code,
            "status": STATUS_NAMES.get(letter, "unknown"),
            "old_path": None,
            "path": None,
        }
        if letter in ("R", "C"):
            entry["old_path"] = fields[index]
            entry["path"] = fields[index + 1]
            index += 2
        else:
            entry["path"] = fields[index]
            index += 1
        files.append(entry)
    return files


def parse_numstat_z(text):
    """Parse NUL delimited numstat output.

    Returns a mapping of path to (additions, deletions) plus the set of
    paths git reported with the binary marker instead of line counts.
    """
    fields = text.split("\0")
    while fields and fields[-1] == "":
        fields.pop()
    stats = {}
    binary_paths = set()
    index = 0
    # The path field runs to the end of the NUL delimited record
    # and it may itself carry a newline, so the pattern must match
    # across lines and anchor at the true end of the record. A
    # pattern that stops at a newline truncates the record and
    # reads a crafted name at zero counts.
    record_re = re.compile(r"^([^\t]+)\t([^\t]+)\t([\s\S]*)\Z")
    while index < len(fields):
        match = record_re.match(fields[index])
        index += 1
        if not match:
            continue
        adds_raw, dels_raw, path_field = match.groups()
        if path_field == "":
            # A rename carries an empty path field, then the old and
            # new paths as their own NUL terminated fields.
            index += 1  # the old path
            path = fields[index]
            index += 1
        else:
            path = path_field
        if adds_raw == "-" or dels_raw == "-":
            stats[path] = (0, 0)
            binary_paths.add(path)
        else:
            stats[path] = (int(adds_raw), int(dels_raw))
    return stats, binary_paths


def split_diff(text):
    """Split a full diff into its emitted sections, in emission order.

    One file entry can own more than one section. A typechange is
    emitted as two sections under one header, the old form deleted
    and the new form created, so a section list is not a file list
    and no caller may pair the two by position. Grouping by header
    identity, in group_diff_chunks below, is how sections are
    reunited with the entry that owns them. No path is ever parsed
    out of a diff header, which keeps paths containing spaces or
    the text b/ intact.
    """
    chunks = []
    current = None
    for line in text.splitlines(keepends=True):
        if line.startswith("diff --git "):
            if current is not None:
                chunks.append("".join(current))
            current = [line]
        elif current is not None:
            current.append(line)
    if current is not None:
        chunks.append("".join(current))
    return chunks


def group_diff_chunks(chunks):
    """Group emitted diff sections by header identity.

    Consecutive sections that carry the exact same header line are
    the two halves of one typechange entry, the deletion of the old
    form and the creation of the new form under the same path. They
    merge, in emission order, into the one chunk that entry owns.
    Every other entry emits exactly one section, so grouping leaves
    it untouched. The header line is compared whole and never
    parsed, so a path carrying spaces, quotes or the text b/ groups
    exactly as safely as a plain path.
    """
    grouped = []
    headers = []
    for chunk in chunks:
        header = chunk.split("\n", 1)[0] if chunk else ""
        if grouped and header and headers[-1] == header:
            grouped[-1] += chunk
        else:
            grouped.append(chunk)
            headers.append(header)
    return grouped


def pair_diff_chunks(files, raw_chunks):
    """Pair diff chunks with file entries by identity, never position.

    The grouped chunks stand in the same order as the name status
    entries, and grouping has already reunited the two sections a
    typechange emits, so the pairing is one grouped chunk per entry
    in that shared order, each chunk carrying the header of the file
    it is paired with. A count that still disagrees after grouping
    means the diff and the name status output describe different
    changes, and the run fails closed instead of handing any file
    a neighbouring file's diff body.
    """
    grouped = group_diff_chunks(raw_chunks)
    if len(grouped) != len(files):
        raise GitError(
            "the diff holds %d file chunks against %d name status "
            "entries, so no chunk can be paired with its file by "
            "identity and no packet can be built from it"
            % (len(grouped), len(files))
        )
    return {
        entry["path"]: grouped[position]
        for position, entry in enumerate(files)
    }


def count_hunks(chunk):
    return sum(1 for line in chunk.splitlines() if line.startswith("@@ "))


def count_chunk_lines(chunk):
    """Count added and deleted lines in a zero context diff chunk.

    The chunk is parsed structurally. Lines count only inside a hunk,
    so the +++ and --- file headers, which stand before the first hunk
    header, are never mistaken for content, and a content line whose
    own text begins with ++ or --, a SQL comment or a TOML delimiter,
    counts as the content it is.
    """
    adds = 0
    dels = 0
    in_hunks = False
    for line in chunk.splitlines():
        if line.startswith("diff --git "):
            # A merged typechange chunk holds two sections. The
            # second section opens a fresh file header, so the
            # hunk state resets here or its --- and +++ header
            # lines would count as content lines of the first
            # section.
            in_hunks = False
            continue
        if line.startswith("@@ "):
            in_hunks = True
            continue
        if not in_hunks:
            continue
        if line.startswith("+"):
            adds += 1
        elif line.startswith("-"):
            dels += 1
    return adds, dels


def changed_ranges(chunk):
    """New side line ranges touched by a zero context diff chunk."""
    ranges = []
    for line in chunk.splitlines():
        match = HUNK_RE.match(line)
        if match:
            start = int(match.group(3))
            count = int(match.group(4)) if match.group(4) else 1
            if count > 0:
                ranges.append((start, start + count - 1))
    return ranges


def old_side_ranges(chunk):
    """Old side line ranges touched by a zero context diff chunk."""
    ranges = []
    for line in chunk.splitlines():
        match = HUNK_RE.match(line)
        if match:
            start = int(match.group(1))
            count = int(match.group(2)) if match.group(2) else 1
            ranges.append((start, count))
    return ranges


def extract_function_names(chunk, path=None):
    state = {"quote": None, "block": None}
    names = []
    for line in chunk.splitlines():
        if line.startswith("@@"):
            probe = line.split("@@", 2)[-1].strip()
        elif line[:1] in ("+", "-", " "):
            # Changed lines and context lines both count. With whole
            # function context the enclosing definition usually arrives
            # as a context line, and a function that starts on line 1 of
            # its file produces no hunk header context at all.
            probe = line[1:].strip()
        else:
            continue
        if not line.startswith("@@"):
            probe = _mask_spans_for_names(probe, path, state)
        probe = _DEFINITION_PREFIX_RE.sub("", probe, count=1)
        for pattern in FUNC_PATTERNS:
            match = pattern.match(probe)
            if match:
                name = match.group(1)
                if name not in names:
                    names.append(name)
        match = CLASS_PATTERN.match(probe)
        if match:
            name = match.group(1)
            if name not in names:
                names.append(name)
    return names

# The span state one mask walk stands in rides in a small
# mapping the caller hands down, holding the closing delimiter
# of the string the walk stands inside, or None outside any
# string, and the closing delimiter of the block comment the
# walk stands inside, or None outside any comment. The name
# gathering creates one mapping per chunk and hands it to
# every line of that chunk in order, so a span that
# legitimately crosses lines masks every line it spans. A
# reader of single lines creates one mapping per line, so no
# state crosses between the lines it judges.


def _mask_spans_for_names(text, path, state=None):
    """Blank string and comment spans of one line for the name reading.

    The name gathering reads changed lines textually, so a
    definition shaped line standing inside a string literal or
    a comment was gathered as a changed function and ordinary
    assignments were then credited as its call sites. This mask
    runs over the stripped line the gathering reads and blanks
    the characters inside the spans it holds, so the definition
    patterns read only the code of the line. The quote
    characters of a string span stand, so a definition whose
    argument list carries a string keeps its opening.

    Which spans stand blanked turns on the family the file
    suffix names. The hash comment family, the Python and Ruby
    and shell suffixes, blanks its string spans and its hash
    comments, and carries no block comment form. Every other
    suffix takes the C comment rules and blanks its string
    spans, its line comments and its block comments. A Lua
    file blanks its string spans, its line comments and its
    long comments in the plain bracketed form, and its long
    strings in the same form. A block comment that opens mid
    line blanks from its opening, and a span the walk stands
    inside when the line opens blanks until its close. Three
    shapes stand outside the mask and are read as written. A
    block comment nested inside another closes at the first
    close the walk meets, so a definition shaped line standing
    between an inner close and an outer one is read as code.
    The levelled Lua bracket forms and the Ruby block comment
    form stand outside it. The interpolation expression of a
    template literal is read as string, never as code.

    The gathering hands the mask the lines of one chunk in
    order under one state mapping it creates for the chunk,
    and the span state the walk stands in rides in that
    mapping between the calls. Only the forms that
    legitimately span lines carry that state, the triple
    quoted strings, the template literals, the long Lua forms
    and the block comments, so a definition shaped line
    standing inside one of them is never read as code. A
    single or double quote that never closes on its line
    carries nothing and masks nothing. The mask stands down
    for that line alone and leaves it read as written, rather
    than masking the lines after it on a guess the quote
    opened a string at all, which a lifetime apostrophe and an
    apostrophe in prose both defeat. A call made with no
    state mapping starts outside any span and carries nothing
    past the line it reads.
    """
    suffix = Path(path).suffix.lower() if path else ""
    hash_comments = suffix in (".py", ".sh", ".bash", ".zsh", ".rb")
    lua = suffix == ".lua"
    if state is None:
        state = {"quote": None, "block": None}
    state.setdefault("quote", None)
    state.setdefault("block", None)
    stood_inside = (
        state["quote"] is not None or state["block"] is not None
    )
    out = []
    index = 0
    size = len(text)
    if state["block"] is not None:
        # The line opens inside a block comment an earlier line
        # of the chunk opened. Its characters stand blanked
        # until the comment closes on this line or the line
        # ends inside it.
        closer = state["block"]
        found = text.find(closer)
        if found < 0:
            return " " * size
        out.append(" " * (found + len(closer)))
        index = found + len(closer)
        state["block"] = None
    elif state["quote"] is not None:
        # The line opens inside a string an earlier line of
        # the chunk opened, one of the forms that legitimately
        # span lines. Its characters stand blanked until the
        # string closes on this line or the line ends inside
        # it. A Lua long form carries no escapes, so its close
        # is read plain, and a quoted form skips an escaped
        # character without reading it as a close.
        closer = state["quote"]
        closed = False
        while index < size:
            if (
                closer != "]]"
                and text[index] == "\\"
                and index + 1 < size
            ):
                out.append("  ")
                index += 2
                continue
            if text.startswith(closer, index):
                out.append(closer)
                index += len(closer)
                state["quote"] = None
                closed = True
                break
            out.append(" ")
            index += 1
        if not closed:
            return "".join(out)
    while index < size:
        char = text[index]
        if hash_comments and char == "#":
            out.append(" " * (size - index))
            index = size
            break
        if lua and char == "-" and text.startswith("--", index):
            if text.startswith("--[[", index):
                end = text.find("]]", index + 4)
                if end < 0:
                    out.append(" " * (size - index))
                    state["block"] = "]]"
                    return "".join(out)
                out.append(" " * (end + 2 - index))
                index = end + 2
                continue
            out.append(" " * (size - index))
            index = size
            break
        if not hash_comments and not lua and char == "/":
            if index + 1 < size and text[index + 1] == "/":
                out.append(" " * (size - index))
                index = size
                break
            if index + 1 < size and text[index + 1] == "*":
                end = text.find("*/", index + 2)
                if end < 0:
                    out.append(" " * (size - index))
                    state["block"] = "*/"
                    return "".join(out)
                out.append(" " * (end + 2 - index))
                index = end + 2
                continue
        if lua and char == "[" and text.startswith("[[", index):
            end = text.find("]]", index + 2)
            if end < 0:
                out.append(" " * (size - index))
                state["quote"] = "]]"
                return "".join(out)
            out.append(" " * (end + 2 - index))
            index = end + 2
            continue
        if char in ("'", '"', "`"):
            run = 1
            while index + run < size and text[index + run] == char:
                run += 1
            if run >= 3:
                # A triple quoted string opens here and its
                # close is a run of the same three characters,
                # on this line or on a later line of the chunk.
                closer = char * 3
                out.append(closer)
                scan = text.find(closer, index + 3)
                if scan >= 0:
                    out.append(" " * (scan - (index + 3)))
                    out.append(closer)
                    index = scan + 3
                    continue
                out.append(" " * (size - (index + 3)))
                state["quote"] = closer
                return "".join(out)
            out.append(char)
            index += 1
            span_closed = False
            while index < size:
                inner = text[index]
                if inner == "\\" and index + 1 < size:
                    out.append("  ")
                    index += 2
                    continue
                if inner == char:
                    out.append(inner)
                    index += 1
                    span_closed = True
                    break
                out.append(" ")
                index += 1
            if span_closed:
                continue
            if char == "`":
                # A template literal spans lines in the shape
                # of a triple quoted string, so the state
                # carries into the next line of the chunk.
                state["quote"] = "`"
                return "".join(out)
            if stood_inside:
                # The line opened inside a span that closed on
                # it, so the stand down cannot hand the line
                # back as written. The tail the unclosed quote
                # swallowed stands blanked and no state carries.
                return "".join(out)
            # A single or double quote that never closes on
            # its line stands down for that line alone. The
            # line is read as written and the state stands
            # clear, so the lines after it read on their own.
            state["quote"] = None
            state["block"] = None
            return text
        out.append(char)
        index += 1
    state["quote"] = None
    state["block"] = None
    return "".join(out)


def companion_stems(entry):
    """Search stems for one source entry, each in both Unicode forms.

    A changed module whose file name stands in the tree in one
    normalisation form is mentioned in test files and callers in
    the other form as routinely as in its own, because the tools
    that write file names and the tools that write file contents
    do not all write the same form. The tier therefore searches
    every stem in both its composed and its decomposed spelling,
    and credits a hit under either spelling to the stem it names.
    """
    stems = [Path(entry["path"]).stem]
    if entry.get("old_path") and entry.get("status") == "renamed":
        stems.append(Path(entry["old_path"]).stem)
    forms = []
    for stem in stems:
        for form in (
            unicodedata.normalize("NFC", stem),
            unicodedata.normalize("NFD", stem),
        ):
            if form not in forms:
                forms.append(form)
    return forms


def own_spelling_stems(entry, head_paths):
    """The spellings under which one entry's stem is gathered.

    The own spelling always stands. The other normalisation
    spelling stands beside it only while no other file at the
    head carries that spelling as its own stem, because when
    two real files carry the two spellings of one name, a
    mention under the other spelling names the other file, and
    crediting it to this entry would present a test of one
    module as evidence about another that merely renders the
    same.
    """
    forms = companion_stems(entry)
    if len(forms) < 2:
        return forms
    own = unicodedata.normalize("NFC", Path(entry["path"]).stem)
    others = {
        unicodedata.normalize("NFC", Path(path).stem)
        for path in head_paths
        if path != entry["path"]
    }
    if own in others:
        return [Path(entry["path"]).stem]
    return forms


def _is_word_char(char):
    """A word character under the Unicode reading of a line.

    Letters and digits and marks and the underscore are word
    characters, so a term standing inside a longer identifier
    whose extra letters are accented is inside a word and is not
    credited as an occurrence of the term. ASCII letters and
    digits and the underscore keep the word status they have
    always had here.
    """
    if char == "_":
        return True
    category = unicodedata.category(char)
    return category[0] in ("L", "N", "M")


def _term_spelling_matches(term, content):
    """Whether a term word matches a line in the term's own spelling."""
    if not term:
        return False
    start = 0
    while True:
        index = content.find(term, start)
        if index == -1:
            return False
        before_ok = index == 0 or not _is_word_char(content[index - 1])
        after = index + len(term)
        after_ok = after == len(content) or not _is_word_char(content[after])
        if before_ok and after_ok:
            return True
        start = index + 1


_TERM_OTHER_FORMS = {}


def _term_other_forms(term):
    """The term's other normalisation forms, computed once per term.

    The companion matcher asks this of every term for every line
    it reads, and a wide carrier holds tens of thousands of
    lines, so the forms are cached by term for the whole run
    instead of being recomputed for every pair.
    """
    forms = _TERM_OTHER_FORMS.get(term)
    if forms is None:
        forms = []
        for form in (
            unicodedata.normalize("NFC", term),
            unicodedata.normalize("NFD", term),
        ):
            if form != term and form not in forms:
                forms.append(form)
        forms = tuple(forms)
        _TERM_OTHER_FORMS[term] = forms
    return forms


def term_matches_line(term, content):
    """Whether a fixed term word matches inside one line of content.

    This mirrors the word match the grep flags ask git for, so a
    bulk search can hand each candidate line to the terms it truly
    matches. The grep word rule checks both ends of every match,
    whatever characters the term itself begins or ends with. The
    character before the match and the character after it must
    each be a non word character or the edge of the line, so a
    term that begins with a dot or ends with a hyphen is held to
    the same boundaries as a plain name.

    The boundary reading is the Unicode reading. A character that
    is a letter or a digit or a mark in any script is a word
    character, so an accented letter standing against the match
    holds the boundary shut in the same way an ASCII letter does.
    A term is also credited when its other normalisation form
    word matches the line, because a name written in one form is
    the same name written in the other, and the search layer
    runs both spellings of every gathered term for the same
    reason.
    """
    if not term:
        return False
    if _term_spelling_matches(term, content):
        return True
    for form in _term_other_forms(term):
        if _term_spelling_matches(form, content):
            return True
    return False


def file_bytes(repo, ref, path):
    """Return the raw bytes of a file at a ref, or None when absent.

    None also stands for a read that failed, a ref or a path the
    clone cannot resolve or a show command that errors, and this
    reader does not separate the two shapes. Its callers treat
    None as no bytes on that side and build their placeholder or
    skip on that reading, and the recount stands behind them as
    the backstop, because a reading lost this way moves the
    counts the recount rebuilds and the disagreement surfaces
    there rather than passing in silence.
    """
    if ref is None or path is None:
        return None
    result = run_process(
        ["git", "--no-pager", "--no-replace-objects",
         "--literal-pathspecs",
         "-C", str(repo)] + GIT_PIN
        + ["show"] + DIFF_FLAGS + ["%s:%s" % (ref, path)]
    )
    if result.returncode != 0:
        return None
    return result.stdout


def looks_textual(data):
    """True when bytes read as UTF-8 text with no NUL bytes early on."""
    if data is None:
        return False
    if b"\0" in data[:8192]:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def decode_text(data):
    """Decode bytes as strict UTF-8, or return None when they are not."""
    if data is None:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def show_file(repo, head, path):
    return decode_text(file_bytes(repo, head, path))


def show_companion_file(repo, head, path):
    """The companion reading of one file at a head.

    The call sites tier reads its context lines and the imports
    tier reads its import lines through this reader, so a carrier
    whose bytes are not valid UTF-8 keeps the evidence it carries
    instead of dropping whole sections in silence. The change
    tier reads through show_file and keeps its strict rule.
    """
    return companion_read_text(file_bytes(repo, head, path))


def _tree_blob_sizes(repo, ref):
    """The blob sizes standing in the tree at a ref, by path.

    Read from the one recursive listing of the tree in its long
    form, which names the size of every blob it carries. Entries
    that carry no blob size, the tree entries and the submodule
    entries among them, stand absent from the map, so a caller
    measures only the blobs a change can carry bytes in. A
    listing that fails raises in the run voice, under the
    rule the tree listing reader states at its own spot, so
    a failed measurement never stands as a change measured
    at nothing.
    """
    result = run_git(
        repo, ["ls-tree", "-r", "-l", "-z", ref], check=False,
        global_flags=["--attr-source=" + ref],
    )
    if result.returncode != 0:
        raise GitError(
            "git ls-tree failed with exit %d: %s"
            % (result.returncode, result.stderr.strip())
        )
    sizes = {}
    for record in result.stdout.split("\0"):
        if not record.strip():
            continue
        meta, _, path = record.partition("\t")
        fields = meta.split()
        if len(fields) >= 4 and fields[1] == "blob":
            try:
                sizes[path] = int(fields[3])
            except ValueError:
                continue
    return sizes


def refuse_oversized_change(repo, diff_base, head, files):
    """Refuse a change whose changed files measure past the bounds.

    The measure counts the old side and the new side of every
    changed file, each side read from the tree listing of the
    endpoint that carries it, so a file stands measured at the
    size it stands in the range however the range spells it. A
    single file past the file bound is refused naming that file
    and its measure, and a change past the whole change bound is
    refused naming the total, and both refusals name the remedy
    in the words the budget refusal uses.
    """
    base_sizes = _tree_blob_sizes(repo, diff_base)
    head_sizes = _tree_blob_sizes(repo, head)
    total = 0
    for entry in files:
        measured = []
        if entry["status"] != "added":
            base_path = entry.get("old_path") or entry["path"]
            size = base_sizes.get(base_path)
            if size is not None:
                measured.append(size)
        if entry["status"] != "deleted":
            size = head_sizes.get(entry["path"])
            if size is not None:
                measured.append(size)
        for size in measured:
            if size > MAX_CHANGED_FILE_BYTES:
                raise GitError(
                    "the changed file %s measures %d bytes, over "
                    "the limit of %d bytes this tool reads in one "
                    "file. Split the change into smaller ranges, "
                    "then run again"
                    % (
                        display_path(entry["path"]), size,
                        MAX_CHANGED_FILE_BYTES,
                    )
                )
        total += sum(measured)
    if total > MAX_CHANGE_TOTAL_BYTES:
        raise GitError(
            "the change measures %d bytes across its changed "
            "files, over the limit of %d bytes this tool reads "
            "in one run. Split the change into smaller ranges, "
            "then run again"
            % (total, MAX_CHANGE_TOTAL_BYTES)
        )


def fetch_change(repo, diff_base, head):
    """Fetch the change channels between a diff base and a head.

    Path data comes back NUL delimited. The returned file entries are
    in git's emission order, and the chunks pair with them by header
    identity through pair_diff_chunks, so the two sections a
    typechange emits land on the typechanged file itself and never
    shift a later file onto the wrong diff body.

    Copy detection runs under the harder rule on every call, so a
    file the change itself does not modify can still stand as the
    source of a copy. Without that rule such a copy reads as a
    plain addition and its lines count as new to the tree when
    they already stood in it.
    """
    # Every diff reading in the fetch takes its attributes from
    # the head tree alone, under the attribute source pin the
    # range diff reading already carried in its own form. Markings
    # planted in the working tree, in a user attributes file or
    # through the caller environment then cannot reach the packet,
    # and a marking the head tree itself carries still can.
    attr_flags = ["--attr-source=" + head]
    status_text = run_git(
        repo, ["diff", "--name-status", "-z", "-M", "-C", "--find-copies-harder"] + DIFF_FLAGS
        + [diff_base, head], global_flags=attr_flags
    ).stdout
    # The size refusal stands at input reading, after the name
    # status reading names the changed files and before any diff
    # body is read, so an oversized change is refused in the tool
    # voice at the door and never priced by the tiers below.
    files = parse_name_status_z(status_text)
    refuse_oversized_change(repo, diff_base, head, files)
    # The counts are read under the histogram algorithm, the same
    # algorithm both diff bodies in this fetch are produced under.
    # Git's default algorithm pairs repeated lines differently, so
    # on a file whose lines repeat its numstat can stand one pair
    # of lines away from any count of the diff body, and the
    # recount then reports a disagreement that is not there.
    numstat_text = run_git(
        repo, ["diff", "--histogram", "--numstat", "-z", "-M", "-C",
               "--find-copies-harder"] + DIFF_FLAGS
        + [diff_base, head], global_flags=attr_flags
    ).stdout
    commit_log = run_git(
        repo, ["log", "--oneline", "--reverse", "%s..%s" % (diff_base, head)]
    ).stdout
    full_diff = run_git(
        repo,
        ["diff", "--histogram", "--find-renames", "--find-copies", "--find-copies-harder", "-W"]
        + DIFF_FLAGS + [diff_base, head], global_flags=attr_flags
    ).stdout
    precise_diff = run_git(
        repo,
        ["diff", "--histogram", "--find-renames", "--find-copies", "--find-copies-harder", "-U0"]
        + DIFF_FLAGS + [diff_base, head], global_flags=attr_flags
    ).stdout
    stats, binary_paths = parse_numstat_z(numstat_text)
    # Every chunk the fetch returns stands in the one canonical
    # spelling sanitize_packet_text gives it, so the body the
    # packet prints, the tiers the budget prices and the recount
    # the packet check rebuilds all measure the same text.
    chunks = {
        path: sanitize_packet_text(chunk)
        for path, chunk in pair_diff_chunks(
            files, split_diff(full_diff)
        ).items()
    }
    precise = {
        path: sanitize_packet_text(chunk)
        for path, chunk in pair_diff_chunks(
            files, split_diff(precise_diff)
        ).items()
    }
    return {
        "files": files,
        "stats": stats,
        "binary_paths": binary_paths,
        "chunks": chunks,
        "precise_chunks": precise,
        "commit_log": commit_log,
    }


def entry_paths(entry):
    """Every path an entry answers to, oldest first."""
    paths = []
    if entry.get("old_path"):
        paths.append(entry["old_path"])
    paths.append(entry["path"])
    return paths


def restore_status_header_wording(chunk, entry):
    """Put the entry status wording back on a chunk header.

    A narrowed per file reading can pair the two sides of an
    entry under the other movement word. When the source of a
    copied entry was renamed away in the same range, the source
    stands deleted inside a reading over the source and the copy
    alone and its rename destination stands outside that
    reading, so git pairs the deleted source with the added copy
    as a rename and the chunk header says rename from and rename
    to for an entry the full range reading records as copied.
    The entry status from the full range reading is the truth
    the packet stands on, so the header wording of the stored
    chunk is corrected to that status and the paths the header
    names are carried over word for word. A renamed entry gets
    the same correction in the other direction. Every other
    entry and every other line of the chunk stands untouched,
    so the counts the chunk measures never move.
    """
    if entry["status"] == "copied":
        wrong, right = "rename", "copy"
    elif entry["status"] == "renamed":
        wrong, right = "copy", "rename"
    else:
        return chunk
    corrected = []
    for line in chunk.splitlines(keepends=True):
        if line.startswith((wrong + " from ", wrong + " to ")):
            line = right + line[len(wrong):]
        corrected.append(line)
    return "".join(corrected)


def per_file_text_diff(repo, diff_base, head, entry, context_flag):
    """Diff one file with the text flag, for attribute marked files.

    The diff runs over every path the file answers to, under literal
    pathspecs, so rename detection pairs the two sides of a rename
    and the chunk is the file's real delta rather than its whole new
    size, and a path carrying glob characters names itself alone.

    The pathspec can pull a second file into the run. When the
    source of a copy stands in the pathspec beside its copy and
    the source itself changed in the range, git emits the source
    change as its own section, and that section is not the copy's
    delta. The run therefore pairs its sections with its own name
    status output, under the same detection flags, and keeps only
    the section the entry itself owns. A typechange entry still
    emits its two sections inside that one pairing, and grouping
    has already reunited them, so the entry is measured and shown
    whole instead of by its deletion half alone.

    The narrowed reading can also re-pair the entry itself under
    the other movement word, so the stored chunk goes through
    restore_status_header_wording against the entry status the
    full range reading recorded before it is returned.
    """
    paths = entry_paths(entry)
    result = run_git(
        repo,
        ["diff", "--text", "--histogram", "--find-renames",
         "--find-copies", "--find-copies-harder", context_flag] + DIFF_FLAGS
        + [diff_base, head, "--"] + paths,
        global_flags=["--attr-source=" + head],
    )
    status_text = run_git(
        repo, ["diff", "--name-status", "-z", "-M", "-C",
               "--find-copies-harder"] + DIFF_FLAGS
        + [diff_base, head, "--"] + paths,
        global_flags=["--attr-source=" + head],
    ).stdout
    paired = pair_diff_chunks(
        parse_name_status_z(status_text), split_diff(result.stdout)
    )
    if entry["path"] not in paired:
        raise GitError(
            "the per file diff for %s holds no section the entry "
            "owns, so it cannot be measured as text" % entry["path"]
        )
    return sanitize_packet_text(
        restore_status_header_wording(paired[entry["path"]], entry)
    )


def per_file_text_numstat(repo, diff_base, head, entry):
    """Git's own line counts for one file, read with the text flag.

    Returns the (additions, deletions) pair numstat reports for the
    entry's path, or None when git still reports the file as binary.
    This is the independent second count for attribute marked files,
    the same numstat source ordinary files are measured from. It is
    read under the histogram algorithm, like the per file text diff
    it is cross checked against, for the reason fetch_change gives.
    """
    result = run_git(
        repo,
        ["diff", "--text", "--histogram", "--numstat", "-z", "-M", "-C",
         "--find-copies-harder"] + DIFF_FLAGS
        + [diff_base, head, "--"] + entry_paths(entry),
        global_flags=["--attr-source=" + head],
    )
    stats, binary_paths = parse_numstat_z(result.stdout)
    if entry["path"] in binary_paths:
        return None
    return stats.get(entry["path"])


def has_generated_marker(content):
    """True when a file's first five lines carry the marker.

    The scan window is the first five lines of the file. A do
    not edit marker standing deeper than the fifth line does
    not exempt the file, and its diff is shown in full. The
    window is a stated limit of the generated treatment, held
    narrow because a marker buried in a file body is prose
    about generation as often as it is a generation claim.
    """
    if content is None:
        return False
    for line in content.splitlines()[:5]:
        lowered = line.lower()
        if "code generated" in lowered and "do not edit" in lowered:
            return True
    return False


def generated_reason(repo, diff_base, head, entry):
    """Name the placeholder reason for generated files and lockfiles.

    Returns the reason, the string "marker arrived" when the head
    version carries a generated marker the base version did not, or
    None. A name based reason, a lockfile name or a generated suffix,
    never depends on file content and always applies. The content
    marker is different. It is asserted by the file itself, so it
    withholds the diff only when the marker already stood at the
    base revision. A marker that arrives in the very change under
    review exempts nothing, and the caller flags its arrival while
    showing the change in full.
    """
    path = entry["path"]
    name = Path(path).name
    if name in LOCKFILE_NAMES:
        return "lockfile"
    if path.endswith(GENERATED_SUFFIXES):
        return "generated file"
    if Path(path).suffix not in SOURCE_EXTS:
        return None
    ref = head if entry["status"] != "deleted" else diff_base
    # A deletion carries its path in path alone. old_path is set only
    # for renames and copies, so reading through it loses the file.
    content = show_file(repo, ref, path)
    if not has_generated_marker(content):
        return None
    if entry["status"] == "deleted":
        # The content just read is the base revision's own, so the
        # marker predates the change by construction.
        return "generated file"
    base_path = entry["old_path"] or path
    base_content = show_file(repo, diff_base, base_path)
    if has_generated_marker(base_content):
        return "generated file"
    return "marker arrived"


def measure_binary_entry(repo, diff_base, head, entry, chunks, precise):
    """Measure one entry git reported with the binary marker.

    Returns the counts to record and the receipt entry for the
    file, or the incoming counts and no receipt when no bytes exist
    on either side, where the entry is a gitlink or similar and the
    diff chunk already speaks for itself. Two very different cases
    sit behind the marker and the receipt must not confuse them.
    When the old side holds real binary content and the head side
    is plain text, the file changed from binary to text in this
    change and no attributes file need exist. When both sides are
    plain text, git only calls the file binary because the tree
    marks it so through its attributes file. Count and show both
    as text, and name each one in the receipt by its real reason.
    """
    path = entry["path"]
    side_ref = head if entry["status"] != "deleted" else diff_base
    # The entry path names the file on both sides of a deletion.
    data = file_bytes(repo, side_ref, path)
    if data is None:
        return None, None
    if not looks_textual(data):
        entry["binary"] = True
        entry["head_bytes"] = len(data)
        prefix = ""
        if entry.get("old_path"):
            prefix = "(%s from %s. " % (
                source_verb(entry), display_path(entry["old_path"])
            )
        suffix = ")" if prefix else ""
        entry["placeholder"] = (
            prefix
            + "(binary file of %d bytes at the %s revision. No "
            "textual diff is shown.)" % (
                len(data), "head" if entry["status"] != "deleted"
                else "base"
            )
            + suffix
        )
        receipt = {
            "path": path,
            "reason": "binary file of %d bytes" % len(data),
            "shown_as_text": False,
        }
        return (0, 0), receipt
    base_path = entry["old_path"] or path
    base_data = None
    if entry["status"] not in ("added", "deleted"):
        base_data = file_bytes(repo, diff_base, base_path)
    binary_transition = (
        base_data is not None and not looks_textual(base_data)
    )
    # The reading of a file that changed from binary content to
    # text names the control bytes of its binary form, because
    # the deleted side of its diff prints that form as text and
    # a genuine binary signature carries control bytes beside
    # its NULs. A file git calls binary only through the tree
    # attributes is genuine text on both sides, so its reading
    # keeps the ordinary spelling and the ordinary refusal for
    # any control character it carries.
    if binary_transition:
        text_chunk = sanitize_binary_transition_text(
            per_file_text_diff(repo, diff_base, head, entry, "-W")
        )
        zero_chunk = sanitize_binary_transition_text(
            per_file_text_diff(repo, diff_base, head, entry, "-U0")
        )
    else:
        text_chunk = sanitize_packet_text(
            per_file_text_diff(repo, diff_base, head, entry, "-W")
        )
        zero_chunk = sanitize_packet_text(
            per_file_text_diff(repo, diff_base, head, entry, "-U0")
        )
    chunks[path] = text_chunk
    precise[path] = zero_chunk
    # Git's own count, read with the text flag, is the
    # primary measure, and the recount cross checks it
    # against the diff body like any other text file.
    measured = per_file_text_numstat(repo, diff_base, head, entry)
    if measured is not None:
        counts = measured
    else:
        counts = count_chunk_lines(zero_chunk)
    if binary_transition:
        entry["binary_transition"] = True
        receipt = {
            "path": path,
            "reason": "changed from binary content to text "
                      "in this change, counted and shown "
                      "as text",
            "shown_as_text": True,
        }
    else:
        entry["attribute_text"] = True
        receipt = {
            "path": path,
            "reason": "marked binary by the attributes of the "
                      "tree under review, counted and shown as text",
            "shown_as_text": True,
        }
    return counts, receipt


def generated_placeholder(repo, diff_base, head, entry, adds, dels):
    """The placeholder and receipt for a generated or lockfile entry.

    A marker that is new in this change exempts nothing. The change
    is shown in full and the receipt flags the arrival where a
    reviewer reads the exclusions. A marker that already stood at
    the base withholds the diff behind a named placeholder whose
    counts stay in the manifest.
    """
    path = entry["path"]
    reason = generated_reason(repo, diff_base, head, entry)
    if reason is None:
        return None
    if reason == "marker arrived":
        return {
            "path": path,
            "reason": "carries a generated file marker that "
                      "arrived in this change, counted and "
                      "shown in full",
            "shown_as_text": True,
        }
    prefix = ""
    if entry.get("old_path"):
        prefix = "(%s from %s. " % (
            source_verb(entry), display_path(entry["old_path"])
        )
    suffix = ")" if prefix else ""
    entry["placeholder"] = (
        prefix
        + "(%s. The diff is withheld from the packet and its "
        "%d additions and %d deletions across %d hunks are "
        "counted in the manifest)"
        % (reason, adds, dels, entry["hunks"])
        + suffix
    )
    return {
        "path": path,
        "reason": reason,
        "shown_as_text": False,
    }


def identical_blob_typechange_counts(repo, diff_base, head, entry,
                                       precise_chunk):
    """The body counts for a typechange whose blob never changed.

    Plain numstat reports no added and no deleted lines for such
    an entry because the bytes on the two sides are the same
    bytes. The diff body still shows the change as a deletion
    of the old form and a creation of the new form, so the
    lines that body carries are the count a reader of the
    packet can recount for themselves. A mode only change
    carries no such body lines and keeps its zero counts, and
    a gitlink carries its pointer as its one body line in the
    same way. This helper returns the body count for the one
    shape whose blob is identical on both sides and returns
    None for every other entry, so a typechange whose bytes
    differ in any way at all keeps the count numstat gave it.
    """
    if entry["status"] != "typechange":
        return None
    base_data = file_bytes(
        repo, diff_base, entry["old_path"] or entry["path"]
    )
    head_data = file_bytes(repo, head, entry["path"])
    if base_data is None or head_data != base_data:
        return None
    return count_chunk_lines(precise_chunk)


def enrich_files(repo, diff_base, head, change):
    """Fill in counts and placeholder state for every file entry.

    Returns the exclusion receipt, one entry per file that is binary,
    attribute marked, generated or a lockfile.
    """
    files = change["files"]
    stats = change["stats"]
    binary_paths = change["binary_paths"]
    chunks = change["chunks"]
    precise = change["precise_chunks"]
    exclusions = []
    for entry in files:
        path = entry["path"]
        adds, dels = stats.get(path, (0, 0))
        entry["binary"] = False
        entry["attribute_text"] = False
        entry["binary_transition"] = False
        entry["placeholder"] = None
        entry["head_bytes"] = None
        # One receipt entry per file, decided last. An attribute
        # marked lockfile is a lockfile in the packet, not a file
        # shown as text, and the receipt must say what the packet
        # does, once, in one voice.
        receipt = None
        if path in binary_paths:
            counts, receipt = measure_binary_entry(
                repo, diff_base, head, entry, chunks, precise
            )
            if counts is not None:
                adds, dels = counts
        if not entry["binary"]:
            body_counts = identical_blob_typechange_counts(
                repo, diff_base, head, entry, precise.get(path, "")
            )
            if body_counts is not None and body_counts != (adds, dels):
                # The corrected count is the measure every later
                # reading of this change must stand on, so the
                # stats reading moves with the entry it names.
                adds, dels = body_counts
                stats[path] = body_counts
        entry["additions"] = adds
        entry["deletions"] = dels
        entry["hunks"] = count_hunks(chunks.get(path, ""))
        if not entry["binary"] and entry["placeholder"] is None:
            found = generated_placeholder(
                repo, diff_base, head, entry, adds, dels
            )
            if found is not None:
                receipt = found
        if receipt is not None:
            exclusions.append(receipt)
    for entry in files:
        if entry.get("status") not in ("copied", "renamed"):
            continue
        if entry["binary"] or entry_is_credential(entry):
            continue
        data = file_bytes(repo, head, entry["path"])
        if data is not None and text_carries_credential_shape(
            decode_bytes(data)
        ):
            entry["credential_content"] = True
    for entry in files:
        chunk = chunks.get(entry["path"])
        if chunk:
            chunk = mask_hunk_header_labels(
                repo, diff_base, head, entry, chunk
            )
            chunks[entry["path"]] = mask_chunk_key_block_bodies(
                repo, diff_base, head, entry, chunk
            )
    return exclusions


def build_header(resolved, diff_base, verified, exclusions):
    """The packet header, one field per line block.

    Consecutive raw lines with no blank line between them render
    as one wrapped paragraph, so every field stands in its own
    block and the verified marker is never the last field of a
    hash paragraph. The marker points at the closing recount
    where its proof stands.
    """
    lines = []
    lines.append("# The pericope for %s" % resolved["label"])
    lines.append("")
    lines.append(
        "A recognitio review packet. The pericope named in the "
        "title is this packet, holding the change and the context "
        "a reviewer needs to read it, and nothing else."
    )
    lines.append("")
    lines.append("Mode: %s" % resolved["mode"])
    lines.append("")
    if resolved["base"] is None:
        lines.append("Base: the empty tree, because the head is a root commit")
    else:
        lines.append("Base: %s" % resolved["base"])
    lines.append("")
    lines.append("Head: %s" % resolved["head"])
    lines.append("")
    if resolved["merge_base"] is None:
        lines.append("Merge base: none, because the head is a root commit")
    else:
        lines.append("Merge base: %s" % resolved["merge_base"])
    if resolved["since"]:
        lines.append("")
        lines.append("Since: %s" % resolved["since"])
    lines.append("")
    if verified:
        lines.append(
            "Verified: yes. The recount at the close of this "
            "packet carries the proof."
        )
    else:
        lines.append(
            "Verified: NO. See the verification recount at the "
            "close of this packet."
        )
    shown = [item for item in exclusions if item["shown_as_text"]]
    withheld = [item for item in exclusions if not item["shown_as_text"]]
    if withheld:
        lines.append("")
        lines.append("Files not shown in full:")
        for item in withheld:
            lines.append("- %s: %s" % (display_path(item["path"]), item["reason"]))
    if shown:
        lines.append("")
        lines.append("Files shown in full:")
        for item in shown:
            lines.append("- %s: %s" % (display_path(item["path"]), item["reason"]))
    lines.append("")
    return "\n".join(lines)


def packet_counts(manifest_files):
    """The manifest totals the contents block and the receipt print."""
    return {
        "files": len(manifest_files),
        "hunks": sum(entry["hunks"] for entry in manifest_files),
        "additions": sum(entry["additions"] for entry in manifest_files),
        "deletions": sum(entry["deletions"] for entry in manifest_files),
    }


def _counted(count, singular, plural):
    return "%d %s" % (count, singular if count == 1 else plural)


def build_contents(counts, tier_info, rereview):
    """The contents block at the packet head.

    A one line summary from the manifest totals above a grouped
    index of the packet sections in order. Every word of it is
    generated from the manifest data the run already computed,
    so the block can name nothing the run did not count.
    """
    lines = []
    lines.append("Contents")
    lines.append("")
    lines.append(
        "This packet holds %s, %s, %s and %s"
        % (
            _counted(counts["files"], "file", "files"),
            _counted(counts["hunks"], "hunk", "hunks"),
            _counted(counts["additions"], "added line", "added lines"),
            _counted(counts["deletions"], "deleted line", "deleted lines"),
        )
    )
    lines.append("")
    standing = [
        tier for tier in ("T0", "T1", "T2", "T3")
        if tier_info[tier]["state"] == "included"
    ]
    placeholders = [
        tier for tier in ("T0", "T1", "T2", "T3")
        if tier_info[tier]["state"] != "included"
    ]
    if not placeholders:
        lines.append("All four tiers stand in full")
    else:
        parts = []
        if standing:
            verb = "stands" if len(standing) == 1 else "stand"
            parts.append(
                "%s %s in full" % (" and ".join(standing), verb)
            )
        if placeholders:
            verb = "stands" if len(placeholders) == 1 else "stand"
            noun = "a placeholder" if len(placeholders) == 1 else "placeholders"
            parts.append(
                "%s %s as %s"
                % (" and ".join(placeholders), verb, noun)
            )
        joined = " and ".join(parts)
        lines.append(joined[:1].upper() + joined[1:])
    lines.append("")
    lines.append("The tiers, in order")
    lines.append("")
    lines.append("- T0 Triage")
    lines.append("- T1 The change")
    lines.append("- T2 Companions")
    lines.append("- T3 History")
    lines.append("")
    lines.append("The close")
    lines.append("")
    if rereview is not None:
        lines.append("- Re-review")
    lines.append("- Verification recount")
    lines.append("")
    return "\n".join(lines)


def fence_for(text):
    """A fence longer than any run of backticks inside the text.

    Untrusted text, a pull request body above all, is written by the
    author of the change under review. Inside a plain fence it can
    close the fence early and print forged packet sections in its
    own voice. A fence one backtick longer than the longest run
    inside the text cannot be closed from inside, so the text stays
    text and the packet's own headings stay the only headings.
    """
    longest = 0
    for match in re.finditer(r"`+", text):
        longest = max(longest, len(match.group(0)))
    return "`" * max(3, longest + 1)


def outside_fence(lines):
    """Flag each line that stands outside every code fence.

    A fence opens on a run of three or more backticks with no
    backtick in the rest of the line and closes on a run at least
    as long standing alone. The rule the packet's own fences are
    written under, read back.
    """
    flags = []
    open_len = None
    for line in lines:
        stripped = line.strip()
        ticks = len(stripped) - len(stripped.lstrip("`"))
        rest = stripped[ticks:]
        if open_len is None:
            flags.append(True)
            if ticks >= 3 and "`" not in rest:
                open_len = ticks
        else:
            flags.append(False)
            if ticks >= open_len and rest == "":
                open_len = None
    return flags


def packet_headings(packet):
    """The level two headings a packet carries, fences excluded.

    Text the reviewed party wrote stands inside fences, the pull
    request body above all, and a heading inside a fence is quoted
    text, not a section of the packet. Recording it as one would
    let quoted text stand in the manifest as packet structure,
    and checking against it would let quoted text satisfy a
    section the packet itself does not hold.

    Lines are split on the newline character alone, the same
    rule the packet check reads the packet under, because the
    packet is joined with single newlines and its line structure
    is that character alone. The wider splitting rule would also
    break a line at a carriage return and at the Unicode line
    and paragraph separators and control characters a filename
    or a diff body can carry, so a heading standing after one of
    those characters inside one packet line would be recorded
    as a section the packet check never sees, and a genuine
    packet would fail its own stamp on the disagreement.
    """
    lines = packet.split("\n")
    return [
        line for line, outside in zip(lines, outside_fence(lines))
        if outside and line.startswith("## ")
    ]


def is_instruction_path(path):
    """Whether one path names an instruction bearing file."""
    if not path:
        return False
    parts = Path(path).parts
    name = parts[-1] if parts else ""
    if name in INSTRUCTION_BASENAMES:
        return True
    if name.endswith(".mdc") and ".cursor" in parts:
        return True
    if len(parts) >= 3 and parts[-3] == ".github" \
            and parts[-2] == "instructions" \
            and name.endswith(".instructions.md"):
        return True
    if name.endswith(".md") and any(
        parts[index] == ".claude" and parts[index + 1] == "rules"
        for index in range(len(parts) - 2)
    ):
        return True
    # A review packet output style under the plugin root's
    # output-styles folder steers the next agent that loads the
    # tree exactly the way the flagged names do, so a change to
    # it is flagged like a change to any instruction file. The
    # legacy spelling under .claude-plugin/ stays flagged too,
    # because a rename is judged from either name.
    if len(parts) >= 2 and parts[0] == "output-styles" \
            and name.endswith(".md"):
        return True
    if (
        len(parts) >= 3
        and parts[0] == ".claude-plugin"
        and parts[1] == "output-styles"
        and name.endswith(".md")
    ):
        return True
    # A plugin agent file under the plugin root's agents folder
    # steers the session agent's system prompt exactly the way
    # the flagged names steer the next agent that loads the
    # tree, so a change to it is flagged like a change to any
    # instruction file. The rule mirrors the output-styles rule
    # above, root level and Markdown only, because no primary
    # source covers a deeper agents folder as a plugin surface.
    if len(parts) >= 2 and parts[0] == "agents" \
            and name.endswith(".md"):
        return True
    # R29-RT-10, R29-SP-02, and R29-EX-02. The precedence
    # manifest location is the plugin root kimi.plugin.json,
    # which sits outside any .kimi-plugin directory, so it
    # flags by basename wherever it sits, the way SKILL.md
    # does. A change to it steers the next agent that loads
    # the tree, and the nested manifest alone cannot carry
    # the precedence claim.
    if name == "kimi.plugin.json":
        return True
    # A Kimi plugin surface under a .kimi-plugin directory
    # steers the session agent and executes in the session
    # exactly the way the flagged names do, so a change to
    # it is flagged like a change to any instruction file.
    # Agent files steer the session, hook scripts execute in
    # it, and a plugin manifest can carry a systemPrompt.
    if ".kimi-plugin" in parts:
        if name in ("plugin.json", "kimi.plugin.json"):
            return True
        if "agents" in parts and name.endswith(".md"):
            return True
        if "hooks" in parts:
            return True
    return False


def entry_is_instruction(entry):
    """Whether a changed file is an instruction bearing file.

    A rename is judged from either name, so renaming a file into
    an instruction name or out of one flags the entry either way.
    A copy is judged from its destination alone. Its old path is
    not a former name of the copy at all. It is a different file
    that still stands in the tree under that name, with its own
    entry in the same packet, so a copy taken from an instruction
    file under a plain name is not itself an instruction file,
    while a copy taken to an instruction name is flagged on the
    strength of its own destination path.
    """
    if entry.get("status") == "copied":
        return is_instruction_path(entry.get("path"))
    return is_instruction_path(entry.get("path")) or \
        is_instruction_path(entry.get("old_path"))


# Files whose name marks them as credential bearing. A dotenv
# file holds the environment of a deployment, a private key
# file holds a key outright, and the SSH key names hold one by
# convention. The standard credential file names hold one the
# same way, the netrc password file in its three spellings,
# the PostgreSQL and git credential stores in their dotted
# and bare spellings, the shared
# credentials file of the AWS tools, the npm and PyPI
# credential files, the credentials stem and the secret and
# secrets stems under a data
# extension, the conventional cloud and auth key file names,
# the service account key spellings, the token and session
# json names, the curl and wget rc files, the terraform
# state file, the WireGuard interface configs and client
# configs, the cookie stores beside their text form, and
# the vault and session files, the Docker credential store
# under its mount name and under its json name, the
# WordPress configuration file, the terraform variables
# files and the terraform CLI configuration, the bare
# spellings of the rc and store names beside their dotted
# forms, the Chrome cookie store under its file name, the
# token and session stems under the data extensions, the
# api key and private key stores in their json spellings,
# the plain client secret, oauth and keyfile json names,
# and the service account key under a yaml tail, the
# Chrome password and autofill stores under their profile
# file names in both spellings, the terraform variables
# and CLI credential files in their json forms, the
# kubeconfig and api key stores under their json and
# separator free spellings, the service account names
# under their remaining yaml and yml tails, the next
# token, private key and cookie store spellings, the
# bare passwd and shadow names and the bare token names,
# and the GitHub hosts store under a json tail, the
# Firefox password and key stores in both their key
# database generations, the Chrome Local State file that
# holds the profile encryption key, the browser password
# export under its csv name, the auth token store in its
# underscored spelling, the api key and private key and
# client secret stores under their yaml and txt tails
# beside their json forms, the access token store under
# a yaml tail, the group shadow file in its bare name,
# the Chrome cookie store under its sqlite3 tail, and
# the terraform variables files under any name by their
# tfvars tail, serviceaccount.json,
# client-secret.json, client_secret.txt,
# access_token.yaml, access_token.yml, api-key.txt,
# apikey.txt, api_key.yml, private_key.txt and
# refresh_token.yml beside their priced tails, the
# legacy Firefox password
# store signons.sqlite and the Firefox certificate
# store cert9.db of the same
# profile, the Chrome login data store under a json
# tail as login_data.json, and the terraform
# variables file in its json
# form under the prod name as prod.tfvars.json, and
# the lane 11 names enumerated name by name in the
# same way, service_account.txt, client-secret.yaml,
# access-token.txt, refresh-token.yaml,
# private-key.txt, serviceaccount.yaml, cert8.db,
# service-account.txt, client_secret.yml,
# client-secret.txt, refresh_token.txt, apikeys.txt,
# auth-token.yaml, keyfile.yaml, privatekey.yaml,
# logins.txt, signons.json, cookies.yaml and
# dev.tfvars.json, and the finisher names enumerated
# name by name in the same way, serviceaccount.txt,
# refresh-token.txt, privatekey.txt, auth_token.yaml,
# auth-token.txt, keyfile.txt, cert7.db, logins.yaml,
# login_data.txt, signons.txt, stage.tfvars.json and
# staging.tfvars.json, and their
# usual contents
# fall outside the masked value shapes, so the name is the
# only line of defence those files have. The OpenSSH
# security key names stand in the same set on a narrower
# ground, because their usual contents are a private key
# block the mask does catch in diff shape, and for them the
# name is the only line of defence for the flag, the warning
# and the withholding. An editor backup of a priced name
# carries the same body under a backup tail, the bak tail,
# the backup tail the terraform tool writes for its state
# file, or the tilde tail, so a name is
# judged again with the tail stripped. The set is an
# enumerated list of standard credential file names. It
# flags the names it enumerates and does not claim to catch
# credential files in general. A spelling past the
# enumeration, the same store under a further name, a
# further tail or a further extension, belongs to the class
# the boundary names, a credential file under a name the
# set does not hold, and stands outside the set by the same
# rule. The packet flags such
# a file in the triage list
# and in the manifest beside the instruction flag, withholds
# its diff body behind a named notice, and masks credential
# shaped values in every other file, so a verified packet
# never carries a secret value in silence. The template
# spellings of the dotenv name are exempt, because a template
# carries placeholder values by design and flagging it would
# spend the flag on files that hold no secret.
CREDENTIAL_BASENAMES = {
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "id_ecdsa_sk",
    "id_ed25519_sk",
    ".netrc",
    "_netrc",
    "netrc",
    "credentials",
    ".npmrc",
    ".pypirc",
    ".pgpass",
    "pgpass",
    ".git-credentials",
    "git-credentials",
    ".curlrc",
    ".wgetrc",
    ".htpasswd",
    ".vault-token",
    ".boto",
    ".s3cfg",
    ".my.cnf",
    "keystore",
    "cookies.txt",
    "cookies.sqlite",
    "cookies.json",
    "auth.json",
    "service-account.json",
    "service_account.json",
    "service-account-key.json",
    "service_account_key.json",
    "application_default_credentials.json",
    "client_secrets.json",
    "kubeconfig",
    "kubeconfig.yaml",
    "kubeconfig.yml",
    "secrets.json",
    "accesstokens.json",
    "accesskeys.csv",
    "access_keys.csv",
    "tokens.json",
    "token.json",
    "access-token.json",
    "session.json",
    "terraform.tfstate",
    "client.conf",
    "openvpn.conf",
    ".vault-password",
    "wg0.conf",
    ".dockerconfigjson",
    "wp-config.php",
    "npmrc",
    "vault-token",
    "cookies",
    "pypirc",
    "curlrc",
    "wgetrc",
    "htpasswd",
    "boto",
    "s3cfg",
    "dockerconfig.json",
    "application-default-credentials.json",
    "access_token.json",
    "refresh_token.json",
    "refresh-token.json",
    "api_key.json",
    "api-key.json",
    "apikeys.json",
    "api_keys.json",
    "private_key.json",
    "client_secret.json",
    "oauth.json",
    "keyfile.json",
    "terraform.tfvars",
    ".terraformrc",
    "service-account-key.yaml",
    "service_account_key.yaml",
    "login data",
    "web data",
    "login_data",
    "web_data",
    "terraform.tfvars.json",
    "credentials.tfrc.json",
    "kubeconfig.json",
    "apikey.json",
    "apikeys.yaml",
    "service-account.yaml",
    "service_account.yaml",
    "service-account.yml",
    "service_account.yml",
    "service-account-key.yml",
    "service_account_key.yml",
    "privatekey.json",
    "private-key.json",
    "api_token.json",
    "api-token.json",
    "auth-token.json",
    "access_token.txt",
    "refresh_token.yaml",
    "token_cache.json",
    "access-token",
    "refresh-token",
    "cookies.db",
    "keystore.json",
    "passwd",
    "shadow",
    "secrets.tfvars.json",
    "client_secrets.yaml",
    "logins.json",
    "key4.db",
    "key3.db",
    "local state",
    "passwords.csv",
    "auth_token.json",
    "api_key.yaml",
    "api-key.yaml",
    "apikey.yaml",
    "api_key.txt",
    "private_key.yaml",
    "private-key.yaml",
    "client_secret.yaml",
    "access-token.yaml",
    "gshadow",
    "cookies.sqlite3",
    "serviceaccount.json",
    "client-secret.json",
    "access_token.yaml",
    "api-key.txt",
    "client_secret.txt",
    "signons.sqlite",
    "prod.tfvars.json",
    "apikey.txt",
    "private_key.txt",
    "api_key.yml",
    "access_token.yml",
    "refresh_token.yml",
    "login_data.json",
    "cert9.db",
    "service_account.txt",
    "client-secret.yaml",
    "access-token.txt",
    "refresh-token.yaml",
    "private-key.txt",
    "serviceaccount.yaml",
    "cert8.db",
    "service-account.txt",
    "client_secret.yml",
    "client-secret.txt",
    "refresh_token.txt",
    "apikeys.txt",
    "auth-token.yaml",
    "keyfile.yaml",
    "privatekey.yaml",
    "logins.txt",
    "signons.json",
    "cookies.yaml",
    "dev.tfvars.json",
    "serviceaccount.txt",
    "refresh-token.txt",
    "privatekey.txt",
    "auth_token.yaml",
    "auth-token.txt",
    "keyfile.txt",
    "cert7.db",
    "logins.yaml",
    "login_data.txt",
    "signons.txt",
    "stage.tfvars.json",
    "staging.tfvars.json",
}
CREDENTIAL_SUFFIXES = (
    ".pem", ".key", ".p12", ".pfx", ".keystore", ".ppk",
    ".jks", ".p8", ".kdbx", ".kdb", ".ovpn", ".gpg",
    ".tfvars",
)
CREDENTIAL_STEM_SUFFIXES = (
    ".json", ".yml", ".yaml", ".txt", ".toml", ".ini", ".cfg",
    ".csv", ".db", ".xml", ".tfvars",
)
CREDENTIAL_STEMS = (
    "credentials", "secret", "secrets", "token", "tokens",
    "session", "sessions",
)
DOTENV_TEMPLATE_TAILS = {"example", "sample", "template", "dist"}


def is_credential_path(path):
    """Whether one path names a credential bearing file."""
    if not path:
        return False
    # An editor backup tail is stripped from the whole path
    # and the stripped path is judged again, so a credential
    # store recognised by the shape of its whole path, the
    # .kube/config and .config/gh/hosts.yml family, keeps
    # the directory parts its rule needs under a backup
    # suffix instead of being judged on its basename alone.
    raw = str(path)
    for tail in (".backup", ".bak"):
        if raw.lower().endswith(tail):
            return is_credential_path(raw[:-len(tail)])
    if raw.endswith("~"):
        return is_credential_path(raw[:-1])
    name = Path(path).parts[-1] if Path(path).parts else ""
    lowered = name.lower()
    # The SSH key names are judged in lower case beside the
    # suffixes and the dotenv family below, so a key file named
    # in capitals or in mixed case cannot slip the flag on the
    # case of its name alone.
    parts = [part.lower() for part in Path(path).parts]
    for first, second in zip(parts, parts[1:]):
        if (first, second) in (
                (".docker", "config.json"), (".kube", "config"),
                (".kube", "config.yaml"),
                (".kube", "config.yml"),
                (".kube", "config.json")):
            return True
    for first, second, third in zip(parts, parts[1:], parts[2:]):
        if (first, second, third) in (
                (".config", "gh", "hosts.yml"),
                (".config", "gh", "hosts.yaml"),
                (".config", "gh", "hosts.json")):
            return True
    if lowered in CREDENTIAL_BASENAMES:
        return True
    if lowered.endswith(CREDENTIAL_SUFFIXES):
        return True
    for stem in CREDENTIAL_STEMS:
        if lowered.startswith(stem + ".") and \
                lowered[len(stem):] in CREDENTIAL_STEM_SUFFIXES:
            return True
    # A WireGuard interface config names its interface in
    # the stem, wg with a number, so the family is read by
    # its shape beside the priced wg0 spelling.
    if re.fullmatch(r"wg[0-9]+\.conf", lowered):
        return True
    if lowered.startswith("client_secret_") and \
            lowered.endswith(".json"):
        return True
    # The Firebase admin SDK download names its service
    # account file for the project, firebase-adminsdk with a
    # generated suffix, sometimes standing behind a prefix.
    if lowered.endswith(".json") and (
            lowered.startswith("firebase-adminsdk")
            or "-firebase-adminsdk" in lowered):
        return True
    # The dotenv family is judged in lower case throughout, so
    # its spellings cannot slip the flag on case alone. A name
    # ending in the dotenv suffix, the bare name, its dotted
    # forms, and the envrc name all carry secrets by shape,
    # while the template tails below stay exempt by design
    # because a template carries placeholders.
    if lowered == ".envrc":
        return True
    if lowered == ".env":
        return True
    if lowered.endswith(".env"):
        return True
    if lowered.startswith(".env."):
        tail = lowered[len(".env."):]
        return tail not in DOTENV_TEMPLATE_TAILS
    return False


def entry_is_credential(entry):
    """Whether a changed file is a credential bearing file.

    A rename is judged from either name, so renaming a
    credential file to a plain name or a plain file to a
    credential name flags the entry either way. A copy is
    judged from its destination name and from its content,
    because a copy carries the body of its source under the
    new name, so a credential file copied to a plain name is
    flagged exactly as a credential at its own name is. A
    rename between two plain names is judged from its
    content on the same ground. The content reading stands
    in enrich_files, which reads the head body of every copy
    and rename whose names alone do not flag it and marks
    the entry when the body carries a credential shape. An
    entry no enrichment has read is judged from its names
    alone.
    """
    if entry.get("credential_content"):
        return True
    if entry.get("status") == "copied":
        return is_credential_path(entry.get("path"))
    return is_credential_path(entry.get("path")) or \
        is_credential_path(entry.get("old_path"))


def credential_notice(entry):
    """The change tier body of a credential bearing file.

    The notice stands where the diff would stand, in the same
    shape the packet checker rebuilds when it judges the body,
    so the withheld diff is a stated shape with its counts
    named rather than an absence a reader must guess at.
    """
    if entry.get("old_path"):
        return (
            "(%s from %s. Credential file with %d additions "
            "and %d deletions. Its diff is not printed, because "
            "the lines of a credential file are secrets by "
            "shape. The counts stand in the manifest.)"
            % (
                source_verb(entry).capitalize(),
                display_path(entry["old_path"]),
                entry["additions"], entry["deletions"],
            )
        )
    return (
        "(credential file with %d additions and %d "
        "deletions. Its diff is not printed, because the "
        "lines of a credential file are secrets by shape. "
        "The counts stand in the manifest.)"
        % (entry["additions"], entry["deletions"])
    )


def source_verb(entry):
    """The verb that names where an entry with an old path came from.

    A copied entry was copied from its source, which still stands
    in the tree. A renamed entry was renamed from its old name,
    which no longer stands. The two verbs are not interchangeable,
    so every surface that names a source takes the verb from the
    entry status rather than printing the rename wording for both.
    """
    return "copied" if entry.get("status") == "copied" else "renamed"


def source_line(entry):
    """The change tier source line for an entry with an old path."""
    return "%s from: %s" % (
        source_verb(entry).capitalize(),
        display_path(entry["old_path"]),
    )


def build_t0(files, commit_log, pr_info):
    lines = []
    lines.append("## T0 Triage")
    lines.append("")
    if pr_info is not None:
        lines.append("Pull request #%d: %s" % (pr_info["number"], pr_info["title"]))
        lines.append("")
        if pr_info.get("state"):
            lines.append(
                "Pull request state at fetch time: %s, recorded at %s. "
                "The state is a snapshot from that fetch and is not a "
                "live claim."
                % (pr_info["state"], pr_info.get("state_as_of", ""))
            )
            lines.append("")
        lines.append("### Pull request body")
        lines.append("")
        body = pr_info["body"].strip()
        if body:
            shown, capped = cap_text(body, MAX_PR_BODY_CHARS, "pull request body")
            fence = fence_for(shown)
            lines.append(fence)
            lines.append(shown)
            lines.append(fence)
            if capped:
                lines.append("")
                lines.append(
                    "The body was capped at %d characters." % MAX_PR_BODY_CHARS
                )
        else:
            lines.append("The pull request has no body.")
        lines.append("")
        if pr_info["spec_references"]:
            lines.append(
                "Spec references found in the body: %s"
                % ", ".join(pr_info["spec_references"])
            )
            total_refs = len(find_all_spec_references(pr_info["body"]))
            if total_refs > MAX_SPEC_REFERENCES:
                lines.append(
                    "Spec references capped at %d of %d."
                    % (MAX_SPEC_REFERENCES, total_refs)
                )
        else:
            lines.append("No spec reference was found in the pull request body.")
        lines.append("")
    lines.append("Files changed: %d" % len(files))
    lines.append("")
    credential_names = [
        display_path(entry["path"])
        for entry in files
        if entry_is_credential(entry)
    ]
    if credential_names:
        lines.append(
            "This change carries credential shaped files, namely "
            "%s. Their diff bodies are withheld in this packet and "
            "their values stand redacted wherever they would "
            "print, and any value that stood in them should be "
            "treated as exposed and rotated."
            % ", ".join(credential_names)
        )
        lines.append("")
    lines.append("### Files")
    lines.append("")
    for entry in files:
        flags = []
        if entry_is_instruction(entry):
            flags.append("instruction file")
        if entry_is_credential(entry):
            flags.append("credential file")
        marker = ", " + ", ".join(flags) if flags else ""
        if entry.get("old_path"):
            lines.append(
                "- %s (%s from %s%s)"
                % (display_path(entry["path"]),
                   source_verb(entry),
                   display_path(entry["old_path"]), marker)
            )
        else:
            lines.append(
                "- %s (%s%s)"
                % (display_path(entry["path"]), entry["status"], marker)
            )
    lines.append("")
    lines.append("### Numstat")
    lines.append("")
    numstat_lines = []
    for entry in files:
        if entry["binary"]:
            numstat_lines.append("-\t-\t%s" % display_path(entry["path"]))
        else:
            numstat_lines.append(
                "%d\t%d\t%s"
                % (entry["additions"], entry["deletions"],
                   display_path(entry["path"]))
            )
    numstat_text = "\n".join(numstat_lines) if numstat_lines else "(no changes)"
    fence = fence_for(numstat_text)
    lines.append(fence)
    lines.append(numstat_text)
    lines.append(fence)
    lines.append("")
    lines.append("### Commits")
    lines.append("")
    commit_text = mask_credential_text(
        commit_log.rstrip()) if commit_log.strip() else "(no commits)"
    fence = fence_for(commit_text)
    lines.append(fence)
    lines.append(commit_text)
    lines.append(fence)
    lines.append("")
    # Every tier text stands in the one canonical spelling on
    # return, so the text the budget prices and the text the
    # packet check rebuilds are the same text byte for byte.
    return sanitize_packet_text("\n".join(lines))


def build_t1(files, chunks):
    lines = []
    lines.append("## T1 The change")
    lines.append("")
    lines.append(
        "Each file shows its diff with whole enclosing function context."
    )
    lines.append("")
    for entry in files:
        path = entry["path"]
        lines.append("### %s" % display_path(path))
        lines.append("")
        lines.append("Status: %s" % entry["status"])
        if entry.get("old_path"):
            lines.append(source_line(entry))
        lines.append("")
        if entry["placeholder"] is not None:
            shown = entry["placeholder"]
        elif entry_is_credential(entry):
            shown = credential_notice(entry)
        else:
            chunk = chunks.get(path, "")
            shown = chunk.rstrip() if chunk.strip() else "(no textual diff)"
        # The fence is sized by fence_for over the exact text it
        # fences, the same rule the triage tier fences stand
        # under. A diff body can itself hold a bare fence line,
        # as a context line of a Markdown file that holds a code
        # block, and a fixed three backtick fence would close
        # early on that line and desynchronise every reader that
        # tracks fence state, the packet check above all. A fence
        # one backtick longer than the longest run inside the
        # body cannot be closed from inside the body.
        fence = fence_for(shown)
        lines.append(fence + "diff")
        lines.append(shown)
        lines.append(fence)
        lines.append("")
    return sanitize_packet_text(mask_credential_text("\n".join(lines)))


def parse_grep_z(stdout, rev):
    """Parse NUL delimited grep output into (path, line, content) hits.

    Each record is the revision and path, a NUL, the line number, a
    NUL, and the line content ending in a newline. The path field
    itself may carry a newline, so records are read by scanning for
    the NUL fields in order, never by splitting the output into
    lines. Splitting on lines first truncates a crafted path at its
    newline and hands every hit in that file to the fragment that
    follows the newline, which is a different file or no file at all.
    """
    out = []
    prefix = rev + ":"
    pos = 0
    total = len(stdout)
    while pos < total:
        if not stdout.startswith(prefix, pos):
            nxt = stdout.find("\n", pos)
            if nxt == -1:
                break
            pos = nxt + 1
            continue
        pos += len(prefix)
        end = stdout.find("\0", pos)
        if end == -1:
            break
        path = stdout[pos:end]
        pos = end + 1
        end = stdout.find("\0", pos)
        if end == -1:
            break
        lineno = stdout[pos:end]
        pos = end + 1
        end = stdout.find("\n", pos)
        if end == -1:
            content = stdout[pos:]
            pos = total
        else:
            content = stdout[pos:end]
            pos = end + 1
        if lineno.isdigit():
            out.append((path, int(lineno), content))
    return out


def _companion_timeout_error(exc, term_count):
    """The tier named form of a companion search timeout, or None.

    The process wrapper composes its timeout message from the
    argument list alone, so it cannot name the tier that was being
    gathered or the remedy the skill text prescribes for a large
    change. A timeout raised by a companion search is reworded
    here, at the layer that knows both, in the same voice as the
    other refusals in this file. Any other failure keeps its own
    message and returns None.
    """
    marker = "command timed out after %d seconds" % (
        PROCESS_TIMEOUT_SECONDS
    )
    if marker not in str(exc):
        return None
    return GitError(
        "the companion search for tier T2 timed out after %d "
        "seconds while searching for %d gathered term%s in "
        "batches of at most %d, so no packet was built. Run "
        "with --tiers 0-1 to build the packet without the "
        "companion tier, then run again per area with the "
        "companion tier where depth is needed"
        % (
            PROCESS_TIMEOUT_SECONDS,
            term_count,
            "" if term_count == 1 else "s",
            MAX_BULK_SEARCH_TERMS,
        )
    )


def _run_companion_search(repo, head, args, term_count):
    """Run one companion search command through the pinned wrapper.

    A timeout on the search is reworded by the tier named helper
    above, so every companion search path surfaces the same
    failure in the same words with the gathered term count of
    the whole gathering, however the search was batched.
    """
    try:
        return run_git(
            repo, args, check=False,
            global_flags=["--attr-source=" + head],
        )
    except GitError as exc:
        timeout_error = _companion_timeout_error(exc, term_count)
        if timeout_error is not None:
            raise timeout_error from exc
        raise


def git_grep_lines(repo, head, term, fixed=True, term_count=None):
    """Return (path, line number, content) hits for a term at a head.

    Output is NUL delimited, so paths containing colons or spaces parse
    exactly. Terms are fixed strings by default, never patterns. The
    text flag makes the search read files the tree marks binary as
    text, so an attributes line cannot hide a caller from this tier
    and leave the section reporting that no call sites exist. The
    textconv refusal stands on the call as well, so the search reads
    the bytes the tree holds and never a driver rewriting of them.

    A fixed term is credited only with the lines it word matches
    under term_matches_line, the same reassignment the bulk search
    applies. Git reads a newline inside a pattern argument as a
    pattern separator, so an unfiltered per term search for a term
    carrying a newline, which a changed file stem can carry, would
    credit the whole term with lines that match only one fragment
    of it. A term carrying a newline can word match no single line
    at all, so it is answered without a search, and every other
    returned line is reassigned against the full term before it
    stands as a hit, so this path and the bulk path reach the same
    hits for every term shape.
    """
    if fixed and ("\n" in term or not term):
        return []
    args = ["grep", "--no-textconv", "--text", "-n", "-z", "-w",
            "-e", term, head]
    if fixed:
        args = ["grep", "--no-textconv", "--text", "-n", "-z", "-w",
                "-F", "-e", term, head]
    result = _run_companion_search(
        repo, head, args, 1 if term_count is None else term_count
    )
    if result.returncode not in (0, 1):
        # A search that failed is not a search that found nothing.
        # Returning no hits would let the tier report an absence
        # the run never established, inside a verified packet.
        raise GitError(
            "git grep failed with exit %d: %s"
            % (result.returncode, result.stderr.strip())
        )
    hits = parse_grep_z(result.stdout, head)
    if fixed:
        hits = [
            hit for hit in hits if term_matches_line(term, hit[2])
        ]
    return hits


def git_grep_bulk(repo, head, terms):
    """Return hits per term from batched searches over the whole tree.

    The companion tier once ran one whole tree search per changed
    function and per changed file stem, so its work grew with the
    product of the change size and the tree size. A bulk search
    that carries many terms at once, with each returned line
    handed to the terms it word matches, keeps the same hits in
    an order that matches the per term searches. The terms run in
    batches under MAX_BULK_SEARCH_TERMS rather than in one search
    however large the change grows, because the cost of a single
    search grows faster than its term count against the fixed per
    command limit, and its reassignment grows with the product of
    its candidate lines and its term count. Batching changes only
    the command shape. Each term stands in exactly one batch, a
    batch returns its lines in the same tree order the unbounded
    search returns them, and the reassignment tests each returned
    line against the full term, so the hits per term are the hits
    the unbounded search would have produced.
    """
    unique = sorted(set(terms))
    if not unique:
        return {}
    hits = {term: [] for term in unique}
    # Terms no line can word match are answered here, under the
    # same stated rule the per term search applies, rather than
    # being handed to the search program and discarded only
    # because the matcher cannot match across a line boundary.
    searchable = [
        term for term in unique if term and "\n" not in term
    ]
    if not searchable:
        return hits
    if len(searchable) == 1:
        hits[searchable[0]] = git_grep_lines(
            repo, head, searchable[0], term_count=len(unique)
        )
        return _merge_utf16_hits(repo, head, hits, searchable)
    batch_count = -(-len(searchable) // MAX_BULK_SEARCH_TERMS)
    if batch_count > 1:
        # A multi batch gather is the one run a user can wait
        # on without any other sign of life, so the run names
        # its size on stderr before the first batch starts.
        # The packet itself carries no word of this, because
        # the packet is a record of the change and not of the
        # run that gathered it.
        print(
            "recognitio: gathering companions in %d batches "
            "of at most %d terms each"
            % (batch_count, MAX_BULK_SEARCH_TERMS),
            file=sys.stderr,
        )
    for start in range(0, len(searchable), MAX_BULK_SEARCH_TERMS):
        batch = searchable[start:start + MAX_BULK_SEARCH_TERMS]
        if len(batch) == 1:
            hits[batch[0]] = git_grep_lines(
                repo, head, batch[0], term_count=len(unique)
            )
            continue
        args = ["grep", "--no-textconv", "--text", "-n", "-z", "-w", "-F"]
        for term in batch:
            args.extend(["-e", term])
        args.append(head)
        result = _run_companion_search(repo, head, args, len(unique))
        if result.returncode not in (0, 1):
            raise GitError(
                "git grep failed with exit %d: %s"
                % (result.returncode, result.stderr.strip())
            )
        # Candidate lines repeat across files, so the reassignment
        # of one distinct line is computed once per batch and
        # reused, which bounds this loop by the distinct candidate
        # lines of the batch rather than by its raw hit count. The
        # cache is per batch because the terms it is computed
        # against are the batch terms.
        matched_by_content = {}
        for path, lineno, content in parse_grep_z(result.stdout, head):
            matched = matched_by_content.get(content)
            if matched is None:
                matched = [
                    term for term in batch
                    if term_matches_line(term, content)
                ]
                matched_by_content[content] = matched
            for term in matched:
                hits[term].append((path, lineno, content))
    return _merge_utf16_hits(repo, head, hits, searchable)


def _merge_utf16_hits(repo, head, hits, terms):
    """Fold the UTF-16 carrier hits into the gathered hits.

    The UTF-16 scan runs once per gather rather than once per
    batch, so its cost does not grow with the batch count. Its
    hits merge by path and line, so a line the byte search also
    returned stands once in the per term order its path and line
    give it. The scan takes the head listing from the raising
    reader every other consumer of the listing takes, since the
    carrier evidence it folds in stands inside what the packet
    certifies. A listing that fails at this reading fails the
    run in the run voice, as it does on every other path. A
    failure inside the scan itself, on arguments the caller
    computed, still raises.
    """
    extra = utf16_companion_hits(
        repo, head, terms, tree_entries_at_head(repo, head)
    )
    for term, found in extra.items():
        if found:
            hits[term] = sorted(
                set(hits.get(term, [])) | set(found)
            )
    return hits


def tree_entries_at_head(repo, head):
    """The entries standing in the tree at a head, as tuples.

    Each tuple carries the mode, the object type, the object id
    and the path of one entry, read from the one recursive
    listing of the tree. The companion readers that walk the
    whole tree share this reader, so the listing is parsed in
    one place and a scope decision about modes is made once.

    A listing that fails raises in the run voice, under the rule
    the companion search states at its own spot. A search that
    failed is not a search that found nothing, and an empty
    listing returned in silence would narrow every reading the
    five consumers take from it, so no consumer can read a
    failure as the true tree.
    """
    result = run_git(
        repo, ["ls-tree", "-r", "-z", head], check=False,
        global_flags=["--attr-source=" + head],
    )
    if result.returncode != 0:
        raise GitError(
            "git ls-tree failed with exit %d: %s"
            % (result.returncode, result.stderr.strip())
        )
    entries = []
    for record in result.stdout.split("\0"):
        if not record.strip():
            continue
        meta, _, path = record.partition("\t")
        fields = meta.split()
        if len(fields) >= 3:
            entries.append((fields[0], fields[1], fields[2], path))
    return entries


class _BatchReader:
    """One buffered reader over the batch stream, with a stall bound.

    Every wait for more bytes from the stream carries the batch
    read bound, counted as a readiness wait on the stream itself,
    and the bytes are read from the stream descriptor, so no
    buffered layer stands between the wait and the read. A wait
    that expires kills the reading in the runner its timeout
    voice, naming the bound and the batch command, because a
    batch process stalled in the middle of a blob is a stalled
    child like any other. Where the host carries no readiness
    wait, the read stands as it always stood, a plain read on
    the descriptor.
    """

    def __init__(self, stream, argv):
        self.stream = stream
        self.argv = argv
        self.buffer = bytearray()
        self.at_eof = False

    def _fill(self):
        if select is not None:
            ready, _, _ = select.select(
                [self.stream], [], [], BATCH_READ_TIMEOUT_SECONDS
            )
            if not ready:
                raise GitError(
                    "command timed out after %d seconds: %s"
                    % (
                        BATCH_READ_TIMEOUT_SECONDS,
                        command_display(self.argv),
                    )
                )
        chunk = os.read(self.stream.fileno(), 65536)
        if chunk:
            self.buffer.extend(chunk)
        else:
            self.at_eof = True

    def read_line(self):
        """The next line of the stream, with its ending kept."""
        while True:
            mark = self.buffer.find(b"\n")
            if mark >= 0:
                line = bytes(self.buffer[:mark + 1])
                del self.buffer[:mark + 1]
                return line
            if self.at_eof:
                line = bytes(self.buffer)
                self.buffer.clear()
                return line
            self._fill()

    def read_exact(self, count):
        """Up to count bytes of the stream, short only at its end."""
        while len(self.buffer) < count and not self.at_eof:
            self._fill()
        take = bytes(self.buffer[:count])
        del self.buffer[:count]
        return take

    def discard(self, count):
        """Drop count bytes of the stream, reading only to count."""
        remaining = count
        while remaining > 0:
            if not self.buffer:
                if self.at_eof:
                    return
                self._fill()
                continue
            step = min(remaining, len(self.buffer))
            del self.buffer[:step]
            remaining -= step


def blob_bytes_batch(repo, wanted, limit=None):
    """The bytes of many blobs, read through one git process.

    The wanted map carries an object id for each key the caller
    wants back, and the result carries the bytes under the same
    keys, with a key absent when its object cannot be read. One
    cat-file batch process serves the whole map, so reading a
    tree of carriers costs one process rather than one process
    per file. A caller that needs only the head of each blob
    passes a limit, and each value then stands truncated at
    that many bytes with nothing more of the blob read, because
    the batch stream is drained by count alone.
    """
    found = {}
    if not wanted:
        return found
    argv = (
        ["git", "--no-pager", "--no-replace-objects",
         "--literal-pathspecs", "-C", str(repo)] + GIT_PIN
        + ["cat-file", "--batch"]
    )
    try:
        proc = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            env=scrubbed_child_env(),
        )
    except OSError:
        return found
    reader = _BatchReader(proc.stdout, argv)
    try:
        for key, oid in wanted.items():
            proc.stdin.write((oid + "\n").encode("utf-8"))
            proc.stdin.flush()
            header = reader.read_line().decode("utf-8", "replace").split()
            if len(header) < 3 or header[1] != "blob":
                if len(header) >= 2 and header[1] == "missing":
                    continue
                break
            try:
                size = int(header[2])
            except ValueError:
                break
            if limit is None:
                data = reader.read_exact(size)
                reader.read_exact(1)
                if len(data) == size:
                    found[key] = data
            else:
                take = min(size, limit)
                data = reader.read_exact(take)
                reader.discard(size - take + 1)
                if len(data) == take:
                    found[key] = data
    except (OSError, ValueError):
        pass
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.stdout.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=30)
        except Exception:
            proc.kill()
    return found


def utf16_companion_hits(repo, head, terms, head_entries=None):
    """Hits standing inside UTF-16 carriers at a head.

    The byte search the companion tier runs cannot match a plain
    term inside a file saved in UTF-16, because that form
   interleaves a NUL byte after every ASCII character, so a
    carrier in that form would read as carrying nothing and the
    sections would print their absence sentences over live
    evidence. Files are detected by the byte order mark git
    itself leaves visible, read through the reader,
    and their decoded lines are matched with the same word rule
    the byte search applies, so a hit is a hit by the same
    standard. The scan reads the first bytes of every regular
    file in the tree once through one batch process, because a
    byte order mark stands inside the first bytes a UTF-16
    writing tool emits, and a file whose first bytes carry
    mark costs that short read and no decode. A carrier whose
    mark stands is then read in full through the ordinary blob
    reader. A carrier written in UTF-16 with no mark is not
    read as UTF-16 anywhere in this tier, and the absence
    sentences the sections print are scoped to marked and
    plain carriers on that point in the skill reference.
    The head entries arrive from the caller in entry tuple
    form, the listing the merge helper already read, and the
    scan lists the tree itself only when none stand.
    """
    extra = {term: [] for term in terms}
    prefixes = {}
    wanted = {}
    entries = (
        head_entries
        if head_entries is not None
        else tree_entries_at_head(repo, head)
    )
    for mode, kind, oid, path in entries:
        if kind == "blob" and mode in ("100644", "100755"):
            wanted[path] = oid
    prefixes = blob_bytes_batch(repo, wanted, limit=7)
    for path, data in prefixes.items():
        if not (data.startswith(b"\xff\xfe")
                or data.startswith(b"\xfe\xff")):
            continue
        full = file_bytes(repo, head, path)
        if full is None:
            continue
        text = companion_read_text(full)
        if text is None:
            continue
        for lineno, line in enumerate(companion_lines(text), start=1):
            for term in terms:
                if term_matches_line(term, line):
                    extra[term].append((path, lineno, line))
    return extra


def is_test_path(path):
    name = Path(path).name
    parts = Path(path).parts
    return (
        name.startswith("test_")
        or name.endswith("_test.go")
        or ".test." in name
        or ".spec." in name
        or "tests" in parts
        or "test" in parts
    )


def source_entries(files):
    return [entry for entry in files if Path(entry["path"]).suffix in SOURCE_EXTS]


def companion_terms(files, functions_by_file, head_entries=()):
    """Every search term the companion tier needs, gathered once."""
    terms = []
    for entry in source_entries(files):
        # A stem is gathered in both of its Unicode normalisation
        # spellings, so a mention written in the other form is found
        # under the spelling it stands in, unless another file at
        # the head carries that name as its own stem, in which case
        # the gather keeps to the entry's own spelling. Function
        # names keep the single spelling their definition carries,
        # and the matcher still credits the other form where a line
        # carries it.
        terms.extend(own_spelling_stems(entry, head_entries))
        terms.extend(functions_by_file.get(entry["path"], []))
    return terms


def gitlinks_at_head(repo, head):
    """The gitlink paths standing in the tree at a head.

    A submodule holds its content in its own repository, and the
    companion search reads the reviewed tree alone, so a caller
    inside a submodule is outside the search rather than absent
    from it. The sections that print absence sentences name the
    gitlinks standing at the head beside the sentence, so the
    absence is scoped to the tree the search reads.
    """
    return [
        path
        for mode, _kind, _oid, path in tree_entries_at_head(repo, head)
        if mode == "160000"
    ]


def call_sites_section(repo, head, files, functions_by_file, notes,
                       hits_by_term=None, gitlinks=()):
    lines = []
    content_cache = {}
    if hits_by_term is None:
        hits_by_term = git_grep_bulk(
            repo, head, companion_terms(files, functions_by_file)
        )

    def context_block(path, lineno):
        if path not in content_cache:
            content_cache[path] = show_companion_file(repo, head, path)
        content = content_cache[path]
        if content is None:
            return None, False
        rows = companion_lines(content)
        start = max(1, lineno - 1)
        end = min(len(rows), lineno + 1)
        block = []
        for number in range(start, end + 1):
            block.append("%s:%d: %s" % (display_path(path), number, rows[number - 1]))
        text = "\n".join(block)
        # The block is judged the way the assembly reading
        # judges the packet, over the text as it would ship.
        # The packet builder names a raw NUL before the reading
        # runs, so a named NUL is showable here as it is there,
        # and the newline the assembly sets after the block
        # completes any carriage return the last row carries.
        judged = sanitize_packet_text(text) + "\n"
        if terminal_control_character(judged) is not None:
            return None, True
        return text, False

    for entry in source_entries(files):
        path = entry["path"]
        for name in functions_by_file.get(path, []):
            hits = [
                hit for hit in hits_by_term.get(name, []) if hit[0] != path
            ]
            lines.append("### Call sites for %s in %s" % (name, display_path(path)))
            lines.append("")
            if not hits:
                lines.append(
                    "No call sites found outside the changed file."
                )
                if gitlinks:
                    lines.append(
                        "The search reads the reviewed tree alone. "
                        "Submodule content under %s stands outside "
                        "it and was not searched."
                        % ", ".join(
                            display_path(item) for item in gitlinks
                        )
                    )
                lines.append("")
                continue
            shown = hits[:MAX_CALL_SITES_PER_FUNCTION]
            if len(hits) > len(shown):
                notes.append(
                    "call sites for %s capped at %d of %d"
                    % (name, len(shown), len(hits))
                )
            lines.append("```")
            dropped = 0
            dropped_paths = []
            unshowable = 0
            unshowable_paths = []
            for hit_path, hit_line, _content in shown:
                block, unshowable_hit = context_block(
                    hit_path, hit_line
                )
                if block:
                    lines.append(block)
                    lines.append("")
                elif unshowable_hit:
                    unshowable += 1
                    if hit_path not in unshowable_paths:
                        unshowable_paths.append(hit_path)
                else:
                    dropped += 1
                    if hit_path not in dropped_paths:
                        dropped_paths.append(hit_path)
            lines.append("```")
            lines.append("")
            if dropped:
                notes.append(
                    "call site contexts in %s could not be read and "
                    "were not shown for %d of %d shown hits"
                    % (
                        ", ".join(
                            display_path(item) for item in dropped_paths
                        ),
                        dropped,
                        len(shown),
                    )
                )
            if unshowable:
                notes.append(
                    "call site contexts in %s carry a terminal "
                    "control character and were not shown for "
                    "%d of %d shown hits"
                    % (
                        ", ".join(
                            display_path(item)
                            for item in unshowable_paths
                        ),
                        unshowable,
                        len(shown),
                    )
                )
    return lines


def imports_section(repo, head, files, notes):
    lines = []
    lines.append("### Imports of the changed files")
    lines.append("")
    any_imports = False
    for entry in source_entries(files):
        path = entry["path"]
        if entry["status"] == "deleted":
            continue
        pattern = IMPORT_PATTERNS.get(Path(path).suffix)
        if pattern is None:
            continue
        content = show_companion_file(repo, head, path)
        if content is None:
            continue
        in_go_block = False
        found = []
        for number, row in enumerate(companion_lines(content), start=1):
            stripped = row.strip()
            if Path(path).suffix == ".go":
                if stripped.startswith("import ("):
                    in_go_block = True
                    continue
                if in_go_block and stripped == ")":
                    in_go_block = False
                    continue
                if in_go_block or pattern.match(row):
                    found.append((number, stripped))
            elif pattern.match(row):
                found.append((number, stripped))
        if not found:
            continue
        any_imports = True
        shown = found[:MAX_IMPORT_LINES_PER_FILE]
        if len(found) > len(shown):
            notes.append(
                "imports of %s capped at %d of %d"
                % (display_path(path), len(shown), len(found))
            )
        lines.append("#### %s" % display_path(path))
        lines.append("")
        lines.append("```")
        for number, row in shown:
            lines.append("%d: %s" % (number, row))
        lines.append("```")
        lines.append("")
    if not any_imports:
        lines.append("No import lines were found in the changed source files.")
        lines.append("")
    return lines


def _probe_defines(probe, name):
    """Whether one masked line defines the name.

    The probe is a line whose string and comment spans the
    caller has already masked, read under the definition
    patterns with the export prefix stripped. Both definition
    readings, the single line reading and the in context
    reading over a whole file, judge through this one shape.
    """
    probe = _DEFINITION_PREFIX_RE.sub("", probe, count=1)
    for pattern in FUNC_PATTERNS:
        match = pattern.match(probe)
        if match and match.group(1) == name:
            return True
    match = CLASS_PATTERN.match(probe)
    return bool(match and match.group(1) == name)


def line_defines(line, name, path=None):
    return _probe_defines(
        _mask_spans_for_names(line.strip(), path), name
    )


def _masked_file_lines(repo, head, path):
    """The lines of one head file with their spans masked, or None.

    The definitions reading judges a hit line in the context
    of its file, so a definition shaped line standing inside a
    string or a block comment the file opened earlier stands
    masked on its line and is credited to nothing. The mask
    walks the file's lines under one span state, in the order
    the name gathering walks the lines of a chunk. A file that
    does not read as text at the head hands back None, and the
    reading falls back to judging the hit line on its own
    text, the byte reader's named failure shape standing as
    the reason a carrier file keeps the single line judgement.
    """
    content = show_file(repo, head, path)
    if content is None:
        return None
    state = {"quote": None, "block": None}
    return [
        _mask_spans_for_names(line.strip(), path, state)
        for line in content.split("\n")
    ]


def definitions_section(repo, head, files, functions_by_file, notes,
                        hits_by_term=None, gitlinks=()):
    lines = []
    lines.append("### Definitions of changed names elsewhere")
    lines.append("")
    changed_paths = {entry["path"] for entry in files}
    if hits_by_term is None:
        hits_by_term = git_grep_bulk(
            repo, head, companion_terms(files, functions_by_file)
        )
    any_found = False
    masked_by_path = {}
    for entry in source_entries(files):
        for name in functions_by_file.get(entry["path"], []):
            # One search per name replaces the five prefix searches
            # this section once ran. A line that defines the name
            # carries the name as a word, so the name search returns
            # every candidate the prefix searches could return, and
            # the definition check below keeps the same lines. The
            # check judges the hit line in the context of its
            # file, its spans masked across the file's lines, so a
            # definition shaped line standing inside a string or a
            # block comment the file opened earlier is no
            # definition. A hit file that does not read as text
            # keeps the single line judgement.
            hits = []
            for hit in hits_by_term.get(name, []):
                if hit[0] in changed_paths:
                    continue
                if hit[0] not in masked_by_path:
                    masked_by_path[hit[0]] = _masked_file_lines(
                        repo, head, hit[0]
                    )
                masked = masked_by_path[hit[0]]
                if masked is not None and 1 <= hit[1] <= len(masked):
                    defines = _probe_defines(masked[hit[1] - 1], name)
                else:
                    defines = line_defines(hit[2], name, hit[0])
                if defines:
                    hits.append(hit)
            hits = sorted(set(hits))
            if not hits:
                continue
            any_found = True
            shown = hits[:MAX_DEFINITIONS_PER_NAME]
            if len(hits) > len(shown):
                notes.append(
                    "definitions of %s capped at %d of %d"
                    % (name, len(shown), len(hits))
                )
            lines.append("#### %s" % name)
            lines.append("")
            lines.append("```")
            for hit_path, hit_line, content in shown:
                lines.append("%s:%d: %s" % (display_path(hit_path), hit_line, content.strip()))
            lines.append("```")
            lines.append("")
    if not any_found:
        lines.append(
            "No definitions of the changed names were found outside the "
            "changed files."
        )
        if gitlinks:
            lines.append(
                "The search reads the reviewed tree alone. Submodule "
                "content under %s stands outside it and was not "
                "searched."
                % ", ".join(display_path(item) for item in gitlinks)
            )
        lines.append("")
    return lines


def test_files_section(repo, head, files, functions_by_file, notes,
                       hits_by_term=None, gitlinks=()):
    lines = []
    test_hits = {}
    changed_paths = [entry["path"] for entry in files]
    if hits_by_term is None:
        hits_by_term = git_grep_bulk(
            repo, head, companion_terms(files, functions_by_file)
        )
    for entry in source_entries(files):
        # The stem stands under both of its normalisation
        # spellings in the gathered hits, and a hit under either
        # spelling is evidence about the one stem, as the gather
        # in companion_stems states.
        terms = list(own_spelling_stems(
            entry,
            [entry_path[3] for entry_path
             in tree_entries_at_head(repo, head)],
        ))
        terms.extend(functions_by_file.get(entry["path"], []))
        for term in terms:
            for hit_path, hit_line, content in hits_by_term.get(term, []):
                if is_test_path(hit_path) and hit_path not in changed_paths:
                    # One line is one piece of evidence however many
                    # of the terms match it. Hits are deduped by path
                    # and line here, before the cap below applies, so
                    # the cap and its note count distinct lines and a
                    # line that matches several terms cannot crowd
                    # distinct lines out of the section. The section
                    # sorts each file's hits before display, so a set
                    # per file loses no ordering and membership stays
                    # constant time however many lines match.
                    test_hits.setdefault(hit_path, set()).add(
                        (hit_line, content)
                    )
    lines.append("### Test files that mention the changed code")
    lines.append("")
    if not test_hits:
        lines.append("No test files mention the changed modules or functions.")
        if gitlinks:
            lines.append(
                "The search reads the reviewed tree alone. Submodule "
                "content under %s stands outside it and was not "
                "searched."
                % ", ".join(display_path(item) for item in gitlinks)
            )
        lines.append("")
        return lines
    test_paths = sorted(test_hits)
    if len(test_paths) > MAX_TEST_FILES:
        notes.append(
            "test files capped at %d of %d" % (MAX_TEST_FILES, len(test_paths))
        )
        test_paths = test_paths[:MAX_TEST_FILES]
    for test_path in test_paths:
        hits = sorted(test_hits[test_path])
        lines.append("#### %s" % display_path(test_path))
        lines.append("")
        shown = hits[:MAX_MATCH_LINES_PER_TEST_FILE]
        if len(hits) > len(shown):
            notes.append(
                "matches in %s capped at %d of %d"
                % (display_path(test_path), len(shown), len(hits))
            )
        lines.append("```")
        for hit_line, content in shown:
            lines.append("%d: %s" % (hit_line, content))
        lines.append("```")
        lines.append("")
    return lines


def build_t2(repo, head, files, functions_by_file):
    """Return the T2 text, its cap notes, and its source file count."""
    lines = []
    lines.append("## T2 Companions")
    lines.append("")
    lines.append(
        "Call sites, imports, definitions and test files found by "
        "deterministic search at the head revision."
    )
    lines.append("")
    notes = []
    sources = source_entries(files)
    lines.append(
        "The searches in this tier read marked and plain text carriers "
        "alone, and an absence the sections below print stands under "
        "that scope."
    )
    lines.append("")
    skipped_binary = [
        entry["path"] for entry in sources
        if entry.get("binary")
        and not functions_by_file.get(entry["path"])
    ]
    if skipped_binary:
        lines.append("### Call sites for the changed names")
        lines.append("")
        for path in skipped_binary:
            lines.append(
                "%s stands marked binary in the change, so no names "
                "were gathered from it and no call sites stand for "
                "its names." % display_path(path)
            )
        lines.append("")
    if not sources:
        lines.append("No changed source files, so no companions were gathered.")
        lines.append("")
        return sanitize_packet_text(
            mask_credential_text("\n".join(lines))
        ), notes, 0
    head_paths = [
        entry[3] for entry in tree_entries_at_head(repo, head)
    ]
    hits_by_term = git_grep_bulk(
        repo, head, companion_terms(files, functions_by_file, head_paths)
    )
    gitlinks = gitlinks_at_head(repo, head)
    lines.extend(call_sites_section(
        repo, head, files, functions_by_file, notes, hits_by_term,
        gitlinks,
    ))
    lines.extend(imports_section(repo, head, files, notes))
    lines.extend(
        definitions_section(
            repo, head, files, functions_by_file, notes, hits_by_term,
            gitlinks,
        )
    )
    lines.extend(test_files_section(
        repo, head, files, functions_by_file, notes, hits_by_term,
        gitlinks,
    ))
    lines.extend(render_notes(notes))
    return sanitize_packet_text(
        mask_credential_text("\n".join(lines))
    ), notes, len(sources)


def find_function_span(content_lines, name, path):
    start = None
    for index, line in enumerate(content_lines):
        probe = _DEFINITION_PREFIX_RE.sub("", line.strip(), count=1)
        for pattern in FUNC_PATTERNS:
            match = pattern.match(probe)
            if match and match.group(1) == name:
                start = index
                break
        if start is not None:
            break
    if start is None:
        return None
    suffix = Path(path).suffix
    if suffix == ".py":
        indent = len(content_lines[start]) - len(content_lines[start].lstrip())
        end = len(content_lines)
        for index in range(start + 1, len(content_lines)):
            line = content_lines[index]
            if line.strip() and (len(line) - len(line.lstrip())) <= indent and \
                    (line.lstrip().startswith("def ") or line.lstrip().startswith("class ")):
                end = index
                break
        return (start + 1, end)
    depth = 0
    seen_brace = False
    for index in range(start, len(content_lines)):
        depth += content_lines[index].count("{") - content_lines[index].count("}")
        if "{" in content_lines[index]:
            seen_brace = True
        if seen_brace and depth <= 0:
            return (start + 1, index + 1)
    return (start + 1, min(len(content_lines), start + 40))


def top_history_files(files, stats):
    ranked = sorted(
        files,
        key=lambda e: stats.get(e["path"], (0, 0))[0]
        + stats.get(e["path"], (0, 0))[1],
        reverse=True,
    )
    return [e for e in ranked if e["status"] != "deleted"][:MAX_HISTORY_FILES]


def blame_git_dir(repo):
    """The absolute git directory of the repo, or None when unread.

    The blame reader runs against the git directory directly, so
    it needs the directory as a path of its own rather than as a
    working tree spelling.
    """
    result = run_git(
        repo, ["rev-parse", "--absolute-git-dir"], check=False
    )
    if result.returncode != 0:
        return None
    text = result.stdout.strip()
    return text or None


def run_blame(repo, git_dir, head, start, end, path):
    """One blame reading with its attribution sources confined.

    Blame applies a mailmap and an ignore revs file by default,
    and both can sit outside the change under review. A mailmap
    file named by clone configuration and a mailmap file standing
    untracked in the working tree rewrite the credited author,
    and a clone configuration ignore revs file moves the credit
    to a different commit, all with no trace in the packet. The
    reading therefore runs against the git directory from outside
    the working tree, where no untracked working tree mailmap is
    read, with the configuration mailmap file switched off, with
    the mailmap blob pinned to the mailmap file the reviewed
    head itself carries, which is reviewed content and stays in
    force, and with the ignore revs list cleared by the empty
    file name the blame flag provides for that clearing. When
    the git directory cannot be resolved the reading falls back
    to the ordinary wrapper with the same flag and file pins the
    wrapper can carry.
    """
    args = (
        ["blame", "--porcelain"] + DIFF_FLAGS
        + ["--ignore-revs-file", "",
           "-L", "%d,%d" % (start, end), head, "--", path]
    )
    if git_dir is None:
        return run_git(
            repo, args, check=False,
            global_flags=["-c", "mailmap.file="],
        )
    argv = (
        ["git", "--no-pager", "--no-replace-objects",
         "--literal-pathspecs", "--git-dir", git_dir,
         "--attr-source=" + head]
        + GIT_PIN
        + ["-c", "mailmap.file=",
           "-c", "mailmap.blob=" + head + ":.mailmap"]
        + args
    )
    return run_argv(argv, git_dir, False, "git blame")


def blame_section(repo, head, top_files, ranges_by_file, notes):
    lines = []
    lines.append("### Blame summary for changed ranges")
    lines.append("")
    range_count = 0
    # The note the cap below appends names the total it cuts
    # from, counted over the same files the section walks.
    total_ranges = sum(
        len(ranges_by_file.get(entry["path"], []))
        for entry in top_files
    )
    git_dir = blame_git_dir(repo)
    for entry in top_files:
        path = entry["path"]
        ranges = ranges_by_file.get(path, [])
        if not ranges:
            continue
        tally = {}
        failed_ranges = 0
        for start, end in ranges:
            if range_count >= MAX_BLAME_RANGES:
                ranges_note = (
                    "blame ranges capped at %d of %d"
                    % (MAX_BLAME_RANGES, total_ranges)
                )
                if ranges_note not in notes:
                    notes.append(ranges_note)
                break
            range_count += 1
            result = run_blame(repo, git_dir, head, start, end, path)
            if result.returncode != 0:
                failed_ranges += 1
                continue
            pending_sha = None
            pending_count = 0
            for row in result.stdout.splitlines():
                header = re.match(r"^([0-9a-f]{40}) \d+ \d+ (\d+)$", row)
                if header:
                    pending_sha = header.group(1)[:8]
                    pending_count = int(header.group(2))
                elif row.startswith("author ") and pending_sha is not None:
                    key = (row[len("author "):], pending_sha)
                    tally[key] = tally.get(key, 0) + pending_count
                    pending_sha = None
        lines.append("#### %s" % display_path(path))
        lines.append("")
        if failed_ranges and failed_ranges == len(ranges):
            lines.append(
                "Blame is unavailable for the changed ranges of "
                "this file, so no blame summary was gathered."
            )
            lines.append("")
            continue
        if failed_ranges:
            notes.append(
                "blame readings for %s failed for %d of %d ranges"
                % (display_path(path), failed_ranges, len(ranges))
            )
        if not tally:
            lines.append("No blame data for the changed ranges.")
            lines.append("")
            continue
        summary = sorted(tally.items(), key=lambda item: -item[1])
        if len(summary) > MAX_BLAME_SUMMARY_LINES:
            notes.append(
                "blame summary for %s capped at %d of %d entries"
                % (
                    display_path(path), MAX_BLAME_SUMMARY_LINES,
                    len(summary),
                )
            )
            summary = summary[:MAX_BLAME_SUMMARY_LINES]
        lines.append("```")
        for (author, sha), count in summary:
            lines.append("%s %s lines %d" % (author, sha, count))
        lines.append("```")
        lines.append("")
    return lines


# The extended header lines a line history entry can carry
# between its diff --git line and its --- line, in the shapes
# the line history reader emits. A range diff entry can carry
# further shapes such as the similarity and rename lines of a
# rename or copy entry, and the line history reader prints
# none of those, so the set below holds the shapes this
# reader can meet and no others. The line history reader
# below judges these lines by shape alone and only inside
# that header block, so a hunk body line that happens to read
# the same way stands untouched because every hunk body line
# carries its diff marker and the header block ends at the
# --- line.
LOG_L_HEADER_LINE = re.compile(
    r"^(index [0-9a-f]+\.\.[0-9a-f]+( [0-9]+)?"
    r"|new file mode [0-9]+"
    r"|deleted file mode [0-9]+"
    r"|old mode [0-9]+"
    r"|new mode [0-9]+)$"
)


HUNK_HEADER_LINE = re.compile(
    r"^(@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@)(?: .*)?$"
)


def canonical_history_text(text):
    """Drop the extended diff headers from line history output.

    Older git builds printed a line history diff with no extended
    header lines at all, because the line history reader used its
    own output path and that path never emitted them. Git 2.54
    reworked the reader onto the standard diff pipeline, and from
    that release the same command prints the index line and the
    file mode lines of every entry and the function name tail on
    its hunk headers, so one packet built under two git releases
    differed in those lines alone and the shipped packets failed
    their own regeneration check on the newer git while passing
    on the older one. The packet shape cannot rest on which git
    release happens to run, so the history text is canonicalised
    here to the shape with no extended headers and no hunk header
    tails, the shape every shipped packet already carries. The
    blob hashes and modes those lines record stand in the change
    tier of the same packet, read from the range diff itself, so
    no evidence leaves the packet. Only lines inside a diff
    header block are judged for the header drop, and the block
    runs from a diff --git line to the --- line that closes it.
    A hunk header line is judged by its own shape alone, because
    every hunk body line carries its diff marker and cannot
    stand at the head of a line in that shape. The text is split
    on the newline character alone, so a carriage return or a
    form feed inside a body line stands as content there and
    never as a line break the canonicalisation invents.
    """
    out = []
    in_header = False
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    for line in lines:
        if line.startswith("diff --git "):
            in_header = True
            out.append(line)
            continue
        if line.startswith("commit "):
            in_header = False
            out.append(line)
            continue
        if in_header and line.startswith("--- "):
            in_header = False
            out.append(line)
            continue
        if in_header and LOG_L_HEADER_LINE.match(line):
            continue
        hunk = HUNK_HEADER_LINE.match(line)
        if hunk is not None:
            in_header = False
            out.append(hunk.group(1))
            continue
        out.append(line)
    return "\n".join(out)


# Three patterns in this part of the file restate the one hunk
# header grammar for three readers with different tail needs.
# HUNK_HEADER_LINE above serves the canonicalisation pass and
# tolerates a tail because stripping that tail is its work.
# HISTORY_HUNK_LINE below serves the anchoring pass and admits
# no tail because its input already stands canonicalised.
# DIFF_HUNK_START further below serves the deletion evidence
# reader over a raw commit diff and matches a prefix because
# that diff is never canonicalised. A grammar change lands in
# all three or in none.
HISTORY_HUNK_LINE = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+(?:,\d+)?) @@$"
)
ENTRY_COMMIT_LINE = re.compile(r"^commit ([0-9a-f]+)(?: |$)")
DIFF_HUNK_START = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@"
)


def commit_deleted_lines(repo, commit, path):
    """Map the old line numbers one commit deletes in one file.

    The map reads the commit against its parent under a zero
    context diff, so every deleted line stands in it under its
    own old line number. A commit with no parent gives an
    empty map, and a file the commit does not touch gives an
    empty map through a diff that reads it and finds nothing,
    and a caller that needs a deletion at one named line then
    finds none and leaves its text alone. A diff reading that
    fails on a commit that stands with a parent raises
    instead, because a failure folded into the empty map
    would leave history text unanchored in silence and the
    packet would carry no word that a reading failed. Every
    line opening with a minus
    sign while a hunk stands open counts as a deletion, with
    no exception for a line that opens with three minus signs.
    The file header line of the diff reads that way too, and
    it stands before the first hunk while the line counter
    still stands unset, so it never reaches the count. A
    deleted content line that itself opens with two hyphens
    renders with three and counts like any other deletion,
    because comment lines in several languages open with two
    hyphens and their deletion is evidence like any other.
    """
    standing = run_git(
        repo, ["rev-parse", "--verify", commit + "^{commit}"],
        check=False,
    )
    if standing.returncode != 0:
        raise GitError(
            "git could not read commit %s for the deleted lines "
            "of %s, so its history cannot be anchored" % (commit, path)
        )
    parent = run_git(
        repo, ["rev-parse", "--verify", commit + "^"], check=False
    )
    if parent.returncode != 0:
        return {}
    result = run_git(
        repo,
        ["diff", "--histogram", "-U0"] + DIFF_FLAGS
        + [commit + "^", commit, "--", path],
        check=False,
        global_flags=["--attr-source=" + commit],
    )
    if result.returncode != 0:
        raise GitError(
            "git diff for the deleted lines of %s in commit %s "
            "failed, so its history cannot be anchored"
            % (path, commit)
        )
    deleted = {}
    old_lineno = None
    for line in result.stdout.split("\n"):
        hunk = DIFF_HUNK_START.match(line)
        if hunk is not None:
            old_lineno = int(hunk.group(1))
            continue
        if old_lineno is None:
            continue
        if line.startswith("-"):
            deleted[old_lineno] = line[1:]
            old_lineno += 1
        elif line.startswith(" "):
            old_lineno += 1
    return deleted


FULL_COMMIT_ID = re.compile(r"^[0-9a-f]{40}$")
NAME_STATUS_TOKEN = re.compile(r"^[A-Z][0-9]{0,3}$")


def follow_file_names(repo, start, path):
    """Map each commit that touched one file to the names it held.

    The walk follows renames backward from the newest history
    entry, so every commit in it maps to a pair of the name the
    file carried in the parent revision and the name it carries
    in that commit, with None standing for the parent name of
    the commit that created the file. A history entry for one
    commit speaks of the file under the names of its own time,
    and a file renamed after the entry was written answers to
    its current name nowhere inside that entry, so evidence
    about the entry must be read under its own names or it
    reads as silence. A walk that fails or finds nothing gives
    an empty map, and the caller then falls back to the current
    name for every entry, which is the pre rename behaviour.
    """
    result = run_git(
        repo,
        ["log", "--follow", "--name-status", "-z",
         "--format=%H", start, "--", path],
        check=False,
    )
    if result.returncode != 0:
        return {}
    fields = result.stdout.split("\0")
    names = {}
    commit = None
    index = 0
    while index < len(fields):
        field = fields[index]
        index += 1
        if not field:
            continue
        token = field[1:] if field.startswith("\n") else field
        if FULL_COMMIT_ID.match(token):
            commit = token
            continue
        if commit is None or not NAME_STATUS_TOKEN.match(token):
            continue
        letter = token[0]
        if letter in ("R", "C"):
            if index + 1 >= len(fields):
                break
            names[commit] = (fields[index], fields[index + 1])
            index += 2
        else:
            if index >= len(fields):
                break
            if letter == "A":
                names[commit] = (None, fields[index])
            else:
                names[commit] = (fields[index], fields[index])
            index += 1
    return names


def anchor_history_insertions(repo, text, path):
    """Anchor a wrapped line hunk on the line the range came from.

    The standard diff pipeline prints a history entry whose new
    lines wrap one line the traced range already held without
    that held line. Where the wrapped line stands alone in its
    span the entry prints as a pure insertion with an old side
    count of zero, and where the span carries any line beyond
    the wrapped one, a trailing blank separator being enough,
    the entry prints as a hunk whose old side holds only the
    context lines of the span. The older line history reader
    anchored both shapes on that one held line, printing it as
    a deletion ahead of the added lines, so the two readers
    differ in the hunk header and in that one line whenever
    either shape appears. This pass restores the anchored
    shape only where two marks stand together. The line before
    the hunk old side, read from the parent revision of the
    file, must stand among the lines the hunk adds with its
    indentation set aside, because
    a held line that moved inside a new block in the same
    change carries new indentation. And that same line must
    stand deleted at its own old line number in the diff of
    the entry commit itself, which is the mark that the commit
    took the line out of its old place as the range moved. A
    line the commit merely kept, however often a new function
    beside it repeats its text, is context in that diff and
    never an anchor, and an empty line never counts as held.
    The restored deletion stands where the older reader
    printed it, ahead of every line the hunk body carries,
    because the held line is the earliest old line of the
    widened hunk. A pure insertion hunk must carry added lines
    alone, and a context bearing hunk must carry the context
    lines its old side counts, short only by the trailing
    context the caller strip can take from a hunk standing
    last in the text, and no deletion line, because a hunk
    that already carries a deletion already stands in the
    anchored shape. A pure insertion of lines
    the range never held, such as a wholly new function, keeps
    the count of zero on both git releases and stands untouched
    here. Both evidence reads run under the names the file
    carried at the entry itself, followed backward through any
    rename that landed after the entry, because under the
    current name the entry commit answers with silence and a
    wrap that predates a rename would stand unrestored.
    The input must already stand canonicalised by
    canonical_history_text, and the one caller in
    evolution_section passes it in that order.
    """
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    out = []
    commit = None
    parent_lines = None
    parent_read = False
    deleted = None
    names_by_commit = None
    entry_names = None
    index = 0
    while index < len(lines):
        line = lines[index]
        entry = ENTRY_COMMIT_LINE.match(line)
        if entry is not None:
            commit = entry.group(1)
            parent_lines = None
            parent_read = False
            deleted = None
            entry_names = None
            out.append(line)
            index += 1
            continue
        hunk = HISTORY_HUNK_LINE.match(line)
        if hunk is None or commit is None:
            out.append(line)
            index += 1
            continue
        start = int(hunk.group(1))
        old_count = (
            int(hunk.group(2)) if hunk.group(2) is not None else 1
        )
        new_spec = hunk.group(3)
        new_count = (
            int(new_spec.split(",")[1])
            if "," in new_spec
            else int(new_spec)
        )
        if start < 2:
            out.append(line)
            index += 1
            continue
        body = []
        scan = index + 1
        while scan < len(lines):
            row = lines[scan]
            if (
                row.startswith("@@ -")
                or row.startswith("diff --git ")
                or row.startswith("commit ")
            ):
                break
            body.append(row)
            scan += 1
        if entry_names is None:
            if names_by_commit is None:
                names_by_commit = follow_file_names(repo, commit, path)
            entry_names = (path, path)
            for full_id, pair in names_by_commit.items():
                if full_id.startswith(commit):
                    entry_names = pair
                    break
        added = [row[1:] for row in body if row.startswith("+")]
        context = [row for row in body if row.startswith(" ")]
        if old_count == 0:
            body_shape_holds = bool(body) and len(added) == len(body)
        else:
            # The caller strips trailing whitespace from the log
            # text as a whole, so a hunk standing last in the text
            # can arrive short of trailing context lines, and a
            # context line counts on both sides of the header, so
            # the shortfall is equal on both sides. Any other
            # shortfall means the body is not the shape it claims.
            old_deficit = old_count - len(context)
            new_deficit = new_count - (len(added) + len(context))
            body_shape_holds = (
                bool(added)
                and len(added) + len(context) == len(body)
                and old_deficit == new_deficit
                and 0 <= old_deficit
                and (old_deficit == 0 or scan >= len(lines))
            )
        if not body_shape_holds:
            out.append(line)
            index += 1
            continue
        if not parent_read:
            parent_read = True
            content = None
            if entry_names[0] is not None:
                content = show_file(repo, commit + "^", entry_names[0])
            if content is not None:
                parent_lines = content.split("\n")
        anchor = None
        if parent_lines is not None and start - 2 < len(parent_lines):
            candidate = parent_lines[start - 2]
            if candidate.strip() and any(
                row.strip() == candidate.strip() for row in added
            ):
                anchor = candidate
        if anchor is not None:
            if deleted is None:
                deleted = commit_deleted_lines(
                    repo, commit, entry_names[1] or entry_names[0]
                )
            if deleted.get(start - 1) != anchor:
                anchor = None
        if anchor is None:
            out.append(line)
            index += 1
            continue
        out.append(
            "@@ -%d,%d +%s @@" % (start - 1, old_count + 1, new_spec)
        )
        out.append("-" + anchor)
        index += 1
    return "\n".join(out)


def evolution_section(repo, head, top_files, functions_by_file, notes):
    lines = []
    lines.append("### Recent evolution of changed functions")
    lines.append("")
    # The eligible functions are gathered first, so the cap
    # below knows the total it cuts from and can state it in
    # its note, in the same shape its sibling cap notes carry.
    eligible = []
    for entry in top_files:
        path = entry["path"]
        content = show_file(repo, head, path)
        if content is None:
            continue
        content_lines = content.splitlines()
        for name in functions_by_file.get(path, []):
            span = find_function_span(content_lines, name, path)
            if span is None:
                continue
            eligible.append((entry, name, span))
    log_count = 0
    for entry, name, span in eligible:
        if log_count >= MAX_LOG_L_FUNCTIONS:
            break
        path = entry["path"]
        log_count += 1
        result = run_git(
            repo,
            ["log"] + DIFF_FLAGS
            + ["-L", "%d,%d:%s" % (span[0], span[1], path),
               "--format=commit %h %s", head],
            check=False,
            global_flags=["--attr-source=" + head],
        )
        lines.append("#### %s in %s" % (name, display_path(path)))
        lines.append("")
        if result.returncode != 0:
            lines.append(
                "History is unavailable for this function, so no "
                "history was gathered."
            )
            lines.append("")
            continue
        history_source = anchor_history_insertions(
            repo,
            canonical_history_text(result.stdout.rstrip()),
            path,
        )
        text, capped = cap_text(
            history_source,
            MAX_LOG_L_CHARS,
            "history for %s" % name, mark=False,
        )
        if capped:
            notes.append(
                "history for %s capped at %d of %d"
                % (name, MAX_LOG_L_CHARS, len(history_source))
            )
        lines.append("```")
        lines.append(text)
        lines.append("```")
        lines.append("")
    if len(eligible) > MAX_LOG_L_FUNCTIONS:
        notes.append(
            "evolution functions capped at %d of %d"
            % (MAX_LOG_L_FUNCTIONS, len(eligible))
        )
    if log_count == 0:
        lines.append("No changed functions had traceable history.")
        lines.append("")
    return lines


def prior_prs(repo, paths):
    """List recent PRs touching the given paths, or None when unknown.

    Uses the GitHub CLI as metadata only. Any failure returns None and
    the caller degrades honestly instead of inventing history.
    """
    if shutil.which("gh") is None:
        return None
    try:
        view = run_cmd(
            repo,
            [
                "gh", "pr", "list", "--state", "all",
                "--limit", str(MAX_PRIOR_PR_LIST),
                "--json", "number,title,state,files",
            ],
        )
        data = json.loads(view.stdout)
        if not isinstance(data, list):
            return None
        wanted = set(paths)
        found = []
        for pr in data:
            if not isinstance(pr, dict):
                continue
            pr_files = {
                item.get("path")
                for item in pr.get("files") or []
                if isinstance(item, dict)
            }
            if pr_files & wanted:
                found.append({
                    "number": pr.get("number"),
                    "title": pr.get("title") or "",
                    "state": pr.get("state") or "",
                })
    except (GitError, json.JSONDecodeError, AttributeError, TypeError):
        # Metadata from the GitHub CLI is a convenience, never a
        # load bearing input. Any shape it arrives in that the code
        # cannot read degrades to the honest unavailable answer.
        return None
    return found


def prior_prs_section(repo, top_files):
    lines = []
    lines.append("### Prior pull requests touching these files")
    lines.append("")
    lines.append(
        "Scope of the lookup: the %d most changed files, checked "
        "against the %d most recent pull requests, with at most %d "
        "matches shown. A pull request outside that window is not "
        "reported here."
        % (MAX_HISTORY_FILES, MAX_PRIOR_PR_LIST, MAX_PRIOR_PRS)
    )
    lines.append("")
    lines.append(
        "The states in this list are a snapshot from the fetch "
        "that built this packet. They are not refreshed after "
        "that fetch and they are not a live claim about any "
        "pull request."
    )
    lines.append("")
    lines.append(PRIOR_PRS_CAVEAT)
    lines.append("")
    paths = [entry["path"] for entry in top_files]
    found = prior_prs(repo, paths) if paths else []
    if found is None:
        lines.append(
            "Prior pull requests are unavailable in this environment, "
            "so no pull request history was gathered."
        )
        lines.append("")
        return lines
    if not found:
        lines.append(
            "No earlier pull requests in the recent list touch these files."
        )
        lines.append("")
        return lines
    shown = found[:MAX_PRIOR_PRS]
    for pr in shown:
        lines.append(
            "- #%s %s (%s)" % (pr["number"], pr["title"], pr["state"].lower())
        )
    if len(found) > len(shown):
        lines.append(
            "Showing %d of %d matching pull requests."
            % (len(shown), len(found))
        )
    lines.append("")
    return lines


def build_t3(repo, head, files, stats, ranges_by_file, functions_by_file):
    """Return the T3 text, its cap notes, and its history file count."""
    lines = []
    lines.append("## T3 History")
    lines.append("")
    lines.append(
        "Names and claims in this tier are data read from the "
        "repository history. An author name is self asserted in "
        "the commit object that carries it and is not verified "
        "by this packet, and a commit subject that claims an "
        "approval or a passing check is an assertion by its "
        "author, not a finding of this packet."
    )
    lines.append("")
    notes = []
    top_files = top_history_files(files, stats)
    if not top_files:
        lines.append("No files with history to summarise.")
        lines.append("")
        return sanitize_packet_text(
            mask_credential_text("\n".join(lines))
        ), notes, 0
    lines.extend(blame_section(repo, head, top_files, ranges_by_file, notes))
    lines.extend(
        evolution_section(repo, head, top_files, functions_by_file, notes)
    )
    lines.extend(prior_prs_section(repo, top_files))
    lines.extend(render_notes(notes))
    return sanitize_packet_text(
        mask_credential_text("\n".join(lines))
    ), notes, len(top_files)


def normalize_finding_path(path):
    """The one spelling a findings path is accounted under.

    Many spellings name the same file as the plain spelling, so
    identity and verdicts share the plain spelling and one worry
    written in any of them counts once with one verdict. A leading
    or mid path dot segment names nothing, a doubled separator
    separates nothing extra, a backslash separates on the systems
    that write paths that way, and stray space around the path is
    not part of a file name. Case is left untouched, because two
    spellings that differ only in case can name two different
    files in one tree. The path is also folded to composed
    Unicode form, so a name written with combining marks counts
    as the file the tree holds in composed form. That fold can
    merge two files whose names differ only in normalisation
    form. Such a pair can coexist on a byte exact filesystem and
    a reviewer can barely tell the two apart, so the fold is the
    right trade and it is recorded here as a choice.
    """
    path = unicodedata.normalize("NFC", path)
    path = path.strip()
    path = path.replace("\\", "/")
    parts = [
        part for part in path.split("/")
        if part not in ("", ".")
    ]
    return "/".join(parts)


FINDINGS_FORMAT_VERSION = "1"


def split_findings_header(text):
    """The header a findings file opens with, as a dict.

    The header stands in comment lines above the findings and
    names the format version, the head of the packet the file
    was written for, and the since anchor of that run, in this
    shape.

        # recognitio-findings 1
        # packet-head: <full commit hash>
        # since: <full commit hash, or none>

    A file with no such lines returns an empty dict. The lines
    are comments to the line parser below, so a file carrying a
    header still parses as findings, and the header is the only
    place the references live.
    """
    header = {}
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("# recognitio-findings"):
            header["version"] = line[len("# recognitio-findings"):].strip()
        elif line.startswith("# packet-head:"):
            header["packet_head"] = line[len("# packet-head:"):].strip()
        elif line.startswith("# since:"):
            header["since"] = line[len("# since:"):].strip()
        elif line.startswith("#") or not line:
            continue
        else:
            break
    return header


def findings_header_problems(text, head, since):
    """Problems with a findings file header against one run.

    A findings file that carries findings must open with a
    header naming the packet head and the since anchor it was
    written for, and both must name this run. A file written
    for another packet, another head, or another anchor is a
    foreign file here, however plausible its lines look, and a
    file with no header at all names no run, so its findings
    cannot be told apart from a foreign file either. A file
    that carries a header is judged by it even when it carries
    no findings. A file with neither a header nor findings is
    an empty findings file and stands as one.
    """
    header = split_findings_header(text)
    findings = parse_findings(text)
    if not header:
        if findings:
            return [
                "the findings file carries no header naming the "
                "packet head and since anchor it was written for, "
                "so its findings cannot be tied to this run"
            ]
        return []
    problems = []
    if header.get("version") != FINDINGS_FORMAT_VERSION:
        problems.append(
            "the findings file header names format version %r, "
            "which this extractor does not read"
            % header.get("version")
        )
    if header.get("packet_head") != head:
        problems.append(
            "the findings file was written for packet head %s, "
            "which is not the head of this run %s"
            % (header.get("packet_head"), head)
        )
    wanted_since = since if since is not None else "none"
    if header.get("since") != wanted_since:
        problems.append(
            "the findings file was written for since anchor %s, "
            "which is not the since anchor of this run %s"
            % (header.get("since"), wanted_since)
        )
    return problems


def parse_findings(text):
    """Parse a findings file of one finding per line, anchored path:line."""
    findings = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = FINDING_RE.match(line)
        if not match:
            raise GitError(
                "findings line does not carry a path:line anchor: %r" % raw
            )
        findings.append({
            "path": normalize_finding_path(match.group(1)),
            "line": int(match.group(2)),
            "text": match.group(3),
        })
    return findings


def dedupe_findings(findings):
    """Drop repeated copies of one finding, keeping the first.

    A findings file is reviewer supplied input, and the same line
    can stand in it many times by accident or by padding. Counting
    each copy as its own finding inflates the summary, and a run of
    copies ahead of a distinct finding can push that finding past
    the accounting cap and out of the packet. Identity is the whole
    anchored entry, its path and line and text together.
    """
    seen = set()
    unique = []
    duplicates = 0
    for finding in findings:
        path = normalize_finding_path(finding["path"])
        if path != finding["path"]:
            # Keep the first object untouched when its spelling is
            # already plain, and account a dotted spelling under
            # the plain one so its verdict lookup shares it too.
            finding = dict(finding, path=path)
        key = (path, finding["line"], finding["text"])
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        unique.append(finding)
    return unique, duplicates


def _content_lines(data):
    """The lines of one file revision with line endings normalised.

    The bytes are decoded the way the packet decodes file text,
    split on line feeds, and a carriage return closing a line is
    dropped, so a line that only changed its ending compares
    equal to itself.
    """
    text = data.decode("utf-8", "surrogateescape")
    return [
        line[:-1] if line.endswith("\r") else line
        for line in text.split("\n")
    ]


def _unchanged_old_lines(old_lines, new_lines):
    """Old line numbers whose content survives in the new revision.

    The two revisions are matched line by line in order, so an
    old line counts as unchanged only when the same words stand
    at the matched position in the new revision.
    """
    matcher = difflib.SequenceMatcher(
        None, old_lines, new_lines, autojunk=False
    )
    unchanged = set()
    for tag, i1, i2, _j1, _j2 in matcher.get_opcodes():
        if tag == "equal":
            unchanged.update(range(i1 + 1, i2 + 1))
    return unchanged


def _content_changed_ranges(repo, since, head, entry, git_ranges):
    """Filter diff ranges to the lines whose content really changed.

    Hunk membership alone would mark a line changed when the
    interval only re-terminated it, as a rename that flips every
    line ending of a file does. The old side and the new side of
    the file are compared with line endings normalised away,
    and a range keeps only the old lines that no matching line
    survives for. When either side of the file cannot be read,
    the diff ranges stand as they are.
    """
    if entry["status"] == "deleted":
        return git_ranges
    old_data = file_bytes(
        repo, since, entry["old_path"] or entry["path"]
    )
    new_data = file_bytes(repo, head, entry["path"])
    if old_data is None or new_data is None:
        return git_ranges
    unchanged = _unchanged_old_lines(
        _content_lines(old_data), _content_lines(new_data)
    )
    in_hunks = set()
    for start, count in git_ranges:
        in_hunks.update(range(start, start + count))
    ranges = []
    for number in sorted(in_hunks - unchanged):
        if ranges and ranges[-1][0] + ranges[-1][1] == number:
            ranges[-1] = (ranges[-1][0], ranges[-1][1] + 1)
        else:
            ranges.append((number, 1))
    return ranges


def rereview_ranges(repo, since, head):
    """The diff ranges and tree listings one accounting runs over.

    Existence at either revision is read once, from a single
    listing of each tree, however many findings there are.
    Findings anchor at the since revision, so their paths are the
    paths the files carried there. The ranges are keyed by that
    side and the rename map remembers where each file moved, or
    every finding on a renamed file reads addressed because its
    old path is gone.
    """
    precise = run_git(
        repo,
        ["diff", "--histogram", "--find-renames", "--find-copies", "--find-copies-harder", "-U0"]
        + DIFF_FLAGS + [since, head],
        global_flags=["--attr-source=" + head],
    ).stdout
    status_text = run_git(
        repo, ["diff", "--name-status", "-z", "-M", "-C", "--find-copies-harder"] + DIFF_FLAGS
        + [since, head], global_flags=["--attr-source=" + head]
    ).stdout
    tree_text = run_git(
        repo, ["ls-tree", "-r", "-z", "--name-only", head]
    ).stdout
    head_paths = {
        normalize_finding_path(field)
        for field in tree_text.split("\0") if field
    }
    since_text = run_git(
        repo, ["ls-tree", "-r", "-z", "--name-only", since]
    ).stdout
    since_paths = {
        normalize_finding_path(field)
        for field in since_text.split("\0") if field
    }
    since_files = parse_name_status_z(status_text)
    chunks = pair_diff_chunks(since_files, split_diff(precise))
    ranges_by_path = {}
    moved_to = {}
    for entry in since_files:
        if entry["status"] == "copied":
            # A copied entry carries its source as its old path and
            # its chunk describes the delta between the source at
            # the previous revision and the copy at the head. Those
            # ranges are not edits to the source file, so a copy
            # writes no ranges under its source path and it never
            # overwrites the ranges the source file its own
            # modification wrote there.
            continue
        chunk = chunks.get(entry["path"], "")
        since_path = normalize_finding_path(
            entry["old_path"] or entry["path"]
        )
        ranges_by_path[since_path] = _content_changed_ranges(
            repo, since, head, entry, old_side_ranges(chunk)
        )
        if entry["status"] == "renamed":
            moved_to[since_path] = normalize_finding_path(entry["path"])
    return ranges_by_path, moved_to, head_paths, since_paths


def finding_verdict(finding, ranges_by_path, moved_to, head_paths,
                    since_paths):
    """The verdict for one finding and whether it counts addressed."""
    path = finding["path"]
    anchor = finding["line"]
    target = moved_to.get(path, path)
    if path not in since_paths and target not in head_paths \
            and path not in head_paths:
        # The path never existed at the previous reviewed
        # revision and it does not exist at the head either. A
        # mistyped or crafted path, a traversal path above
        # all, is not a file that went away. Counting it as
        # addressed would inflate the summary with work that
        # was never done, so it reads unaddressed in plain
        # words.
        return (
            "unaddressed, the file never existed at the previous "
            "reviewed revision or at the head"
        ), False
    if path not in since_paths:
        return (
            "unaddressed, the file did not exist at the previous "
            "reviewed revision, so no anchored line was reviewed then"
        ), False
    if target not in head_paths:
        return "addressed, the file is gone at the head", True
    for start, count in ranges_by_path.get(path, []):
        if count == 0:
            # A pure insertion touches no old side line. Its
            # start names the line before the inserted text.
            continue
        if start <= anchor <= start + count - 1:
            return "addressed, the anchored lines changed", True
    return "unaddressed, the anchored lines are unchanged", False


def findings_accounting(repo, diff_base, since, head, findings):
    """Mark each prior finding addressed or unaddressed.

    A finding counts as addressed when the file is gone at the head or
    when the content of the lines it anchors to changed between the
    previous reviewed head and this head. A change of line endings
    alone does not change the content of a line, so a finding on a
    line that was only re-terminated reads unaddressed. When the
    anchored lines survive that interval untouched, the finding is
    unaddressed.

    Repeated copies of one finding are removed before the cap is
    applied, so the summary counts unique findings and duplicates
    can never crowd a distinct finding out of the accounting. The
    accounting itself is capped like every other surface in the
    tool, and the section states both the dedupe and the cap.
    """
    findings, duplicates = dedupe_findings(findings)
    total_findings = len(findings)
    findings = findings[:MAX_FINDINGS_ACCOUNTED]
    ranges_by_path, moved_to, head_paths, since_paths = rereview_ranges(
        repo, since, head
    )
    lines = []
    lines.append("### Prior findings accounting")
    lines.append("")
    if duplicates:
        lines.append(
            "%d duplicate finding entries were removed before "
            "accounting, so every finding below is one unique "
            "anchored finding." % duplicates
        )
        lines.append("")
    addressed = 0
    for finding in findings:
        verdict, counted = finding_verdict(
            finding, ranges_by_path, moved_to, head_paths, since_paths
        )
        if counted:
            addressed += 1
        lines.append(
            "- %s:%d %s. %s"
            % (
                display_path(finding["path"]), finding["line"],
                finding["text"], verdict,
            )
        )
    lines.append("")
    lines.append(
        "Findings addressed: %d of %d. Findings unaddressed: %d."
        % (addressed, len(findings), len(findings) - addressed)
    )
    if total_findings > len(findings):
        lines.append(
            "Findings capped at %d of %d. The remaining findings were "
            "not accounted."
            % (MAX_FINDINGS_ACCOUNTED, total_findings)
        )
    lines.append("")
    return lines


# One line of range diff output. The two commit indexes stand at
# the two ends with the pairing mark between them, and a dash
# stands for the side whose range holds no commit to pair.
RANGE_DIFF_LINE_RE = re.compile(
    r"^\s*(\S+):\s+\S+\s+[<>=!]\s+(\S+):"
)


def build_rereview(repo, diff_base, head, since, findings,
                   findings_given=False):
    lines = []
    lines.append("## Re-review")
    lines.append("")
    lines.append("Previous reviewed revision: %s" % since)
    lines.append("")
    shared = run_git(repo, ["merge-base", since, head], check=False)
    if shared.returncode != 0 or not shared.stdout.strip():
        # The since ref shares no history with this change, so a
        # re-review against it would be fiction. Say so and stop. A
        # shared merge base is the test, not ancestry, because a
        # rebase or a force push leaves the previous reviewed head a
        # non ancestor while the two still share their history.
        lines.append(
            "The since ref %s is not an ancestor of the head and shares no "
            "usable history with this change, so no re-review accounting "
            "is possible against it. The tiers above cover the whole "
            "change, and nothing here claims otherwise." % since
        )
        lines.append("")
        return sanitize_packet_text(
            mask_credential_text("\n".join(lines))
        )
    commits = run_git(
        repo, ["log", "--oneline", "--reverse", "%s..%s" % (since, head)]
    ).stdout
    lines.append("### Commits since the previous review")
    lines.append("")
    lines.append("```")
    lines.append(commits.rstrip() if commits.strip() else "(none)")
    lines.append("```")
    lines.append("")
    lines.append("### Range diff against the previous review")
    lines.append("")
    # The range diff carries the same pins as every other diff. Its
    # inner diffs do not take the flags in every git version, so the
    # attributes are also read from the empty tree for this one
    # invocation. No attribute in the reviewed tree can then assign
    # a text conversion or an external driver to the inner diffs,
    # and the reviewed tree cannot rewrite its own re-review. The
    # creation factor is set to its maximum because pairing is the
    # point of the section. At the default factor a small commit,
    # a one line change above all, pairs with nothing and its inner
    # diff vanishes from the re-review entirely.
    result = run_git(
        repo,
        ["range-diff", "--creation-factor=100"] + DIFF_FLAGS
        + ["%s..%s" % (diff_base, since),
           "%s..%s" % (diff_base, head)],
        check=False,
        global_flags=["--attr-source=" + EMPTY_TREE],
    )
    lines.append("```")
    unpaired_only = False
    if result.returncode == 0 and result.stdout.strip():
        text, _capped = cap_text(
            result.stdout.rstrip(), MAX_RANGE_DIFF_CHARS, "range diff"
        )
        lines.append(text)
        # A range diff line pairs two commits or carries one
        # commit unpaired, with a dash standing where the other
        # range holds nothing for it. When every line stands
        # unpaired the raw listing alone reads as damage, so the
        # section says in plain words below that no commits pair.
        pairing_lines = [
            match for match in (
                RANGE_DIFF_LINE_RE.match(row)
                for row in text.splitlines()
            ) if match
        ]
        unpaired_only = bool(pairing_lines) and all(
            match.group(1) == "-" or match.group(2) == "-"
            for match in pairing_lines
        )
    else:
        # The fallback stat stands under the same pins as every
        # other diff reading, and its widths are pinned in its
        # argument list, because the width family has no working
        # config form a pin list could carry on the measured git.
        # The widths are the values
        # git itself defaults to away from a terminal, so a clean
        # reading is unchanged and a configured width in the
        # checking clone cannot reshape the fallback text.
        delta = run_git(
            repo,
            ["diff", "--histogram", "--stat", "--stat-width=80",
             "--stat-name-width=50", "--stat-graph-width=30"]
            + DIFF_FLAGS + ["%s...%s" % (since, head)],
            global_flags=["--attr-source=" + head],
        ).stdout
        lines.append(
            "Range diff was not available. Diff stat since the previous review:"
        )
        lines.append(delta.rstrip() if delta.strip() else "(no changes)")
    lines.append("```")
    lines.append("")
    if unpaired_only:
        lines.append(
            "No commits pair between the two ranges, so the "
            "listing above shows the commits of one range "
            "unpaired rather than matched against commits of "
            "the other."
        )
        lines.append("")
    if findings:
        lines.extend(
            findings_accounting(repo, diff_base, since, head, findings)
        )
    elif findings_given:
        # A findings file was supplied and held nothing. Say so, so
        # a reader can tell that case apart from no file at all.
        lines.append("### Prior findings accounting")
        lines.append("")
        lines.append(
            "A findings file was given for this run and it contained "
            "no findings, so there is nothing to account for."
        )
        lines.append("")
    # The commits since list and the range diff print commit
    # text and file text the change carries, so the whole
    # section stands masked like the tier returns.
    return sanitize_packet_text(
        mask_credential_text("\n".join(lines))
    )


def verify_counts(repo, diff_base, head, manifest_files):
    """Recount the change with separate git invocations.

    The recount repeats the fetch and the measurement, then also
    recounts added and deleted lines straight from the recount's own
    zero context diff. Returns a list of discrepancy strings. An empty
    list means the manifest matches the recount in files, statuses,
    old paths, hunks and lines.

    The boundary of this pass stands here because the verified
    flag rests on it. The pass compares the file set and, per
    file, the status and the old path and the hunks and the
    additions and the deletions, then the added and deleted
    totals, and the line counts counted from the recount diff
    body for files the recount does not mark binary. It does not
    compare the status code or the binary flag or the attribute
    text flag or the binary transition flag or the placeholder
    or the instruction file flag or the credential file flag.
    Those fields are held at the stamp, where the packet check
    recount compares every field of every record against a fresh
    record, so the checker recount is the field complete recount
    and this pass is the narrower one the run itself can make.
    """
    discrepancies = []
    change = fetch_change(repo, diff_base, head)
    enrich_files(repo, diff_base, head, change)
    recounted = change["files"]
    manifest_by_path = {entry["path"]: entry for entry in manifest_files}
    recounted_by_path = {entry["path"]: entry for entry in recounted}
    for path in sorted(set(manifest_by_path) - set(recounted_by_path)):
        discrepancies.append("file in manifest but not in recount: %s" % path)
    for path in sorted(set(recounted_by_path) - set(manifest_by_path)):
        discrepancies.append("file in recount but not in manifest: %s" % path)
    for path in sorted(set(manifest_by_path) & set(recounted_by_path)):
        mine = manifest_by_path[path]
        theirs = recounted_by_path[path]
        if mine["status"] != theirs["status"]:
            discrepancies.append(
                "status mismatch for %s: manifest %s, recount %s"
                % (path, mine["status"], theirs["status"])
            )
        if mine.get("old_path") != theirs.get("old_path"):
            discrepancies.append(
                "old path mismatch for %s: manifest %s, recount %s"
                % (path, mine.get("old_path"), theirs.get("old_path"))
            )
        if mine["hunks"] != theirs["hunks"]:
            discrepancies.append(
                "hunk count mismatch for %s: manifest %d, recount %d"
                % (path, mine["hunks"], theirs["hunks"])
            )
        if mine["additions"] != theirs["additions"] or \
                mine["deletions"] != theirs["deletions"]:
            discrepancies.append(
                "line count mismatch for %s: manifest +%d -%d, recount "
                "+%d -%d"
                % (
                    path,
                    mine["additions"],
                    mine["deletions"],
                    theirs["additions"],
                    theirs["deletions"],
                )
            )
        if not theirs["binary"]:
            # Attribute marked files take part like any other text
            # file. Their manifest counts come from numstat read with
            # the text flag, and this recount of the diff body is the
            # independent second way that must agree with them.
            counted = count_chunk_lines(
                change["precise_chunks"].get(path, "")
            )
            if counted != (mine["additions"], mine["deletions"]):
                discrepancies.append(
                    "recounted lines for %s disagree: manifest +%d -%d, "
                    "counted from the recount diff +%d -%d"
                    % (
                        path,
                        mine["additions"],
                        mine["deletions"],
                        counted[0],
                        counted[1],
                    )
                )
    manifest_adds = sum(e["additions"] for e in manifest_files)
    manifest_dels = sum(e["deletions"] for e in manifest_files)
    recount_adds = sum(e["additions"] for e in recounted)
    recount_dels = sum(e["deletions"] for e in recounted)
    if (manifest_adds, manifest_dels) != (recount_adds, recount_dels):
        discrepancies.append(
            "total line counts disagree: manifest +%d -%d, recount +%d -%d"
            % (manifest_adds, manifest_dels, recount_adds, recount_dels)
        )
    return discrepancies



def parse_tier_selection(text):
    """Parse a tier selector such as 0-3 or 0,1 into tier names."""
    if text is None:
        return {"T0", "T1", "T2", "T3"}
    selected = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            low_raw, high_raw = part.split("-", 1)
            if not (low_raw.isdigit() and high_raw.isdigit()):
                raise ValueError("tier range %r is not two numbers" % part)
            low, high = int(low_raw), int(high_raw)
            if low > high or low < 0 or high > 3:
                raise ValueError("tier range %r is outside 0-3" % part)
            for number in range(low, high + 1):
                selected.add("T%d" % number)
        elif part.isdigit() and 0 <= int(part) <= 3:
            selected.add("T%d" % int(part))
        else:
            raise ValueError("tier %r is not one of 0, 1, 2, 3" % part)
    if "T0" not in selected or "T1" not in selected:
        raise ValueError("T0 and T1 are always included in a packet")
    return selected


def tier_placeholder(tier, state):
    title = "## T2 Companions" if tier == "T2" else "## T3 History"
    if state == "dropped":
        body = (
            "Dropped under the token budget. The change in T1 is complete."
        )
        if tier == "T3":
            # The passage this tier would have carried stands
            # recorded in the manifest alone in this shape, so
            # the placeholder carries the passage caveat where
            # the passage itself would have stood.
            body = "%s\n\n%s" % (body, PRIOR_PRS_CAVEAT)
    else:
        body = "Not selected for this run. The change in T1 is complete."
    return "%s\n\n%s\n" % (title, body)


def render_receipt(budget, packet_estimate, tier_info, dropped,
                   verified, discrepancies, counts):
    """The closing receipt of the packet.

    The budget account stands under its own subheading as facts,
    then the recount prints the manifest counts it covered, the
    agreement, and the limit sentence last, so the final line of
    the packet states what verified does not mean.
    """
    lines = []
    lines.append("## Verification recount")
    lines.append("")
    lines.append("### Budget")
    lines.append("")
    lines.append(
        "Budget in tokens: %s"
        % (budget if budget is not None else "none set")
    )
    lines.append("")
    lines.append("Packet estimate in tokens: %d" % packet_estimate)
    lines.append("")
    for tier in ("T0", "T1", "T2", "T3"):
        info = tier_info[tier]
        if info["state"] == "included":
            lines.append(
                "%s included at about %d tokens across %d files"
                % (tier, info["estimated_tokens"], info["files"])
            )
        elif info["state"] == "dropped":
            lines.append(
                "%s dropped under the token budget. The full tier runs "
                "about %d tokens across %d files"
                % (tier, info["estimated_tokens"], info["files"])
            )
        else:
            lines.append("%s not selected for this run" % tier)
        lines.append("")
    if dropped:
        for item in dropped:
            lines.append(
                "Dropped %s because of the %s." % (item["tier"], item["reason"])
            )
            lines.append("")
    else:
        lines.append("No tier was dropped.")
        lines.append("")
    lines.append("### Recount")
    lines.append("")
    covered = (
        "The recount covered %s with their statuses and old paths, "
        "%s, and %s and %s"
        % (
            _counted(counts["files"], "file", "files"),
            _counted(counts["hunks"], "hunk", "hunks"),
            _counted(counts["additions"], "added line", "added lines"),
            _counted(counts["deletions"], "deleted line", "deleted lines"),
        )
    )
    if verified:
        lines.append("Recount passed")
        lines.append("")
        lines.append("A separate recount counted the change a second time")
        lines.append("")
        lines.append(covered)
        lines.append("")
        lines.append("The recount matches the manifest on every count")
        lines.append("")
        if not dropped and all(
            tier_info[tier]["state"] == "included"
            for tier in ("T0", "T1", "T2", "T3")
        ):
            lines.append("Every tier is included")
            lines.append("")
        lines.append(
            "Verified means this packet holds the whole change it names"
        )
        lines.append("")
    else:
        lines.append("Recount FAILED")
        lines.append("")
        lines.append(
            "This packet must not be reviewed as if it were whole"
        )
        lines.append("")
        lines.append(covered)
        lines.append("")
        lines.append("Discrepancies follow")
        lines.append("")
        for item in discrepancies:
            lines.append(
                "Missing or mismatched: %s"
                % item.replace("\n", "\\n").replace("\r", "\\r")
            )
            lines.append("")
    lines.append(
        "Verified does not mean the change is correct or safe"
    )
    lines.append("")
    return "\n".join(lines)


def base_manifest(argv):
    return {
        "extractor": "recognitio extract.py",
        "version": EXTRACTOR_VERSION,
        # The diff algorithm every count in the manifest was
        # read under, named on the face of the manifest so an
        # independent recount can pin the same setting rather
        # than rediscover the divergence default git settings
        # produce on churn heavy files.
        "diff_algorithm": "histogram",
        "command": ["extract.py"] + list(argv),
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }


def manifest_bytes(manifest):
    text = json.dumps(manifest, indent=2) + "\n"
    return text.encode("utf-8")


def budget_from_argv(argv):
    """The budget a run was given, read back from its own arguments.

    The last budget flag wins, the way the argument parser reads
    it. A value that is not an integer, or no flag at all, records
    as no budget, because a failure receipt must not invent the
    number it receipts.
    """
    budget = None
    items = list(argv)
    for index, item in enumerate(items):
        if item == "--budget" and index + 1 < len(items):
            try:
                budget = int(items[index + 1])
            except ValueError:
                budget = None
        elif item.startswith("--budget="):
            try:
                budget = int(item.split("=", 1)[1])
            except ValueError:
                budget = None
    return budget


def build_failure_manifest(argv, message, resolved=None, tiers=None,
                           budget_block=None):
    """The receipt a failed run leaves, specific about its own cause.

    The budget block records the budget the run was given, in the
    shape the manifest schema allows, and never the fixed none and
    zero the writer once hardcoded for every failure. When the
    caller measured the tiers before the run failed, the tier
    account it measured stands in the receipt as well, so a reader
    who keeps only the receipt can see what each tier would have
    cost. A caller that failed before any tier was measured leaves
    the tier account empty, because those costs were never known.
    The failure reason stands in the error field alone. The
    discrepancies list records recount disagreements on a packet
    the run built, and a failed run built none, so the list
    stands empty here instead of carrying a second copy of the
    error, which is the duplication the failure manifest bloat
    observation measured.
    """
    if budget_block is None:
        budget_block = {
            "budget_tokens": budget_from_argv(argv),
            "estimated_tokens": 0,
            "dropped": [],
        }
    manifest = base_manifest(argv)
    manifest.update({
        "mode": resolved["mode"] if resolved else None,
        "label": resolved["label"] if resolved else None,
        "base": resolved["base"] if resolved else None,
        "head": resolved["head"] if resolved else None,
        "merge_base": resolved["merge_base"] if resolved else None,
        "since": resolved["since"] if resolved else None,
        "files": [],
        "tiers": tiers if tiers is not None else {},
        "budget": budget_block,
        "cap_notes": [],
        "exclusions": [],
        "verified": False,
        "error": message,
        "discrepancies": [],
    })
    return manifest


class OutputRefusal(Exception):
    """The output location cannot be written, with the reason named."""


class OutputTarget:
    """One output directory, pinned once and written under a lock.

    The path is resolved a single time, before any input is read, so a
    link swapped while the run builds cannot redirect the writes to a
    different directory. The directory itself is opened once the run
    is ready to build and the descriptor is held for the rest of the
    run, so the writes land in the directory the run opened even if a
    path component above it is renamed afterwards. The finished pair
    is staged under temporary names inside that directory and renamed
    over the final names, so no reader can meet a torn file, and a
    link standing at a final name is replaced as a link rather than
    followed to a file outside the directory. An exclusive lock is
    held from the build to the publish on a lock file standing
    inside the directory itself, so a second run naming the same
    directory is refused instead of interleaving its writes with
    the first, and two runs launched with different temporary
    directory settings still meet at the one lock the directory
    itself carries. The lock file is removed when the run closes,
    so a finished directory holds the sealed pair alone.
    """

    LOCK_NAME = ".recognitio.lock"

    def __init__(self, pinned):
        self.path = pinned
        self.lock_fd = None
        self.dir_fd = None

    @staticmethod
    def _standing_matches_held(standing, held):
        """Whether a standing entry is the file a descriptor holds.

        The identity is the device and inode pair, so an entry
        that merely carries the name of a held file is not that
        file.
        """
        return (
            standing.st_ino == held.st_ino
            and standing.st_dev == held.st_dev
        )

    def _refuse_non_file_lock(self, mode):
        """Refuse a lock entry that is not a regular file, by kind."""
        if stat.S_ISLNK(mode):
            kind = "a symbolic link"
        elif stat.S_ISDIR(mode):
            kind = "a directory"
        elif stat.S_ISFIFO(mode):
            kind = "a FIFO"
        else:
            kind = "a special file"
        raise OutputRefusal(
            "cannot take the output lock for %s because the entry "
            "standing at the lock name %s is %s and not a regular "
            "file. Remove it or pick another output directory"
            % (self.path, self.LOCK_NAME, kind)
        )

    def _check_lock_entry_is_a_file(self):
        """Refuse before opening when the lock name holds no file.

        A FIFO standing at the lock name opens without blocking
        under O_RDWR, so it would be taken as the lock itself
        and removed when the run closes, and a symbolic link
        would be followed to a file outside the directory whose
        identity can never match the link itself. Naming the
        entry kind here refuses both shapes before either can
        happen, instead of adopting the one or reporting the
        other as a lock that keeps changing.
        """
        try:
            standing = os.stat(
                self.LOCK_NAME, dir_fd=self.dir_fd,
                follow_symlinks=False,
            )
        except OSError:
            return
        if not stat.S_ISREG(standing.st_mode):
            self._refuse_non_file_lock(standing.st_mode)

    def acquire_lock(self):
        if fcntl is None or self.lock_fd is not None:
            return
        self.open_dir()
        # The lock file is unlinked by the holder as it closes, so
        # a file a contender opened can be replaced under it. The
        # inode reading after the flock is what proves the lock
        # this run holds is the lock standing at the name now, and
        # a mismatch retries on the standing file instead of
        # holding a lock no other run can see.
        for _attempt in range(10):
            self._check_lock_entry_is_a_file()
            try:
                fd = os.open(
                    self.LOCK_NAME, os.O_CREAT | os.O_RDWR, 0o644,
                    dir_fd=self.dir_fd,
                )
            except OSError as exc:
                raise OutputRefusal(
                    "cannot take the output lock for %s because %s"
                    % (self.path, exc.strerror or exc)
                ) from exc
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                os.close(fd)
                raise OutputRefusal(
                    "another recognitio run is already writing to "
                    "the output directory %s. Wait for it to finish "
                    "or pick another output directory" % self.path
                )
            except OSError as exc:
                os.close(fd)
                raise OutputRefusal(
                    "cannot take the output lock for %s because %s"
                    % (self.path, exc.strerror or exc)
                ) from exc
            try:
                standing = os.stat(
                    self.LOCK_NAME, dir_fd=self.dir_fd,
                    follow_symlinks=False,
                )
                held = os.fstat(fd)
            except OSError:
                standing = None
                held = None
            if standing is not None and not stat.S_ISREG(
                standing.st_mode
            ):
                mode = standing.st_mode
                os.close(fd)
                self._refuse_non_file_lock(mode)
            if standing is not None and held is not None and (
                self._standing_matches_held(standing, held)
            ):
                self.lock_fd = fd
                return
            os.close(fd)
        raise OutputRefusal(
            "cannot take the output lock for %s because the lock "
            "file keeps changing under the run" % self.path
        )

    def _is_own_lock(self, entry):
        """Whether an entry is the lock file this run holds.

        The reading is by inode against the held descriptor, so
        a foreign entry standing under the lock name is not the
        lock and earns no exemption from the entry readings.
        """
        if entry != self.LOCK_NAME or self.lock_fd is None:
            return False
        try:
            standing = os.stat(
                entry, dir_fd=self.dir_fd, follow_symlinks=False
            )
            held = os.fstat(self.lock_fd)
        except OSError:
            return False
        return self._standing_matches_held(standing, held)

    def open_dir(self):
        if self.dir_fd is not None:
            return
        try:
            self.path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise OutputRefusal(
                "cannot prepare the output directory %s because %s. "
                "Fix the path or pick another output directory"
                % (self.path, exc.strerror or exc)
            ) from exc
        try:
            info = os.lstat(self.path)
        except OSError as exc:
            raise OutputRefusal(
                "cannot prepare the output directory %s because %s. "
                "Fix the path or pick another output directory"
                % (self.path, exc.strerror or exc)
            ) from exc
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise OutputRefusal(
                "cannot prepare the output directory %s because it is "
                "not a directory. Fix the path or pick another output "
                "directory" % self.path
            )
        try:
            self.dir_fd = os.open(
                self.path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
            )
        except OSError as exc:
            raise OutputRefusal(
                "cannot open the output directory %s because %s. "
                "Fix the path or pick another output directory"
                % (self.path, exc.strerror or exc)
            ) from exc

    def close(self):
        if self.lock_fd is not None:
            # The lock file goes with the lock, so a closed run
            # leaves the directory holding the sealed pair alone.
            # The unlink is by the inode the descriptor held, so a
            # fresh lock file a later run already placed at the
            # name is never the entry removed here.
            try:
                held = os.fstat(self.lock_fd)
            except OSError:
                held = None
            # The standing entry is verified and unlinked while
            # the lock is still held, never after the descriptor
            # closes. Closing first would release the flock while
            # the file still stands at the name, so a second run
            # could acquire that same inode in the window, and
            # this run's unlink would then remove the lock file
            # the second run holds, leaving it writing under a
            # lock no name stands over.
            if held is not None and self.dir_fd is not None:
                try:
                    standing = os.stat(
                        self.LOCK_NAME, dir_fd=self.dir_fd,
                        follow_symlinks=False,
                    )
                except OSError:
                    standing = None
                if standing is not None and (
                    self._standing_matches_held(standing, held)
                ):
                    try:
                        os.unlink(
                            self.LOCK_NAME, dir_fd=self.dir_fd
                        )
                    except OSError:
                        pass
            try:
                os.close(self.lock_fd)
            except OSError:
                pass
            self.lock_fd = None
        if self.dir_fd is not None:
            try:
                os.close(self.dir_fd)
            except OSError:
                pass
            self.dir_fd = None

    def _verify_still_pinned(self):
        """Refuse a publish if the pinned path stopped naming this dir.

        The descriptor pins the writes, but a directory renamed aside
        and replaced at its path during the build would leave the
        success line naming a path that no longer holds the packet.
        Comparing the path identity with the descriptor identity at
        publish time turns that swap into a refusal instead.
        """
        try:
            current = os.stat(self.path)
            opened = os.fstat(self.dir_fd)
        except OSError as exc:
            raise OutputRefusal(
                "the output directory %s could not be rechecked "
                "because %s, so nothing was published"
                % (self.path, exc.strerror or exc)
            ) from exc
        if (current.st_dev, current.st_ino) != (
                opened.st_dev, opened.st_ino):
            raise OutputRefusal(
                "the output directory %s was moved or replaced "
                "while the run was building, so nothing was "
                "published at that path" % self.path
            )

    def _check_names(self, names):
        """Refuse before any mutation when a final name cannot move."""
        for name in names:
            try:
                info = os.stat(
                    name, dir_fd=self.dir_fd, follow_symlinks=False
                )
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise OutputRefusal(
                    "cannot replace %s in the output directory %s "
                    "because %s. Move it aside or pick another output "
                    "directory"
                    % (name, self.path, exc.strerror or exc)
                ) from exc
            if not (stat.S_ISREG(info.st_mode)
                    or stat.S_ISLNK(info.st_mode)):
                raise OutputRefusal(
                    "cannot replace %s in the output directory %s "
                    "because it is not a regular file. Move it aside "
                    "or pick another output directory"
                    % (name, self.path)
                )

    def _stage(self, hint, data):
        """Write one finished file under a temporary name in place."""
        temp_name = ".recognitio-tmp-%d-%s" % (os.getpid(), hint)
        try:
            fd = os.open(
                temp_name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL
                | getattr(os, "O_NOFOLLOW", 0),
                0o644,
                dir_fd=self.dir_fd,
            )
        except OSError as exc:
            raise OutputRefusal(
                "cannot stage the %s in the output directory %s "
                "because %s" % (hint, self.path, exc.strerror or exc)
            ) from exc
        # The write and the sync and the close all stand inside
        # the guarded region, because a fault at any of the three
        # is a staging fault of this call. A close left in a
        # finally block would escape as a bare OSError past the
        # refusal the caller handles, and the file this call
        # created would stand as a leftover no caller can name.
        error = None
        try:
            view = memoryview(data)
            while view:
                written = os.write(fd, view)
                view = view[written:]
            os.fsync(fd)
        except OSError as exc:
            error = exc
        try:
            os.close(fd)
        except OSError as exc:
            if error is None:
                error = exc
        if error is not None:
            # The file this call created is discarded here, by the
            # one layer that knows its name. No caller receives a
            # staging name for a fault inside this call, so a caller
            # side discard could never name it, and the file would
            # stand as a leftover beside whatever pair the directory
            # holds until a later publish swept it. A discard that
            # faults itself is named in the refusal, so the
            # leftover it leaves stands discoverable in the message.
            note = ""
            if not self._discard(temp_name):
                note = (
                    ", and its staging file %s could not be "
                    "discarded" % temp_name
                )
            raise OutputRefusal(
                "cannot stage the %s in the output directory %s "
                "because %s%s"
                % (hint, self.path, error.strerror or error, note)
            ) from error
        return temp_name

    def _discard(self, temp_name):
        try:
            os.unlink(temp_name, dir_fd=self.dir_fd)
            return True
        except OSError:
            return False

    def _discard_stale_temps(self):
        """Drop staging files a killed run left in the directory.

        The publish lock is held here, so a staging file can only
        belong to a run that died between staging and renaming.
        Leaving one behind would make the packet directory carry an
        entry no manifest receipts.
        """
        try:
            entries = os.listdir(self.dir_fd)
        except OSError:
            return
        for entry in entries:
            if entry.startswith(".recognitio-tmp-"):
                self._discard(entry)

    def _replace(self, temp_name, final_name):
        try:
            os.replace(
                temp_name, final_name,
                src_dir_fd=self.dir_fd, dst_dir_fd=self.dir_fd,
            )
        except OSError as exc:
            raise OutputRefusal(
                "cannot move the finished %s into place in the output "
                "directory %s because %s"
                % (final_name, self.path, exc.strerror or exc)
            ) from exc

    def _staging_entry_is_discardable(self, entry):
        """Whether a staging named entry is one the discard drops.

        A staging name belongs to this publish itself only when
        the entry standing under it is a regular file or a link,
        because the stale staging discard drops such entries by
        unlink and leaves their targets untouched. A directory
        or any other type of entry under a staging name is not
        a staging file a killed run could have left, because the
        staging write creates regular files alone, and unlink
        can never drop a directory, so such an entry is foreign
        content the publish must refuse over rather than a temp
        it may silently keep. The reading is by lstat alone, so
        a special file is named by its type and never opened.
        """
        try:
            info = os.stat(
                entry, dir_fd=self.dir_fd, follow_symlinks=False
            )
        except FileNotFoundError:
            return True
        except OSError:
            return False
        return stat.S_ISREG(info.st_mode) or stat.S_ISLNK(
            info.st_mode
        )

    def _unreceipted_entries(self):
        """Entries in the directory that no packet manifest receipts.

        The sealed pair is packet.md and manifest.json, and a
        staging name belongs to this publish itself when the
        entry under it is a regular file or a link, and the lock
        file this run itself holds belongs to the run in the same
        way, so every other entry standing here is content a
        reader who copies the directory as a whole would inherit
        unreceipted, and
        the packet check refuses such a directory by name.
        """
        try:
            entries = os.listdir(self.dir_fd)
        except OSError as exc:
            raise OutputRefusal(
                "cannot list the output directory %s because %s, "
                "so nothing was published"
                % (self.path, exc.strerror or exc)
            ) from exc
        return sorted(
            entry for entry in entries
            if entry not in ("packet.md", "manifest.json")
            and not self._is_own_lock(entry)
            and not (
                entry.startswith(".recognitio-tmp-")
                and self._staging_entry_is_discardable(entry)
            )
        )

    def _snapshot_entry(self, entry):
        """The standing form of one entry, read for a rollback.

        The reading is by lstat first, so a link is recorded as
        a link with its target and never followed, a regular
        file is recorded as its bytes, and any other type is
        recorded as unknown and left out of the rollback. An
        entry that does not stand is recorded as absent.
        """
        try:
            info = os.stat(
                entry, dir_fd=self.dir_fd, follow_symlinks=False
            )
        except FileNotFoundError:
            return ("absent", None)
        except OSError:
            return ("unknown", None)
        if stat.S_ISLNK(info.st_mode):
            try:
                return ("link", os.readlink(entry, dir_fd=self.dir_fd))
            except OSError:
                return ("unknown", None)
        if stat.S_ISREG(info.st_mode):
            try:
                fd = os.open(
                    entry,
                    os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
                    dir_fd=self.dir_fd,
                )
            except OSError:
                return ("unknown", None)
            try:
                with os.fdopen(fd, "rb") as handle:
                    return ("file", handle.read())
            except OSError:
                return ("unknown", None)
        return ("unknown", None)

    def _restore_entry(self, entry, snapshot):
        """Put one entry back in the form a snapshot recorded."""
        kind, value = snapshot
        if kind == "unknown":
            return
        if kind == "absent":
            try:
                os.unlink(entry, dir_fd=self.dir_fd)
            except FileNotFoundError:
                pass
            return
        if kind == "file":
            temp_name = self._stage("rollback-" + entry, value)
            try:
                self._replace(temp_name, entry)
            finally:
                self._discard(temp_name)
            return
        temp_name = ".recognitio-tmp-%d-rollback-%s" % (
            os.getpid(), entry
        )
        self._discard(temp_name)
        os.symlink(value, temp_name, dir_fd=self.dir_fd)
        try:
            self._replace(temp_name, entry)
        finally:
            self._discard(temp_name)

    def _restore_snapshot(self, snapshot, names):
        """Restore the named entries and report any failure."""
        problems = []
        for entry in names:
            try:
                self._restore_entry(entry, snapshot[entry])
            except (OSError, OutputRefusal) as exc:
                problems.append(
                    "%s could not be put back because %s"
                    % (entry, exc)
                )
        return problems

    def _entries_beyond(self, allowed=()):
        """Entries standing here beyond the pair and the allowed.

        The packet check receipts the sealed pair alone, so an
        entry of any type standing beside the pair once the
        renames land is unreceipted whatever its name or type.
        A staging name earns no exemption at this point, because
        the stale staging discard already ran before the pair
        was staged, so a staging named entry standing now is
        one that arrived during the publish and not a leftover
        the publish itself still has to drop. The one exemption
        is the lock file this run itself holds, read by inode,
        because the lock stands in the directory for the whole
        publish and goes only when the run closes.
        """
        try:
            entries = os.listdir(self.dir_fd)
        except OSError as exc:
            raise OutputRefusal(
                "cannot list the output directory %s because %s, "
                "so nothing was published"
                % (self.path, exc.strerror or exc)
            ) from exc
        return sorted(
            entry for entry in entries
            if entry not in ("packet.md", "manifest.json")
            and entry not in allowed
            and not self._is_own_lock(entry)
        )

    def _refuse_raced_publish(self, snapshot, names, raced):
        """Roll a raced publish back and refuse over its entry.

        The standing entries named in the snapshot go back in
        their recorded form before the refusal is raised, so
        the refusal leaves the directory with the pair that
        stood there before the publish and the message that
        nothing was published stays true of the directory.
        """
        problems = self._restore_snapshot(snapshot, names)
        try:
            os.fsync(self.dir_fd)
        except OSError:
            pass
        message = (
            "the output directory %s holds an entry no "
            "manifest receipts, %s, so nothing was published. "
            "Move it aside or pick another output directory"
            % (self.path, raced[0])
        )
        if problems:
            message += (
                " The publish could not be put back in full "
                "because %s" % problems[0]
            )
        raise OutputRefusal(message)

    def publish_pair(self, packet_data, manifest, removable_entries=()):
        """Move a finished packet and manifest into place together.

        The publish is conservative over entries it does not
        receipt. Before any rename, an entry standing in the
        directory that the finished manifest does not receipt
        refuses the publish and leaves the standing pair exactly
        as it stood, because a success line for a directory its
        own packet check then refuses would name a pair the stamp
        does not cover. The one entry a publish may remove is an
        entry the caller names as removable, which is the
        findings file this run itself read from the directory
        before building. Its bytes are already receipted by the
        hash and the accounting the new packet carries, and the
        shipped findings in the output directory flow pins a
        successful run there, so removing that entry as part of
        the publish is the branch that flow takes while every
        foreign entry takes the refusal branch.

        The judgement above is a reading taken before the
        publish, so the publish reads the directory again after
        its renames and again after the removable entries go.
        An entry that arrives during the publish, for example
        a judged staging file recreated the instant the discard
        unlinks it, stands beyond the sealed pair at that
        reading whatever its name or type, and takes the same
        refusal. The standing pair and any removable entry are
        snapshotted before the first mutation, and a raced
        refusal restores them from the snapshot before it
        raises, so the directory keeps the pair that stood
        there before the publish.
        """
        self.open_dir()
        self._verify_still_pinned()
        self._check_names(("packet.md", "manifest.json"))
        extras = self._unreceipted_entries()
        foreign = [
            entry for entry in extras
            if entry not in removable_entries
        ]
        if foreign:
            raise OutputRefusal(
                "the output directory %s holds an entry no "
                "manifest receipts, %s, so nothing was published. "
                "Move it aside or pick another output directory"
                % (self.path, foreign[0])
            )
        removable = [
            entry for entry in extras
            if entry in removable_entries
        ]
        snapshot = {
            entry: self._snapshot_entry(entry)
            for entry in ("packet.md", "manifest.json", *removable)
        }
        self._discard_stale_temps()
        temp_packet = self._stage("packet.md", packet_data)
        try:
            temp_manifest = self._stage(
                "manifest.json", manifest_bytes(manifest)
            )
        except OutputRefusal:
            self._discard(temp_packet)
            raise
        try:
            self._replace(temp_packet, "packet.md")
            self._replace(temp_manifest, "manifest.json")
        finally:
            self._discard(temp_packet)
            self._discard(temp_manifest)
        raced = self._entries_beyond(allowed=removable)
        if raced:
            self._refuse_raced_publish(
                snapshot, ("packet.md", "manifest.json"), raced
            )
        for entry in extras:
            try:
                os.unlink(entry, dir_fd=self.dir_fd)
            except FileNotFoundError:
                pass
            except OSError as exc:
                raise OutputRefusal(
                    "cannot remove the entry %s the run read from "
                    "the output directory %s because %s"
                    % (entry, self.path, exc.strerror or exc)
                ) from exc
        raced = self._entries_beyond()
        if raced:
            self._refuse_raced_publish(
                snapshot,
                ("packet.md", "manifest.json", *removable),
                raced,
            )
        os.fsync(self.dir_fd)

    def _standing_verified(self):
        """Whether the directory holds a standing verified packet.

        A standing packet is a packet file beside a manifest file
        whose own verified flag reads true. Anything else standing
        there, a torn pair, an unreadable manifest or a manifest
        that claims no verification, is not a packet a later run
        must preserve.
        """
        try:
            packet_info = os.stat(
                "packet.md", dir_fd=self.dir_fd, follow_symlinks=False
            )
            if not stat.S_ISREG(packet_info.st_mode):
                return False
            # The regular file test stands before the open,
            # so a FIFO standing as the manifest cannot block
            # this reading. The test follows links, as the
            # open below does, so a link to a regular manifest
            # still reads through.
            manifest_info = os.stat(
                "manifest.json", dir_fd=self.dir_fd
            )
            if not stat.S_ISREG(manifest_info.st_mode):
                return False
            fd = os.open(
                "manifest.json", os.O_RDONLY, dir_fd=self.dir_fd
            )
        except OSError:
            return False
        try:
            with os.fdopen(fd, "rb") as handle:
                data = handle.read()
        except OSError:
            return False
        try:
            manifest = json.loads(data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return False
        return isinstance(manifest, dict) and manifest.get(
            "verified"
        ) is True

    def publish_failure(self, argv, message, resolved=None, tiers=None,
                        budget_block=None, preserve_verified=True):
        """Replace the old packet with a failure receipt, or nothing.

        Both final names are checked before either is touched, so a
        blocked name leaves the directory exactly as it stood instead
        of half cleared. Preservation of a standing verified packet
        is the default here and every failure caller passes it, the
        budget refusal path and the empty change path and the input
        failure paths alike, so a failed run never replaces a
        standing verified packet with a failure receipt and never
        preserves only one file of the pair. The directory is left
        exactly as it stood while the failure itself is still
        printed by the caller and carried in the exit code. The
        method returns True when a receipt was published and False
        when a standing packet was preserved.
        """
        self.open_dir()
        self._verify_still_pinned()
        if preserve_verified and self._standing_verified():
            return False
        self._check_names(("packet.md", "manifest.json"))
        self._discard_stale_temps()
        manifest = build_failure_manifest(
            argv, message, resolved, tiers=tiers,
            budget_block=budget_block,
        )
        temp_manifest = self._stage(
            "manifest.json", manifest_bytes(manifest)
        )
        try:
            try:
                os.unlink("packet.md", dir_fd=self.dir_fd)
            except FileNotFoundError:
                pass
            except OSError as exc:
                raise OutputRefusal(
                    "cannot clear the old packet in the output "
                    "directory %s because %s"
                    % (self.path, exc.strerror or exc)
                ) from exc
            self._replace(temp_manifest, "manifest.json")
        finally:
            self._discard(temp_manifest)
        os.fsync(self.dir_fd)
        return True


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="extract.py",
        description="Assemble a verified recognitio review packet from a local clone.",
    )
    parser.add_argument(
        "--version", action="version",
        version="recognitio extract.py %s" % EXTRACTOR_VERSION,
        help="print the extractor version and exit",
    )
    parser.add_argument("--pr", type=int, default=None, help="pull request number")
    parser.add_argument("--range", dest="range", default=None, help="A..B or A...B")
    parser.add_argument("--commit", default=None, help="a single commit")
    parser.add_argument(
        "--since", default=None,
        help="previous reviewed revision, a re-review input to any mode",
    )
    parser.add_argument(
        "--tiers", default=None,
        help="tier selection such as 0-3 or 0,1. T0 and T1 always included",
    )
    parser.add_argument(
        "--findings", default=None,
        help="file of prior findings with its format header, one finding per line anchored as path:line: text",
    )
    parser.add_argument(
        "--budget", type=int, default=None,
        help=(
            "approximate token budget, counted with the per shape "
            "token estimate priced by character class"
        ),
    )
    parser.add_argument("--out", required=True, help="output directory")
    parser.add_argument("--repo", default=".", help="path to the local clone")
    args = parser.parse_args(argv)
    chosen = [args.pr is not None, bool(args.range), bool(args.commit)]
    if sum(chosen) > 1:
        parser.error("choose exactly one of --pr, --range, or --commit")
    if sum(chosen) == 0:
        parser.error(
            "one of --pr, --range, or --commit is required. --since is a "
            "re-review input and cannot stand alone"
        )
    if args.findings and not args.since:
        parser.error("--findings needs --since, the previous reviewed revision")
    if args.budget is not None and args.budget < 1:
        parser.error(
            "--budget must be at least 1, the minimum a manifest "
            "can record"
        )
    try:
        args.tiers_selected = parse_tier_selection(args.tiers)
    except ValueError as exc:
        parser.error(str(exc))
    return args


def load_findings(args, resolved=None):
    """Read and parse the findings file, or an empty list without one.

    When the run it feeds is resolved, the file header is read
    against that run and a file written for another packet
    head or another since anchor is refused before any packet
    is built, and the hash of the file bytes is recorded on
    the args for the manifest, so the packet check can judge
    the file the run actually used.

    The regular file test stands before the read. A path
    that does not stand at all keeps the cannot read
    problem the read itself earns, and a dangling link
    reads the same way because the existence test follows
    the link. A path that stands but is not a regular file
    draws the cannot read problem without a read being
    attempted, because opening a FIFO can block for a
    writer that never comes. The file test follows links,
    so a link to a regular file still reads through while
    a link to a FIFO refuses like a FIFO.
    """
    if not args.findings:
        # A run with no findings file records no findings hash,
        # even where a reused args object still carries the hash
        # an earlier findings run set on it.
        args.findings_sha256 = None
        return []
    findings_path = Path(args.findings)
    if findings_path.exists() and not findings_path.is_file():
        raise GitError(
            "cannot read the findings file: %s is not a "
            "regular file" % findings_path
        )
    try:
        findings_bytes = findings_path.read_bytes()
    except OSError as exc:
        raise GitError("cannot read the findings file: %s" % exc)
    args.findings_sha256 = hashlib.sha256(findings_bytes).hexdigest()
    findings_text = findings_bytes.decode(
        encoding="utf-8", errors="surrogateescape"
    )
    control = terminal_control_character(findings_text)
    if control is not None:
        raise GitError(
            "the findings file carries a terminal control "
            "character %s, so a packet built from it would print "
            "an accounting a terminal renders differently from "
            "the bytes the recount counts. Remove the control "
            "character from the findings file, then run again"
            % ("U+%04X" % ord(control))
        )
    if resolved is not None:
        problems = findings_header_problems(
            findings_text, resolved["head"], resolved["since"]
        )
        if problems:
            raise GitError(problems[0])
    return parse_findings(findings_text)


def assemble_tiers(args, repo, resolved, diff_base, change, files,
                   findings):
    """Build the tier texts for one run.

    Returns the tier texts keyed by tier, the files each tier worked
    over, the cap notes in tier order, and the re-review text, which
    is None when the run carries no since ref.
    """
    head = resolved["head"]
    chunks = change["chunks"]
    functions_by_file = {
        entry["path"]: extract_function_names(
            chunks.get(entry["path"], ""), entry["path"]
        )
        for entry in files
    }
    ranges_by_file = {
        entry["path"]: changed_ranges(change["precise_chunks"].get(
            entry["path"], ""))
        for entry in files
    }
    selected = args.tiers_selected
    tier_texts = {
        "T0": build_t0(files, change["commit_log"], resolved["pr"]),
        "T1": build_t1(files, chunks),
        "T2": "",
        "T3": "",
    }
    tier_files = {"T0": len(files), "T1": len(files), "T2": 0, "T3": 0}
    t2_notes, t3_notes = [], []
    if "T2" in selected:
        tier_texts["T2"], t2_notes, tier_files["T2"] = build_t2(
            repo, head, files, functions_by_file
        )
    if "T3" in selected:
        tier_texts["T3"], t3_notes, tier_files["T3"] = build_t3(
            repo, head, files, change["stats"], ranges_by_file,
            functions_by_file,
        )
    rereview = None
    if resolved["since"]:
        rereview = build_rereview(
            repo, diff_base, head, resolved["since"], findings,
            findings_given=args.findings is not None,
        )
    return tier_texts, tier_files, t2_notes + t3_notes, rereview


def apply_budget(args, selected, tier_texts, tier_files, rereview,
                 header_provisional, counts):
    """Decide which optional tiers the budget sheds.

    Returns the drop list, a failure message when no drop set
    fits, and a failure account naming the measured core size and
    the tier account and budget block a failure receipt must
    carry. The change itself is never truncated.

    The choice among drop sets is cost aware. Every candidate
    drop set is measured by assembling the packet it would emit
    and settling its token estimate, the same fixed point the
    shipped packet is measured at, so a packet the budget accepts
    is a packet that measures inside the budget. Among the drop
    sets that fit, the run keeps the set whose kept optional
    tiers carry the most estimated tokens, so a budget that fits
    the small tier whole never sheds it just because the fixed
    order reached it first. At equal kept size the documented
    order breaks the tie, history before companions, which keeps
    the equal cost behaviour the old fixed order produced. The
    one limit that remains is tier granularity, because a tier is
    kept whole or dropped whole, so an unspent remainder at an
    accepted budget is always smaller than the smallest marginal
    cost of restoring any one dropped tier on its own. A fixed
    allowance for the closing receipt undercounted it whenever
    the section grew, drop lines and all, and let emitted packets
    land over the budget they were accepted under. The
    measurement reads the verified form of the packet. A packet
    that goes on to fail verification is a failure artifact at
    exit 3, not a packet presented as ready, and its discrepancy
    list can carry it past the budget.
    """
    dropped = []
    if args.budget is None:
        return dropped, None, None

    def candidate_drops(names):
        return [
            {"tier": tier, "reason": reason}
            for tier in ("T3", "T2") if tier in names
        ]

    def measure(candidate):
        info = tier_accounting(
            selected,
            {item["tier"] for item in candidate},
            tier_texts,
            tier_files,
        )
        _packet, estimate = build_packet_text(
            header_provisional, tier_texts, rereview, info,
            candidate, args.budget, True, [], counts,
        )
        return estimate

    def spelled_measure(candidate, size):
        info = tier_accounting(
            selected,
            {item["tier"] for item in candidate},
            tier_texts,
            tier_files,
        )
        spelled = [
            {
                "tier": item["tier"],
                "reason": "budget of %d tokens" % size,
            }
            for item in candidate
        ]
        _packet, estimate = build_packet_text(
            header_provisional, tier_texts, rereview, info,
            spelled, size, True, [], counts,
        )
        return estimate

    def settled_core_size(candidate):
        # The size a refusal names must be a property of the
        # change alone, and it must be a size a rerun accepts
        # with its emitted packet measuring exactly that size.
        # The packet a candidate emits names the budget it was
        # given in its receipt and in its dropped tier lines,
        # so the emitted size shifts with the digit shape of
        # the budget spelling it carries, and neither the given
        # budget nor a fixed canonical spelling names a size
        # that survives its own rerun at every digit shape.
        # The settled size is the fixed point of that spelling,
        # found by measuring the candidate under the spelling
        # of the size the previous measure named until the
        # measure stops moving. The climb is monotone because a
        # wider numeral never prices cheaper, and it settles
        # within one step per digit width the size can carry.
        size = spelled_measure(candidate, 0)
        while True:
            settled = spelled_measure(candidate, size)
            if settled <= size:
                return size
            size = settled

    optional = [tier for tier in ("T3", "T2") if tier in selected]
    reason = "budget of %d tokens" % args.budget
    sizes = {
        tier: estimate_tokens(tier_texts[tier])
        for tier in ("T0", "T1", "T2", "T3")
    }
    core_candidate = candidate_drops(set(optional))
    if measure(core_candidate) > args.budget:
        core = settled_core_size(core_candidate)
        rest = core - sizes["T0"] - sizes["T1"]
        message = (
            "The smallest packet this selection can emit measures "
            "about %d tokens, over the budget of %d. That packet "
            "carries T0 at about %d tokens and T1 at about %d "
            "tokens, with the header and the contents and the "
            "receipts and any re-review section making up the "
            "remaining about %d tokens, and it has already shed "
            "every optional tier the selection gathered. The "
            "change itself is never truncated. Raise the budget "
            "or split the change."
            % (core, args.budget, sizes["T0"], sizes["T1"], rest)
        )
        failure_tiers = tier_accounting(
            selected, set(optional), tier_texts, tier_files
        )
        failure_block = {
            "budget_tokens": args.budget,
            "estimated_tokens": core,
            "dropped": core_candidate,
        }
        return dropped, message, (failure_tiers, failure_block)
    candidates = []
    for names in (
        set(),
        {"T3"},
        {"T2"},
        {"T3", "T2"},
    ):
        names = names & set(optional)
        candidate = candidate_drops(names)
        if any(
            [item["tier"] for item in candidate]
            == [item["tier"] for item in kept]
            for kept in candidates
        ):
            continue
        if measure(candidate) <= args.budget:
            candidates.append(candidate)
    def kept_tokens(candidate):
        dropped_names = {item["tier"] for item in candidate}
        return sum(
            sizes[tier] for tier in optional if tier not in dropped_names
        )

    def tie_rank(candidate):
        dropped_names = {item["tier"] for item in candidate}
        if dropped_names == {"T3"}:
            return 0
        if dropped_names == {"T2"}:
            return 1
        if not dropped_names:
            return 0
        return 2

    best = min(
        candidates,
        key=lambda candidate: (
            -kept_tokens(candidate), tie_rank(candidate),
        ),
    )
    return best, None, None


def tier_accounting(selected, dropped_names, tier_texts, tier_files):
    """The per tier receipt the manifest and the packet both carry."""
    tier_info = {}
    for tier in ("T0", "T1", "T2", "T3"):
        if tier in dropped_names:
            state = "dropped"
        elif tier not in selected:
            state = "not selected"
        else:
            state = "included"
        if state == "included":
            emitted = estimate_tokens(tier_texts[tier])
        elif state == "dropped":
            emitted = estimate_tokens(tier_placeholder(tier, "dropped"))
        elif tier in ("T2", "T3"):
            emitted = estimate_tokens(tier_placeholder(tier, "not selected"))
        else:
            emitted = estimate_tokens(tier_texts[tier])
        tier_info[tier] = {
            "state": state,
            "included": state == "included",
            "estimated_tokens": estimate_tokens(tier_texts[tier]),
            "emitted_tokens": emitted,
            "files": tier_files[tier],
        }
    return tier_info


def build_packet_text(header, tier_texts, rereview, tier_info, dropped,
                      budget, verified, discrepancies, counts):
    """Join the sections and settle the completeness fixed point.

    Returns the packet text and its settled token estimate.
    """
    contents = build_contents(counts, tier_info, rereview)
    sections = [header, contents, tier_texts["T0"], tier_texts["T1"]]
    for tier in ("T2", "T3"):
        if tier_info[tier]["state"] == "included":
            sections.append(tier_texts[tier])
        else:
            sections.append(
                tier_placeholder(tier, tier_info[tier]["state"])
            )
    if rereview is not None:
        sections.append(rereview)
    packet_estimate = 0
    packet = ""
    for _round in range(5):
        completeness = render_receipt(
            budget, packet_estimate, tier_info, dropped,
            verified, discrepancies, counts,
        )
        packet = sanitize_packet_text(
            "\n".join(sections + [completeness])
        )
        new_estimate = estimate_tokens(packet)
        if new_estimate == packet_estimate:
            break
        packet_estimate = new_estimate
    return packet, packet_estimate


def manifest_file_records(files):
    return [
        {
            "path": entry["path"],
            "old_path": entry["old_path"],
            "status": entry["status"],
            "status_code": entry["status_code"],
            "additions": entry["additions"],
            "deletions": entry["deletions"],
            "hunks": entry["hunks"],
            "binary": entry["binary"],
            "attribute_text": entry["attribute_text"],
            "binary_transition": entry["binary_transition"],
            "placeholder": entry["placeholder"],
            "instruction_file": entry_is_instruction(entry),
            "credential_file": entry_is_credential(entry),
        }
        for entry in files
    ]


def assemble_manifest(argv, args, resolved, head, manifest_files,
                      exclusions, selected, tier_info, packet,
                      packet_estimate, dropped, cap_notes, verified,
                      discrepancies, prior_passage=None):
    """The manifest receipt for a built packet."""
    manifest = base_manifest(argv)
    manifest.update({
        "mode": resolved["mode"],
        "label": resolved["label"],
        "base": resolved["base"],
        "head": head,
        "merge_base": resolved["merge_base"],
        "since": resolved["since"],
        "pr": (
            {
                "number": resolved["pr"]["number"],
                "title": resolved["pr"]["title"],
                "spec_references": resolved["pr"]["spec_references"],
                "state": resolved["pr"].get("state", "unknown"),
                "state_as_of": resolved["pr"].get("state_as_of", ""),
            }
            if resolved["pr"] else None
        ),
        "files": manifest_files,
        "exclusions": exclusions,
        "selected_tiers": sorted(selected),
        "tiers": tier_info,
        # The section headings this packet carries, in order,
        # counted outside its fences. The packet check compares
        # them against the packet itself under the same rule, so
        # a thin packet cannot wear a full packet's manifest and
        # quoted text cannot stand in for a missing section.
        "sections": packet_headings(packet),
        "budget": {
            "budget_tokens": args.budget,
            "estimated_tokens": packet_estimate,
            "dropped": dropped,
        },
        "cap_notes": cap_notes,
        "verified": verified,
        "discrepancies": discrepancies,
        "findings_sha256": getattr(args, "findings_sha256", None),
        "prior_pull_requests_passage": prior_passage,
    })
    return manifest


def is_missing_object_failure(message):
    """Whether a failure message names a missing object read.

    A partial clone whose promisor is gone fails its first read
    of a missing object with the git words for that one object,
    and the extractor rewords that one shape into its own voice
    at the failure paths. Any other failure keeps its own words.
    """
    return "unable to read " in message or "missing object" in message


def common_dir_path(repo):
    """The clone's common git directory as a Path, or None."""
    result = run_git(
        repo, ["rev-parse", "--git-common-dir"], check=False
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None
    common_path = Path(result.stdout.strip())
    if not common_path.is_absolute():
        common_path = Path(repo) / common_path
    return common_path


def repo_is_partial(repo):
    """Whether the clone carries the marks of a partial clone.

    A partial clone records its filter in its config under a
    promisor remote and keeps a promisor record beside each
    pack it fetched under that filter. Either mark is proof
    enough that missing objects belong to the partial shape
    rather than to damage, and neither mark stands in a whole
    clone, so the missing object rewording keys on them. A
    promisor record counts only when the pack or index of the
    same stem stands beside it, because a record left behind
    after its pack is gone is a stale mark in a whole clone and
    not proof of the partial shape.
    """
    result = run_git(
        repo, ["config", "--get-regexp", r"^remote\..*\.promisor$"],
        check=False,
    )
    if result.returncode == 0 and "true" in result.stdout:
        return True
    common_path = common_dir_path(repo)
    if common_path is None:
        return False
    pack_dir = common_path / "objects" / "pack"
    try:
        for promisor_path in pack_dir.glob("*.promisor"):
            stem = promisor_path.name[: -len(".promisor")]
            if (pack_dir / (stem + ".pack")).exists() or \
                    (pack_dir / (stem + ".idx")).exists():
                return True
    except OSError:
        return False
    return False


def failure_message(exc, repo):
    """The message a failed run publishes, reworded where it fits.

    A missing object failure in a clone that carries the marks
    of a partial clone is reworded into the tool's voice by the
    remedy helper. Every other failure keeps its own words, so
    a damaged whole clone is never diagnosed as a partial one.
    """
    message = str(exc)
    if is_missing_object_failure(message) and repo_is_partial(repo):
        return missing_object_remedy(message) or message
    return message


def missing_object_remedy(message):
    """The tool voice form of a missing object failure, or None.

    The named cause is the partial clone shape, a clone that
    stands in a partial state whose missing objects no promisor
    can now fetch, and the named remedy is to restore the
    promisor remote or to fetch the missing objects, then run
    again. A failure that names no missing object returns None
    and keeps its own message.
    """
    if not is_missing_object_failure(message):
        return None
    return (
        "the clone is partial and objects it needs are missing "
        "with no promisor left to fetch them from, so no packet "
        "can be built from it. Restore the promisor remote or "
        "fetch the missing objects, then run again. The git "
        "failure underneath stands in full below. %s" % message
    )


def run_pipeline(args, repo, target, argv, prepared=None):
    if prepared is not None:
        resolved, findings, change = prepared
    else:
        resolved = resolve_inputs(repo, args)
        findings = load_findings(args, resolved)
        change = None
    diff_base = resolved["merge_base"]
    if diff_base is None:
        diff_base = EMPTY_TREE
    head = resolved["head"]

    if change is None:
        change = fetch_change(repo, diff_base, head)
    files = change["files"]
    if not files:
        message = "the resolved change is empty, no packet was built"
        target.publish_failure(
            argv, message, resolved, preserve_verified=True
        )
        print("recognitio: %s" % message, file=sys.stderr)
        return 2
    exclusions = enrich_files(repo, diff_base, head, change)

    tier_texts, tier_files, cap_notes, rereview = assemble_tiers(
        args, repo, resolved, diff_base, change, files, findings
    )
    selected = args.tiers_selected
    manifest_files = manifest_file_records(files)
    counts = packet_counts(manifest_files)
    header_provisional = build_header(resolved, diff_base, True, exclusions)
    dropped, failure, failure_account = apply_budget(
        args, selected, tier_texts, tier_files, rereview,
        header_provisional, counts
    )
    if failure is not None:
        failure_tiers, failure_block = failure_account
        target.publish_failure(
            argv, failure, resolved, tiers=failure_tiers,
            budget_block=failure_block, preserve_verified=True,
        )
        print("recognitio: %s" % failure, file=sys.stderr)
        return 2
    dropped_names = {item["tier"] for item in dropped}

    try:
        discrepancies = verify_counts(repo, diff_base, head, manifest_files)
    except GitError as exc:
        discrepancies = ["verification could not run: %s" % exc]
    verified = not discrepancies

    tier_info = tier_accounting(
        selected, dropped_names, tier_texts, tier_files
    )
    header = build_header(resolved, diff_base, verified, exclusions)
    packet, packet_estimate = build_packet_text(
        header, tier_texts, rereview, tier_info, dropped,
        args.budget, verified, discrepancies, counts,
    )
    # The reading runs over the assembled packet itself, after
    # the NUL naming the packet builder applies, so it refuses
    # exactly the bytes that would ship and nothing the packet
    # never prints. No byte is stripped or rewritten here, because
    # a rewritten body would no longer be the evidence the
    # recount counted.
    control = terminal_control_character(packet)
    if control is not None:
        raise GitError(
            "the assembled packet carries a terminal control "
            "character %s in content the reviewed change or its "
            "inputs supplied, so the packet a terminal shows a "
            "reader would not be the packet the recount counted. "
            "No packet was built. Remove the control character "
            "from the reviewed content, then run again"
            % ("U+%04X" % ord(control))
        )
    manifest = assemble_manifest(
        argv, args, resolved, head, manifest_files, exclusions,
        selected, tier_info, packet, packet_estimate, dropped,
        cap_notes, verified, discrepancies,
        prior_passage=(
            prior_prs_passage(tier_texts["T3"])
            if "T3" in selected else None
        ),
    )

    removable_entries = ()
    if args.findings:
        findings_path = Path(args.findings).resolve()
        if findings_path.parent == target.path and (
            findings_path.name not in ("packet.md", "manifest.json")
        ):
            removable_entries = (findings_path.name,)
    target.publish_pair(
        packet.encode("utf-8", "surrogateescape"), manifest,
        removable_entries=removable_entries,
    )

    if not verified:
        for item in discrepancies:
            print("recognitio: discrepancy: %s" % item, file=sys.stderr)
        print(
            "recognitio: packet failed verification and must not be treated "
            "as complete",
            file=sys.stderr,
        )
        return 3
    print(
        "recognitio: packet written to %s with %s, verified"
        % (target.path, _counted(len(files), "file", "files"))
    )
    return 0


def _git_read(path, *args):
    """One pinned git read against a path, or None when it fails.

    The reader carries the same pin list and the same literal
    pathspecs flag as every other invocation, so the written
    claim that every invocation runs pinned holds for this
    helper as well and not only for the main wrapper.
    """
    try:
        result = run_process(
            ["git", "--no-pager", "--no-replace-objects",
             "--literal-pathspecs",
             "-C", str(path)] + GIT_PIN + list(args)
        )
    except GitError:
        # A read that cannot run proves nothing about the path, and
        # the input resolution that follows reports the same failure
        # in the run voice. This probe must never be the traceback.
        return None
    if result.returncode != 0:
        return None
    return decode_bytes(result.stdout).strip()


def refuse_tracked_output_root(target):
    """Refuse an output directory that is a working tree root.

    A run pointed at the root of a working tree would replace files
    named packet.md and manifest.json that the tree tracks as its own
    content, and deleting tracked work is never a packet operation.
    The check reads only, so a refused run leaves the tree untouched.
    A directory that is not the root of a working tree, including a
    bare repository root, is not refused by this rule.
    """
    pinned = target.path
    if not pinned.is_dir():
        return
    toplevel = _git_read(pinned, "rev-parse", "--show-toplevel")
    if toplevel is None:
        return
    if Path(toplevel).resolve() != pinned:
        return
    tracked = _git_read(
        pinned, "ls-files", "--", "packet.md", "manifest.json"
    )
    if not tracked:
        return
    names = ", ".join(sorted(tracked.splitlines()))
    raise OutputRefusal(
        "the output directory %s is the root of a git working tree "
        "and the tracked files %s stand there. A packet run must not "
        "replace tracked files, so pick another output directory "
        "and nothing was written" % (pinned, names)
    )


def publish_failure_quietly(target, argv, message, resolved=None):
    """Leave a failure receipt where one can be left, else say why."""
    try:
        target.publish_failure(
            argv, message, resolved, preserve_verified=True
        )
    except OutputRefusal as exc:
        print("recognitio: %s" % exc, file=sys.stderr)


def main(argv=None):
    raw_argv = list(sys.argv[1:]) if argv is None else list(argv)
    # Argument checking completes before any output path is touched.
    # A rejection, a help print and a version print all leave every
    # named output directory exactly as it stood, so the specific
    # message argparse prints is the whole record of an argument
    # failure and no generic receipt overwrites it or the packet.
    args = parse_args(argv)
    # The two directory arguments are resolved before any
    # refusal path exists, and a spelling carrying a symlink
    # loop in any component, whether the loop stands as the
    # final component or in an intermediate one, raises
    # through its resolve call. Each failure is turned into
    # the named refusal its own door already uses, at the
    # exit those refusals carry and in the shape the findings
    # file door uses for the same loop shape, so no loop
    # spelling of either argument hands the caller a
    # traceback instead of a refusal it can grade.
    try:
        repo = Path(args.repo).resolve()
    except (RuntimeError, OSError) as exc:
        print(
            "recognitio: cannot read the repository at %s "
            "because the path cannot be resolved (%s). Fix "
            "the path or pick another repository"
            % (args.repo, exc),
            file=sys.stderr,
        )
        return 2
    try:
        out_path = Path(args.out).resolve()
    except (RuntimeError, OSError) as exc:
        print(
            "recognitio: cannot prepare the output directory "
            "%s because the path cannot be resolved (%s). "
            "Fix the path or pick another output directory"
            % (args.out, exc),
            file=sys.stderr,
        )
        return 2
    target = OutputTarget(out_path)
    try:
        refuse_tracked_output_root(target)
        # The inputs are resolved and read before the output
        # directory is opened or locked. Only a run whose arguments
        # and inputs stood up reaches the build, and only the build
        # and its publish ever write into the directory.
        try:
            resolved = resolve_inputs(repo, args)
            findings = load_findings(args, resolved)
            diff_base = resolved["merge_base"]
            if diff_base is None:
                diff_base = EMPTY_TREE
            change = fetch_change(repo, diff_base, resolved["head"])
        except GitError as exc:
            message = failure_message(exc, repo)
            try:
                target.acquire_lock()
            except OutputRefusal as lock_exc:
                print("recognitio: %s" % lock_exc, file=sys.stderr)
            else:
                publish_failure_quietly(target, raw_argv, message)
            print("recognitio: %s" % message, file=sys.stderr)
            return 2
        try:
            target.acquire_lock()
            target.open_dir()
        except OutputRefusal as exc:
            print("recognitio: %s" % exc, file=sys.stderr)
            return 2
        try:
            return run_pipeline(
                args, repo, target, raw_argv,
                prepared=(resolved, findings, change),
            )
        except GitError as exc:
            message = failure_message(exc, repo)
            publish_failure_quietly(target, raw_argv, message)
            print("recognitio: %s" % message, file=sys.stderr)
            return 2
        except OutputRefusal as exc:
            print("recognitio: %s" % exc, file=sys.stderr)
            return 2
    except OutputRefusal as exc:
        print("recognitio: %s" % exc, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(
            "recognitio: the run was interrupted and no packet was "
            "published, so whatever already stood in the output "
            "directory %s was left untouched" % target.path,
            file=sys.stderr,
        )
        return 130
    finally:
        target.close()


if __name__ == "__main__":
    sys.exit(main())
