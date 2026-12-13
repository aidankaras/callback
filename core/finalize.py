"""Sealing a gated document, and proving later that it has not changed.

`finalize` is the only writer of `outputs/<job>/final/`. It accepts only a
draft whose build passed (or whose warnings were accepted) and whose PDF and
YAML still match the report that judged them, copies them there read-only,
and writes a manifest: every file's SHA-256, the gates' verdicts, a hash of
the fact store they were checked against, and the time. The manifest is
signed with an HMAC key kept at `$CALLBACK_HOME/.key` (0600), so a file
changed after sealing is caught by its hash, and a manifest rewritten to
match is caught by its signature.

Each seal is also appended to `ledger.log`, where every entry carries the
hash of the one before it: an entry edited, removed or reordered breaks the
chain from that point on, and `verify_ledger` says where. A chain cut short
is still a valid chain, so the entry count and last hash are also kept in a
signed `ledger.head`, which catches entries removed from the end. Every
append first verifies the chain and the head and refuses if either is
broken, so a later write cannot sign over a cut. Restoring an earlier copy
of both files together is not caught.

This is tamper-evidence, not tamper-proofing: anyone who can read the key
can forge a signature. It proves that nothing callback did not write has
changed a sealed document since, which is what a candidate needs to trust
that what they are about to send is what the gates judged.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import datetime
from pathlib import Path
from typing import cast

from core.paths import resolve_inside, write_private, write_private_bytes

KEY_FILE = ".key"
LEDGER_FILE = "ledger.log"
HEAD_FILE = "ledger.head"
SEALED_FILES = ("resume.pdf", "resume.yaml", "report.json")
_GENESIS = "0" * 64


class FinalizeError(RuntimeError):
    """A document that cannot be sealed; nothing was written."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _key(*, create: bool = False) -> bytes | None:
    """The signing key, created only when sealing -- never by a verification,
    which would replace a lost key and make every seal read as altered."""
    path = resolve_inside(KEY_FILE)
    if not path.exists():
        if not create:
            return None
        write_private_bytes(path, secrets.token_bytes(32))
    return path.read_bytes()


def _mac(key: bytes, body: dict[str, object]) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(key, canonical, hashlib.sha256).hexdigest()


def _sign(body: dict[str, object]) -> str:
    key = _key(create=True)
    if key is None:
        raise FinalizeError("the signing key could not be created")
    return _mac(key, body)


def _sealed_jobs() -> list[str]:
    outputs = resolve_inside("outputs")
    if not outputs.is_dir():
        return []
    return sorted(d.parent.name for d in outputs.glob("*/final") if (d / "manifest.json").exists())


def record_event(event: dict[str, object]) -> None:
    """Append `event` to the hash-chained ledger."""
    _append_ledger(event)


def _check_appendable() -> None:
    """Refuse to extend a ledger that no longer verifies.

    Appending writes a new head from the ledger as it stands, so appending to
    a chain cut short would sign the shortened chain and erase the only
    record of the cut. A ledger with entries but no head predates the head
    record and gets one from this write; that is the one gap allowed through.
    A ledger that is missing or empty is new only when there is no head
    either: a head that survives it records entries that were removed.
    """
    path = resolve_inside(LEDGER_FILE)
    has_entries = path.exists() and bool(path.read_text(encoding="utf-8").strip())
    if not has_entries and not resolve_inside(HEAD_FILE).exists():
        return
    key = _key()
    if key is None:
        raise FinalizeError(
            "the ledger has entries but the signing key is missing, so it cannot be "
            "extended; run `callback verify`"
        )
    entries, problems = _ledger_entries(key)
    if not problems and resolve_inside(HEAD_FILE).exists():
        problems = _head_problems(key, entries)
    if problems:
        raise FinalizeError(
            f"the ledger does not verify ({problems[0]}); nothing was recorded. "
            "Run `callback verify` and restore the ledger before recording more"
        )


def _append_ledger(event: dict[str, object]) -> None:
    _check_appendable()
    path = resolve_inside(LEDGER_FILE)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    previous = json.loads(lines[-1])["entry_sha256"] if lines else _GENESIS
    entry: dict[str, object] = {**event, "previous_sha256": previous}
    entry["entry_sha256"] = _sha256(json.dumps(entry, sort_keys=True).encode())
    # Keyed, so a chain rewritten from scratch -- every entry self-consistent --
    # still fails: only a holder of the key can produce a valid entry.
    entry["entry_mac"] = _sign(entry)
    if path.exists():
        path.chmod(0o600)
    write_private(path, "\n".join([*lines, json.dumps(entry, sort_keys=True)]) + "\n")
    path.chmod(0o400)
    head_body: dict[str, object] = {"count": len(lines) + 1, "entry_sha256": entry["entry_sha256"]}
    head = resolve_inside(HEAD_FILE)
    if head.exists():
        head.chmod(0o600)
    write_private(head, json.dumps({**head_body, "mac": _sign(head_body)}, sort_keys=True) + "\n")
    head.chmod(0o400)


def _head_problems(key: bytes, entries: list[dict[str, object]]) -> list[str]:
    """Whether the signed head still names the ledger's last entry."""
    path = resolve_inside(HEAD_FILE)
    if not path.exists():
        if not entries:
            return []
        return [
            "the ledger has no head record, so entries removed from its end would not show; "
            "the next seal or application writes one"
        ]
    try:
        head = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ["the ledger head is not readable"]
    if not isinstance(head, dict):
        return ["the ledger head is not readable"]
    body = dict(cast("dict[str, object]", head))
    mac = body.pop("mac", None)
    if not isinstance(mac, str) or not hmac.compare_digest(mac, _mac(key, body)):
        return ["the ledger head was not written with this data home's key"]
    last = entries[-1].get("entry_sha256") if entries else None
    if body.get("count") != len(entries) or body.get("entry_sha256") != last:
        return [
            f"the ledger head records {body.get('count')} entries but the ledger holds "
            f"{len(entries)}: entries were removed from its end"
        ]
    return []


def _verdicts(report: object) -> dict[str, object]:
    """Each gate's verdict from a build report's outcomes."""
    outcomes = (
        cast("dict[str, object]", report).get("outcomes") if isinstance(report, dict) else None
    )
    verdicts: dict[str, object] = {}
    for outcome in cast("list[object]", outcomes or []):
        if isinstance(outcome, dict):
            record = cast("dict[str, object]", outcome)
            verdicts[str(record.get("gate"))] = record.get("verdict")
    return verdicts


def finalize(job_id: str, *, now: datetime, accept_warnings: bool = False) -> Path:
    """Seal the job's gated draft into `final/` and record it in the ledger."""
    draft = resolve_inside(f"outputs/{job_id}/draft")
    final = resolve_inside(f"outputs/{job_id}/final")
    if final.exists():
        raise FinalizeError(f"{job_id!r} is already sealed; a sealed document is never rewritten")
    try:
        data = {name: (draft / name).read_bytes() for name in SEALED_FILES}
        report = json.loads(data["report.json"])
    except (OSError, json.JSONDecodeError) as exc:
        raise FinalizeError(f"no gated draft for {job_id!r}: {exc}") from exc
    verdict = report.get("verdict")
    if verdict == "warn" and not accept_warnings:
        raise FinalizeError("the gates returned warn; read report.md, then accept warnings")
    if verdict not in {"pass", "warn"}:
        raise FinalizeError(f"the draft did not pass its gates (verdict {verdict!r})")
    if _sha256(data["resume.pdf"]) != report.get("pdf_sha256") or _sha256(
        data["resume.yaml"]
    ) != report.get("doc_sha256"):
        raise FinalizeError("the draft has changed since it was gated: run `callback build` again")
    facts = resolve_inside("facts.yaml")
    judged = report.get("facts_sha256")
    if not isinstance(judged, str):
        raise FinalizeError(
            "the build report does not name the facts it was judged against: rebuild"
        )
    if not facts.exists() or _sha256(facts.read_bytes()) != judged:
        raise FinalizeError(
            "the facts have changed since this draft was built: rebuild before sealing"
        )
    # Before `final/` exists: a seal the ledger then refused would be a sealed
    # document with no entry, which `verify_ledger` reports as tampering.
    _check_appendable()
    body: dict[str, object] = {
        "job_id": job_id,
        "sealed_at": now.isoformat(),
        "files": {name: _sha256(b) for name, b in data.items()},
        "facts_sha256": judged,
        "verdicts": _verdicts(report),
    }
    manifest = {**body, "signature": _sign(body)}

    final.mkdir(mode=0o700)
    for name, content in data.items():
        write_private_bytes(final / name, content)
    write_private(final / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    for item in final.iterdir():
        item.chmod(0o444)
    _append_ledger(
        {
            "event": "finalize",
            "job_id": job_id,
            "at": now.isoformat(),
            "manifest": manifest["signature"],
        }
    )
    return final


def verify(job_id: str) -> list[str]:
    """Every way the sealed document for `job_id` differs from what was sealed."""
    final = resolve_inside(f"outputs/{job_id}/final")
    key = _key()
    if key is None:
        return ["the signing key is missing; nothing can be verified"]
    try:
        manifest = json.loads((final / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"no readable manifest: {exc}"]
    signature = manifest.pop("signature", "")
    if not hmac.compare_digest(str(signature), _mac(key, manifest)):
        return ["the manifest's signature does not match; it was altered"]
    problems: list[str] = []
    files = dict(manifest.get("files", {}))
    for name, expected in files.items():
        path = final / str(name)
        if not path.is_file() or _sha256(path.read_bytes()) != expected:
            problems.append(f"{name} does not match its sealed hash")
    for item in sorted(final.iterdir()):
        if item.name != "manifest.json" and item.name not in files:
            problems.append(f"{item.name} is in final/ but was not sealed")
    if not any(e.get("manifest") == signature for e in _ledger_entries(key)[0]):
        problems.append("the ledger has no entry for this seal")
    return problems


def _ledger_entries(key: bytes) -> tuple[list[dict[str, object]], list[str]]:
    """The ledger's entries, and where its chain or keyed entries break."""
    path = resolve_inside(LEDGER_FILE)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    entries: list[dict[str, object]] = []
    previous = _GENESIS
    for n, line in enumerate(lines):
        try:
            parsed: object = json.loads(line)
        except json.JSONDecodeError:
            return entries, [f"entry {n} is not readable"]
        if not isinstance(parsed, dict):
            return entries, [f"entry {n} is not readable"]
        entry = dict(cast("dict[str, object]", parsed))
        mac = entry.pop("entry_mac", None)
        if not isinstance(mac, str) or not hmac.compare_digest(mac, _mac(key, entry)):
            return entries, [f"entry {n} was not written with this data home's key"]
        claimed = entry.pop("entry_sha256", None)
        if entry.get("previous_sha256") != previous:
            return entries, [
                f"entry {n} does not follow the entry before it: an entry was removed or reordered"
            ]
        if _sha256(json.dumps(entry, sort_keys=True).encode()) != claimed:
            return entries, [f"entry {n} was altered after it was written"]
        previous = str(claimed)
        entries.append({**entry, "entry_sha256": claimed})
    return entries, []


def verify_ledger() -> list[str]:
    """Where, if anywhere, the ledger's chain breaks, and any sealed document it
    does not record. A missing or empty ledger is intact only when nothing has
    been sealed."""
    sealed = _sealed_jobs()
    key = _key()
    if key is None:
        return ["the signing key is missing; nothing can be verified"] if sealed else []
    entries, problems = _ledger_entries(key)
    if problems:
        return problems
    if sealed and not entries:
        return [f"the ledger is missing or empty, but {len(sealed)} document(s) are sealed"]
    recorded = {str(e.get("job_id")) for e in entries if e.get("event") == "finalize"}
    missing = [
        f"sealed document {job!r} has no ledger entry" for job in sealed if job not in recorded
    ]
    return missing + _head_problems(key, entries)
