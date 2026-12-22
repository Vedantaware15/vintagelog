"""Keep credentials in source URLs out of everything that is stored or reported.

The Worker applies the same rules (``storedUrl`` in ``worker/worker.js``). Both run the cases in
``worker/redaction-vectors.json``.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Collection, Iterable, Iterator

REDACTED = "REDACTED"

# Query parameters that hold a credential whatever the provider, compared without case, "-" and "_".
# Every name that ends in "apikey" is one too.
CREDENTIAL_PARAMS = frozenset(
    {
        "accesskey",
        "accesstoken",
        "apisecret",
        "apitoken",
        "appid",
        "appkey",
        "authkey",
        "authtoken",
        "bearertoken",
        "clientsecret",
        "idtoken",
        "jwt",
        "key",
        "oauthtoken",
        "passwd",
        "password",
        "privatekey",
        "privatetoken",
        "pwd",
        "refreshtoken",
        "registrationkey",
        "secret",
        "secretkey",
        "sessionid",
        "sig",
        "signature",
        "subscriptionkey",
        "token",
        "userkey",
    }
)
# A shorter value is not a credential, and replacing it would garble unrelated text.
_MIN_SECRET_LENGTH = 4
# A parameter in a URL quoted somewhere in a text, and its value up to the next "&", "#", quote or
# space. An escape such as "\n" belongs to the value, except an escaped quote, which ends the URL.
# ";" separates parameters for some servers and ends an HTML "&amp;".
_IN_TEXT = (
    re.compile(r"[?&;]([^=?&;#\"'\\ \t\r\n]+)="),
    re.compile(r"(?:[^&#\"'\\ \t\r\n]|\\[^&#\"' \t\r\n])+"),
)
# In a URL by itself nothing else ends a name or a value; param_names() reads names the same way.
_IN_URL = (re.compile("[?&;]([^=?&;]+)="), re.compile("[^&]+"))


def param_name(raw_name: str) -> str:
    """Return a query parameter name in the form in which names are compared."""
    return urllib.parse.unquote(raw_name).lower().replace("-", "").replace("_", "")


def param_names(url: str) -> set[str]:
    """Return the names of the query parameters in ``url``, as :func:`param_name` gives them."""
    return {param_name(item.partition("=")[0]) for item in re.split("[?&;]", url)[1:]}


def _is_credential(raw_name: str, params: Collection[str]) -> bool:
    name = param_name(raw_name)
    return name in CREDENTIAL_PARAMS or name.endswith("apikey") or name in map(param_name, params)


def _credential_values(
    text: str, params: Collection[str], patterns: tuple[re.Pattern[str], re.Pattern[str]]
) -> Iterator[re.Match[str]]:
    name_pattern, value_pattern = patterns
    done = 0
    for field in name_pattern.finditer(text):
        # Read the value last: it can be long, and a hostile text can hold many names.
        if field.start() < done or not _is_credential(field[1], params):
            continue
        if value := value_pattern.match(text, field.end()):
            yield value
            done = value.end()


def _redact(
    text: str, params: Collection[str], patterns: tuple[re.Pattern[str], re.Pattern[str]]
) -> str:
    out: list[str] = []
    done = 0
    for value in _credential_values(text, params, patterns):
        out += (text[done : value.start()], REDACTED)
        done = value.end()
    return "".join(out) + text[done:]


def redact_text(text: str, params: Collection[str] = ()) -> str:
    """Return ``text`` with the credentials of every URL quoted in it replaced by ``REDACTED``."""
    return _redact(text, params, _IN_TEXT)


def redact_url(url: str, params: Collection[str] = ()) -> str:
    """Return ``url`` with the values of credential query parameters replaced by ``REDACTED``.

    ``params`` names further parameters. The rest of the URL is left as it is.
    """
    return _redact(url, params, _IN_URL)


def hides_parameters(url: str, params: Collection[str] = ()) -> bool:
    """Return whether :func:`redact_url` may leave out more of ``url`` than a credential.

    A value ends at the next "&". Some servers also separate parameters with ";", so after a credential
    ``;series=a`` and ``;series=b`` are stored alike.
    """
    return any(";" in value[0] for value in _credential_values(url, params, _IN_URL))


def url_secrets(url: str, params: Collection[str] = ()) -> set[str]:
    """Return the credential values in ``url``, as written and decoded."""
    found: set[str] = set()
    for match in _credential_values(url, params, _IN_URL):
        found |= {match[0], urllib.parse.unquote(match[0]), urllib.parse.unquote_plus(match[0])}
    found |= {value.strip() for value in found}
    return {value for value in found if len(value) >= _MIN_SECRET_LENGTH}


def header_secrets(values: Iterable[str]) -> set[str]:
    """Return the credentials in header values: each value, and what follows a word like "Bearer"."""
    found = {part for value in values for part in (value, value.partition(" ")[2].strip())}
    return {value for value in found if len(value) >= _MIN_SECRET_LENGTH}


def _forms(value: str) -> set[str]:
    """Return ``value`` as it can appear in a message: as it is, in a ``repr`` and in JSON."""
    # repr() escapes "'" only in a text that also holds '"', which can stand outside the value.
    return {
        value,
        repr(value)[1:-1],
        repr(value + '"')[1:-2],
        json.dumps(value)[1:-1],
        json.dumps(value, ensure_ascii=False)[1:-1],
    }


def scrub(text: str, secrets: Iterable[str], params: Collection[str] = ()) -> str:
    """Return ``text`` without the values in ``secrets`` and without credentials in quoted URLs."""
    for form in sorted({form for value in secrets for form in _forms(value)}, key=len, reverse=True):
        text = text.replace(form, REDACTED)
    return redact_text(text, params)
