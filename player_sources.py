"""Read explicit player sources without evaluating JavaScript or loading scripts."""

import json
import re

# Restrict analysis to small inline initializers. Treat strings and comments as
# indivisible so that examples, commented code and arbitrary URLs are ignored.
_TOKEN = re.compile(
    r"""\s+|//[^\r\n]*|/\*.*?\*/|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|"""
    r"""`(?:[^`\\]|\\.)*`|[A-Za-z_$][\w$]*|.""",
    re.DOTALL,
)
_IDENTIFIER = re.compile(r"[A-Za-z_$][\w$]*")
_SCRIPT_LIMIT = 128 * 1024


def _literal(token):
    if not token or token[0] not in "'\"`" or len(token) < 2:
        return None
    if token.startswith("`") and "${" in token:
        return None
    raw = token[1:-1]
    if "\\" not in raw:
        return raw
    # Accept JSON escapes plus escaped single quotes in single-quoted strings.
    try:
        if token[0] != '"':
            raw = raw.replace("\\'", "'").replace('"', '\\"')
        return json.loads('"' + raw + '"')
    except ValueError:
        return None


def _value(tokens, constants):
    """Only concatenate complete string literals and previously read constants."""
    if not tokens or len(tokens) > 63 or any(op != "+" for op in tokens[1::2]):
        return None
    if len(tokens) % 2 == 0:
        return None
    parts = []
    for token in tokens[::2]:
        part = constants.get(token) if token in constants else _literal(token)
        if part is None and token.startswith("`") and "\\" not in token:
            # Only plain constant names are allowed in template substitutions.
            chunks = re.split(r"\$\{([A-Za-z_$][\w$]*)\}", token[1:-1])
            if len(chunks) > 63 or any("${" in chunk for chunk in chunks[::2]):
                return None
            if any(name not in constants for name in chunks[1::2]):
                return None
            chunks[1::2] = [constants[name] for name in chunks[1::2]]
            if sum(map(len, chunks)) > 8192:
                return None
            part = "".join(chunks)
        if part is None:
            return None
        parts.append(part)
    if sum(map(len, parts)) <= 8192:
        return "".join(parts)


def _element(tokens, selectors):
    if tokens == ["new", "Audio", "(", ")"]:
        return True
    if len(tokens) != 6 or tokens[:2] != ["document", "."]:
        return False
    if tokens[3] != "(" or tokens[5] != ")":
        return False
    argument = _literal(tokens[4])
    method = tokens[2]
    if method == "createElement":
        return argument in ("audio", "video")
    if method == "getElementById" and argument:
        return "#" + argument in selectors
    return method == "querySelector" and argument in selectors


def _statements(script):
    """Read top-level statements and common page-load handlers only."""
    statement = []
    newline = False
    skip_depth = 0
    for match in _TOKEN.finditer(script):
        token = match[0]
        if token.isspace() or token.startswith(("//", "/*")):
            newline |= "\n" in token or "\r" in token
            continue
        # Avoid interpreting regex literals or malformed strings as code.
        if token in ("/", "'", '"', "`"):
            return
        if skip_depth:
            skip_depth += (token == "{") - (token == "}")
            continue
        if token == "{":
            listener = (
                len(statement) >= 6 and statement[0] in ("document", "window")
                and statement[1:4] == [".", "addEventListener", "("]
                and _literal(statement[4]) in ("DOMContentLoaded", "load")
            )
            if not listener and statement[:4] != ["window", ".", "onload", "="]:
                skip_depth = 1
            statement = []
        elif token in (";", "}"):
            if statement:
                yield statement
            statement = []
        else:
            if (newline and statement and _IDENTIFIER.fullmatch(token)
                    and statement[-1] not in ("+", ".", "=", "(", ",", "new")):
                yield statement
                statement = []
            statement.append(token)
        newline = False
    if statement:
        yield statement


def _inline(script, selectors):
    constants, players = {}, set()
    for stmt in _statements(script):
        if stmt[0] in ("const", "let", "var") and len(stmt) >= 4 and stmt[2] == "=":
            name, expr = stmt[1], stmt[3:]
            if not _IDENTIFIER.fullmatch(name):
                continue
            players.discard(name)
            constants.pop(name, None)
            if _element(expr, selectors):
                players.add(name)
            elif stmt[0] == "const" and len(constants) < 256:
                value = _value(expr, constants)
                if value is not None:
                    constants[name] = value
            stmt = expr
        if stmt[:3] == ["new", "Audio", "("] and stmt[-1] == ")":
            src = _value(stmt[3:-1], constants)
        else:
            if stmt[0] in players:
                action = stmt[1:]
            elif _element(stmt[:6], selectors):
                action = stmt[6:]
            else:
                continue
            if action[:3] == [".", "src", "="]:
                src = _value(action[3:], constants)
            elif (
                action[:3] == [".", "setAttribute", "("] and len(action) >= 7
                and _literal(action[3]) == "src" and action[4] == "," and action[-1] == ")"
            ):
                src = _value(action[5:-1], constants)
            else:
                continue
        if src and src.strip():
            yield {"src": src}


def _structured(script):
    """Read Schema.org content URLs only, never embeds or player page URLs."""
    try:
        data = json.loads(script)
    except (ValueError, RecursionError):
        return
    pending = [data]
    while pending:
        item = pending.pop()
        if isinstance(item, list):
            pending.extend(reversed(item))
        elif isinstance(item, dict):
            for key in ("@graph", "audio", "video", "mainEntity"):
                if key in item:
                    pending.append(item[key])
            if item.get("@type") not in ("AudioObject", "VideoObject"):
                continue
            src, title = item.get("contentUrl"), item.get("name")
            if isinstance(src, str) and src.strip():
                yield {"src": src, "title": title if isinstance(title, str) else ""}


def player_sources(scripts, selectors):
    for mime, script in scripts:
        if len(script) > _SCRIPT_LIMIT:
            continue
        if mime == "application/ld+json":
            yield from _structured(script)
        elif mime in ("", "module", "text/javascript", "application/javascript"):
            yield from _inline(script, selectors)


def player_setup(raw):
    """A media element's data-setup sources are alternate encodings."""
    if not raw or len(raw) > _SCRIPT_LIMIT:
        return None
    try:
        config = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(config, dict) or not isinstance(config.get("sources"), list):
        return None
    for source in config["sources"]:
        if isinstance(source, dict):
            src = source.get("src")
            if isinstance(src, str) and src.strip():
                return src
