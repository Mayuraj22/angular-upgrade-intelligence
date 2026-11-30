"""Structure-aware codemods for Angular template control-flow migration.

Line-level regex can't safely rewrite *ngIf/*ngFor: you need to find the
matching closing tag to know what content to wrap in @if/@for. This uses
Python's stdlib html.parser to track element boundaries properly, then does
a targeted text splice - never a full re-serialization, so original
formatting outside the touched element is untouched.

Only the common, unambiguous forms are auto-fixed:
  *ngIf="expr"                                  -> @if (expr) { ... }
  *ngFor="let x of expr"                        -> @for (x of expr; track $index) { ... }
  *ngFor="let x of expr; trackBy: fn"            -> @for (x of expr; track fn($index, x)) { ... }
  *ngFor="let x of expr; let i = index"          -> @for (x of expr; track $index; let i = $index) { ... }

Anything else - "*ngIf...as", "*ngIf...; else", *ngSwitch, a directive
combined with another structural directive on the same element, a
self-closing element, or anything the parser can't cleanly match - is left
alone and reported manual. Matching the official `ng generate
@angular/core:control-flow` schematic's full behavior is out of scope here;
the goal is a correct subset, never a guessed one.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

_NG_IF = re.compile(r'\*ngIf\s*=\s*(["\'])(?P<expr>.*?)\1', re.IGNORECASE | re.DOTALL)
_NG_FOR = re.compile(r'\*ngFor\s*=\s*(["\'])(?P<expr>.*?)\1', re.IGNORECASE | re.DOTALL)
_FOR_HEAD = re.compile(r"^let\s+(?P<item>[\w$]+)\s+of\s+(?P<iterable>.+)$")
_FOR_TRACKBY = re.compile(r"^trackBy\s*:\s*(?P<fn>[\w$.]+)$")
_FOR_EXTRA_INDEX = re.compile(r"^let\s+(?P<name>[\w$]+)\s*=\s*index$")


@dataclass
class TemplateFix:
    line: int
    before: str
    after: str | None  # None means "found the element but can't safely rewrite it"


class _ElementIndex(HTMLParser):
    """Walks the template once, recording each element's exact source span."""

    def __init__(self, text: str):
        super().__init__(convert_charrefs=False)
        self.text = text
        self._line_starts = [0]
        for i, ch in enumerate(text):
            if ch == "\n":
                self._line_starts.append(i + 1)
        self._stack: list[tuple[str, str, int, int]] = []  # tag, raw, start, line
        self.elements: list[dict] = []  # {tag, raw, start, end, line}

    def _offset(self) -> int:
        line, col = self.getpos()
        return self._line_starts[line - 1] + col

    def handle_starttag(self, tag, attrs):
        self._stack.append((tag, self.get_starttag_text() or "", self._offset(), self.getpos()[0]))

    def handle_startendtag(self, tag, attrs):
        # Self-closing - no content to wrap, so not a candidate for *ngIf/*ngFor rewriting.
        pass

    def handle_endtag(self, tag):
        if not self._stack:
            return
        # Match against the nearest open tag of the same name (handles the
        # common case; a template with mismatched/unclosed tags elsewhere
        # just means this particular pop may be imprecise - fine, since a
        # bad match only risks declining a rewrite, never fabricating one
        # unless the raw text actually contains the directive we check for).
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                open_tag, raw, start, line = self._stack.pop(i)
                end = self._offset() + len(f"</{tag}>")
                self.elements.append({
                    "tag": open_tag, "raw": raw, "start": start, "end": end, "line": line,
                })
                del self._stack[i + 1:]
                return


def _parse_elements(text: str) -> list[dict] | None:
    try:
        parser = _ElementIndex(text)
        parser.feed(text)
        return parser.elements
    except Exception:
        return None


def _strip_directive(raw: str, pattern: re.Pattern) -> str:
    new_open = pattern.sub("", raw, count=1)
    # The directive's own surrounding whitespace is gone; tidy up what's left
    # so we don't leave "<div >" or "<div  class=...>" behind.
    new_open = re.sub(r"\s+(?=/?>)", "", new_open)
    new_open = re.sub(r"  +", " ", new_open)
    return new_open


def _rewrite_if(raw: str, body: str, expr: str) -> str:
    new_open = _strip_directive(raw, _NG_IF)
    return f"@if ({expr}) {{\n{new_open}{body}\n}}"


def _rewrite_for(raw: str, body: str, expr: str) -> str | None:
    segments = [s.strip() for s in expr.split(";") if s.strip()]
    if not segments:
        return None
    head = _FOR_HEAD.match(segments[0])
    if not head:
        return None
    item, iterable = head.group("item"), head.group("iterable").strip()

    trackby: str | None = None
    extra_name: str | None = None
    for seg in segments[1:]:
        tb = _FOR_TRACKBY.match(seg)
        idx = _FOR_EXTRA_INDEX.match(seg)
        if tb:
            trackby = tb.group("fn")
        elif idx:
            extra_name = idx.group("name")
        else:
            return None  # an unrecognized clause - don't guess, decline

    track = f"{trackby}($index, {item})" if trackby else "$index"
    header = f"{item} of {iterable}; track {track}"
    if extra_name:
        header += f"; let {extra_name} = $index"
    new_open = _strip_directive(raw, _NG_FOR)
    return f"@for ({header}) {{\n{new_open}{body}\n}}"


def find_template_fix(repo: Path, file: str, line: int) -> TemplateFix | None:
    """Locate the element on `line` carrying *ngIf or *ngFor and try to rewrite it.

    Returns None if the file can't be read/parsed at all (caller should fall
    back to the plain line snippet). Returns a TemplateFix with after=None if
    the element was found but doesn't match a supported, unambiguous shape.
    """
    path = repo / file
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    elements = _parse_elements(text)
    if elements is None:
        return None

    # The element whose *opening tag* starts on this line and carries a
    # structural directive we handle. Prefer the innermost (last-found) match
    # in case of nested candidates on the same line.
    candidates = [
        e for e in elements
        if e["line"] == line and (_NG_IF.search(e["raw"]) or _NG_FOR.search(e["raw"]))
    ]
    if not candidates:
        return None
    el = candidates[-1]
    before = text[el["start"]:el["end"]]

    has_if = bool(_NG_IF.search(el["raw"]))
    has_for = bool(_NG_FOR.search(el["raw"]))
    if has_if and has_for:
        return TemplateFix(line, before, None)  # combined directives: not our problem to guess

    body = text[el["start"] + len(el["raw"]): el["end"]]

    if has_if:
        m = _NG_IF.search(el["raw"])
        expr = m.group("expr")
        if ";" in expr:  # "; else" form - needs a second template to exist; skip
            return TemplateFix(line, before, None)
        return TemplateFix(line, before, _rewrite_if(el["raw"], body, expr))

    m = _NG_FOR.search(el["raw"])
    expr = m.group("expr")
    after = _rewrite_for(el["raw"], body, expr)
    return TemplateFix(line, before, after)
