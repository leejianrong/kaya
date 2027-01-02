"""kaya's shared core: the API client and the single payload-shaping seam.

Two things live here, and the second is the reason the first must not return a ``dict``:

- ``KayaClient`` over httpx, the only thing in the suite that speaks to ``/api/v1``. Its methods
  return a ``Payload`` — the complete API response plus the schema facts shaping needs. Since
  KAN-551 that is the full CRUD set: ``list_notes``, ``get_note``, ``create_note``, ``update_note``,
  ``move_note`` (which *is* ``update_note``, per ADR 0008) and ``delete_note``.
- ``render(payload, *, fields, text_limit, fmt)`` — the one seam every projection, truncation,
  aggregate and serialization decision goes through (ADR 0004). Both adapters call it. Neither
  reimplements any of it, and a projection or truncation rule appearing in `kaya-cli/` or `mcp/` is
  a bug rather than a local optimisation.

Two smaller things sit alongside them for the same reason, and **neither goes through ``render``**:
``version_line()`` in `provenance`, which turns the build stamp into ADR 0007's two ``--version``
forms, and ``overview()`` in `overview`, which is ADR 0005 §contract 7's banner — the executable
path and the one-line description a bare `kaya` prints above its notes. Both are here because the
facts are the *suite's* rather than an adapter's: the sha is a fact about the repository both
adapters are built from, and "what is kaya?" has one answer that V6's MCP server advertises too.
Both take the adapter-specific parts as plain ``str`` parameters and neither takes a ``Payload``, so
neither can format a result — which is what keeps "``render`` is called in exactly one place in
`kaya-cli`" checkable. Routing either through ``render`` would mean a fifth parameter, which is the
precise signal ADR 0005 says to stop on.

``render`` is four composable steps in ADR 0004's fixed order, one module each, so the "god
function" risk that ADR flags against itself has somewhere to be tested apart:

    projection → truncation → aggregate attachment → serialization
    projection.py  truncation.py  aggregates.py       serialization.py

Two format vocabularies, because two audiences: ``Format`` is what a person may type after
``--format`` — ``human``, ``json`` and, since KAN-541, ``toon`` — and is therefore a published
contract; ``AdapterFormat`` (``data``) is what an in-tree adapter asks for in code. ``CLI_FORMATS``
is the first as a tuple, ready for argparse's ``choices``. The ``toon`` encoder is in `toon`,
stdlib-only and **encode-only**: the round-trip contract is proven by a decoder that lives in
``tests/``, because nothing in the product reads TOON back.

``config`` resolves PLAN §Config's ``KAYA_API_URL``, ``KAYA_TOKEN`` and — since KAN-547 —
``KAYA_MAX_TEXT_CHARS``, and hands back a ``KayaClient``, so both adapters agree about which
deployment they are talking to and how much prose a read returns. **KAN-551 added the user config
file** — JSON under ``$XDG_CONFIG_HOME/kaya/config.json``, consulted per key after the environment —
and the three ``config`` verbs as ``Payload``-returning functions (`settings_payload`,
`path_payload`, `write_settings`), so an adapter's ``config show`` is a subparser and a table row
rather than a printer. A write merges onto what is already there; ``config show`` prints ``set`` for
a bearer and never a fragment of one. PLAN's third tier, the nearest ``.mcp.json``, is V6's — see
that module's docstring for why it arrives with the server it configures.

**Failures render through the same layer** (KAN-542). ``render_error(failure, fmt=…)`` produces ADR
0005 §contract 3's ``error<TAB>code<TAB>message<TAB>arg`` row or the ``{"error": {…}}`` object, with
``code``/``message``/``arg`` always present; ``error_payload`` builds that object for a caller that
wants the dict rather than a rendering. What the client deliberately does *not* own is the stream or
the exit number — ADR 0005's exit table is `kaya-cli`'s, because an MCP tool has neither. Every
exception class here carries a ``code``, so a raise site names a meaning and the CLI's table is a
lookup rather than a judgement.

**V2a (KAN-540) implemented the ``fmt`` dimension only; KAN-546 added ``fields``, KAN-547
``text_limit``, KAN-548 the aggregate and KAN-550 the ``help[]`` templates.** Projection selects a
subset of the record's own keys —
vocabulary from ``Payload.field_names()``, an unknown name refused by name, ``fields`` on a single
entity a ``UsageError`` — and it does the same thing in every format, because the CLI's ``--fields``
and MCP's ``fields`` are one parameter through one seam. Truncation cuts the fields named by
``Payload.prose_fields`` and appends a hint carrying the **true** total in-band, so the total
survives into ``json``, ``toon`` and ``data``; ``0`` disables it and is what ``--full`` resolves to.
The aggregate is ``{"count": n}`` over the records a call actually returned — one key, because every
key is paid for on every list read — rendered as a trailing ``2 notes`` under ``human`` and as a
``summary`` object everywhere else, both out of the one mapping. A single entity gets none. The
``help[]`` templates are `hints`, and they are the one dimension that is **human-only**: a template
is a static per-kind string an agent learns once, so paying for it on every structured read would be
the cost ADR 0004 exists to recover, spent by the layer written to recover it. They are keyed on the
payload's own ``kind`` and ``noun``, never on a verb name, and every one of them parses as a real
command — pinned in `kaya-cli`, which is where the parser lives.
**KAN-549 completed V2b** with content-first bare invocation: `overview` above, ``RECENT_NOTES`` and
``KayaClient.recent_notes``, and ``Payload.limited_to`` — the rows-wise twin of ``narrowed_to``, and
the reason "the aggregate describes the returned set" needed no new rule to stay true of a sliced
read.
ADR 0005 puts the signature before the behaviour on purpose — **``render``'s signature did not move
for any of the six cards and must not move for what follows**; if a later card needs it to change,
that is the signal the sequencing broke, not a reason to push through. ``render``'s module docstring
argues requirement by requirement why.

**`device_login` (ADR 0013, KAN-1743)** is the one module here with no `render()` in its path at
all: `request_device_code`/`poll_once` are typed HTTP calls against `/auth/device/*`, not `/api/v1`,
so they return no `Payload` — there is nothing about a device-flow login to project, truncate or
serialize, only a raw secret to hand back once. `kaya-cli`'s `auth login` owns the interactive
polling loop around them; see that module's own docstring for why the loop itself is not here.
"""

from importlib.metadata import PackageNotFoundError, version

from kaya_client.aggregates import COUNT_KEY, attach_summary, summary_line
from kaya_client.client import RECENT_NOTES, KayaClient
from kaya_client.config import (
    API_URL_ENV,
    MAX_TEXT_CHARS_ENV,
    SETTINGS,
    TOKEN_ENV,
    api_url,
    config_path,
    max_text_chars,
    open_client,
    path_payload,
    read_settings_file,
    save_login,
    settings_payload,
    token_status_payload,
    unset_token,
    write_settings,
)
from kaya_client.device_login import (
    DeviceCode,
    MintedToken,
    PollResult,
    poll_once,
    request_device_code,
)
from kaya_client.errors import (
    ARG_KEY,
    CODE_KEY,
    CONTRACT_KEYS,
    MESSAGE_KEY,
    ApiError,
    DeviceLoginDenied,
    DeviceLoginExpired,
    KayaError,
    MissingCredential,
    TransportError,
    UnknownFormat,
    UsageError,
    error_payload,
)
from kaya_client.frontmatter import ParsedDocument, compose_document, parse_document
from kaya_client.hints import HELP_PREFIX, HINTS, help_block, help_lines
from kaya_client.overview import DESCRIPTION, overview
from kaya_client.payloads import Kind, Payload, Shaped
from kaya_client.projection import project
from kaya_client.provenance import SOURCE_CHECKOUT, build_sha, version_line
from kaya_client.render import render, render_error
from kaya_client.serialization import (
    BLOCK_GAP,
    CLI_FORMATS,
    ERROR_MARKER,
    ROW_SEPARATOR,
    AdapterFormat,
    Format,
    serialize,
    serialize_error,
)
from kaya_client.truncation import DEFAULT_TEXT_LIMIT, hint, truncate
from kaya_client.update import UpdateAvailable, self_update, update_notice

try:
    __version__ = version("kaya-client")
except PackageNotFoundError:  # pragma: no cover - source checkout without an install
    __version__ = "0.0.0"

__all__ = [
    "API_URL_ENV",
    "ARG_KEY",
    "BLOCK_GAP",
    "CLI_FORMATS",
    "CODE_KEY",
    "CONTRACT_KEYS",
    "COUNT_KEY",
    "DEFAULT_TEXT_LIMIT",
    "DESCRIPTION",
    "DeviceCode",
    "DeviceLoginDenied",
    "DeviceLoginExpired",
    "ERROR_MARKER",
    "HELP_PREFIX",
    "HINTS",
    "MAX_TEXT_CHARS_ENV",
    "MESSAGE_KEY",
    "RECENT_NOTES",
    "ROW_SEPARATOR",
    "SETTINGS",
    "SOURCE_CHECKOUT",
    "TOKEN_ENV",
    "AdapterFormat",
    "ApiError",
    "Format",
    "KayaClient",
    "KayaError",
    "Kind",
    "MintedToken",
    "MissingCredential",
    "ParsedDocument",
    "Payload",
    "PollResult",
    "Shaped",
    "TransportError",
    "UnknownFormat",
    "UpdateAvailable",
    "UsageError",
    "__version__",
    "api_url",
    "attach_summary",
    "build_sha",
    "compose_document",
    "config_path",
    "error_payload",
    "help_block",
    "help_lines",
    "hint",
    "max_text_chars",
    "open_client",
    "overview",
    "parse_document",
    "path_payload",
    "poll_once",
    "project",
    "read_settings_file",
    "render",
    "render_error",
    "request_device_code",
    "serialize",
    "serialize_error",
    "settings_payload",
    "summary_line",
    "token_status_payload",
    "truncate",
    "save_login",
    "unset_token",
    "self_update",
    "update_notice",
    "version_line",
    "write_settings",
]
