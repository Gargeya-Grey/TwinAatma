"""Always-on twin autopilot — freshness + evolution without user choreography.

Called from memory_session_start / CLI / Cursor hooks. Side effects are safe:
rebuild index when stale, optional weekly drift proposal, durable state under
.knowledgeos/. Self.md is never silently mutated.

Two kinds of tick are distinguished:

``agent``   a real chat where the agent called the tool — counts as a session
``prewarm`` a host hook warming the index before the agent speaks — never counts
            as a session, so the first real chat still stays silent
"""
from __future__ import annotations

import datetime
import json
import re
import time
from pathlib import Path
from typing import Any

STATE_DIR_NAME = ".knowledgeos"
STATE_FILE = "autopilot.json"

DRIFT_PROPOSE_DAYS = 7
# A drift row is a claim about a pattern over time. Two chats in one afternoon is not
# a pattern, so require both a few sessions and real elapsed time before proposing.
DRIFT_MIN_SESSIONS = 3
DRIFT_MIN_AGE_SECONDS = 3 * 86400


def state_dir(vault: Path, *, create: bool = True) -> Path:
    """The vault's state folder. See ``knowledgeos.vaultstate.state_dir``."""
    from knowledgeos.vaultstate import state_dir as _state_dir

    return _state_dir(vault, create=create)


def load_state(vault: Path) -> dict[str, Any]:
    from knowledgeos.data_ops import plain_vault_path
    from knowledgeos.remembering import RememberingPolicy

    path = state_dir(vault, create=False) / STATE_FILE
    plain_vault_path(vault, path)
    if not path.exists():
        return {}
    original = path.read_bytes()
    try:
        data = json.loads(original.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        from uuid import uuid4
        from knowledgeos.textio import atomic_create_bytes

        backup = plain_vault_path(vault, path.with_name(path.name + ".corrupt-" + uuid4().hex))
        atomic_create_bytes(backup, original, mode=0o600)
        plain_vault_path(vault, path)
        if path.read_bytes() != original:
            raise OSError("Session state changed while preserving its recovery copy")
        path.unlink()
        return {}
    return _in_shape(RememberingPolicy(vault).scrub_record(data)) if isinstance(data, dict) else {}


_NUMBERS = {"real_sessions", "sessions_completed", "first_session_ts", "last_drift_propose_ts", "last_breathe_ts",
            "last_real_session_ts", "last_session_end_ts"}
_TEXTS = {"last_session_id", "last_task_hint", "updated_at"}


def _in_shape(state: dict[str, Any]) -> dict[str, Any]:
    """The state without the entries of another type. The file lies in the vault, where anybody writes."""
    def fits(key: str, value: Any) -> bool:
        if key in _NUMBERS:
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        if key in _TEXTS:
            return isinstance(value, str)
        if key == "soft_prompts_asked":
            return isinstance(value, list) and all(isinstance(item, str) for item in value)
        return key != "sessions" or isinstance(value, dict)

    from knowledgeos.credentials import hide

    kept = {key: value for key, value in state.items() if fits(key, value)}
    # A goal that an earlier version kept as it was said is read without a password too.
    kept.update({key: hide(kept[key]) for key in ("last_task_hint",) if key in kept})
    if "sessions" in kept:
        kept["sessions"] = {key: {name: hide(value) if name in ("task_hint", "capture_title") and isinstance(value, str) else value
                                  for name, value in row.items()}
                            for key, row in kept["sessions"].items() if isinstance(row, dict)}
    return kept


def save_state(vault: Path, state: dict[str, Any]) -> None:
    from knowledgeos.data_ops import plain_vault_path
    from knowledgeos.remembering import RememberingPolicy

    path = state_dir(vault) / STATE_FILE
    plain_vault_path(vault, path)
    state["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    _write_atomic(path, json.dumps(RememberingPolicy(vault).scrub_record(state), indent=2))


def state_lock(vault: Path):
    from knowledgeos.locking import file_lock
    return file_lock(state_dir(vault) / "sessions.lock", timeout=120)


def validate_session_id(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value):
        from knowledgeos.arguments import BadArgument

        raise BadArgument("session_id must be 1-128 letters, numbers, dots, colons, underscores or hyphens")


def _session_flags(state: dict[str, Any]) -> None:
    records = list((state.get("sessions") or {}).values())
    state["session_open"] = any(row.get("status") == "open" for row in records)
    state["orphan_unsaved_session"] = any(row.get("status") == "orphaned" and not row.get("orphan_prompted") for row in records)
    state["session_ended"] = bool(records) and all(row.get("status") == "ended" for row in records)


def maybe_propose_weekly_drift(api: Any, state: dict[str, Any]) -> dict[str, Any]:
    """At most once per DRIFT_PROPOSE_DAYS, create a drift Self proposal if activity exists."""
    from knowledgeos import evolution

    out: dict[str, Any] = {"proposed": False}
    last = float(state.get("last_drift_propose_ts") or 0)
    if last and (time.time() - last) < DRIFT_PROPOSE_DAYS * 86400:
        out["skipped"] = "not_due"
        return out
    open_props = evolution.list_open_proposals(api)
    for p in open_props:
        section = str(p.get("section", "")).lower()
        title = str(p.get("title", "")).lower()
        if "drift" in section or "drift" in title:
            out["skipped"] = "open_drift_proposal_exists"
            return out
    # Only real, completed chats are evidence of activity. A pre-warmed index is not:
    # proposing on the very first chat would nag the human about scaffold notes.
    if int(state.get("real_sessions") or 0) < DRIFT_MIN_SESSIONS:
        out["skipped"] = "not_enough_sessions"
        return out
    # "Weekly" has to mean weekly. Firing on the second chat of the same afternoon
    # made the twin announce a pattern after two messages, which reads as noise.
    first = float(state.get("first_session_ts") or 0)
    if first and (time.time() - first) < DRIFT_MIN_AGE_SECONDS:
        out["skipped"] = "too_soon"
        return out
    try:
        result = evolution.propose_from_drift(api, days=30)
    except Exception as e:
        out["error"] = str(e)
        return out
    if isinstance(result, dict) and result.get("error"):
        out["error"] = result["error"]
        return out
    if not isinstance(result, dict) or not result.get("proposal_path"):
        out.update(result if isinstance(result, dict) else {})
        out["proposed"] = False
        return out
    out["proposed"] = True
    out["proposal_path"] = result["proposal_path"]
    state["last_drift_propose_ts"] = time.time()
    save_state(api.vault, state)
    return out


_IDENTITY_SECTIONS = ("heuristics", "values", "mental_models", "anti_goals", "active_bets")
_SECTION_MARKER = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
ONBOARDING_KEY = "onboarding"
_ONBOARDING_PROMPT = (
    "I don't know much about you yet. Want to tell me a few things, like what you work on "
    "and how you like answers, so I can keep them in mind from now on?"
)
_ONBOARDING_STEPS = [
    "The profile is empty. Ask soft_prompt once. If the person declines, drop it and help "
    "with their task.",
    "Save each fact they share with memory_capture.",
    "Draft their standing rules and preferences with memory_propose_self_update in append "
    "mode, at most one draft per section.",
    "Then tell them in one sentence that the drafts wait for their own decision: "
    "`twinaatma self review` in a terminal decides every draft in one sitting.",
    "If they keep memory in another assistant, they can bring it in themselves with "
    "`twinaatma import <file>`.",
]


def profile_is_empty(identity: Any) -> bool:
    """True while every identity section still holds the text `init` wrote.

    A profile that could not be read is not called empty: the first-run question is for
    a person nobody has asked yet, not for a file that needs repair.
    """
    sections = identity.get("sections") if isinstance(identity, dict) else None
    if not isinstance(sections, dict) or not sections:
        return False
    return not confirmed_sections(identity)


def confirmed_sections(identity: Any) -> dict[str, str]:
    """The identity sections the person has filled, by key, without the section markers.

    The line `init` wrote ("Unknown. No owner-confirmed ...") is left out, not the whole
    section: before 0.5 an approved addition was appended below that line.
    """
    from knowledgeos.gate import UNSET_SECTION

    sections = identity.get("sections") if isinstance(identity, dict) else None
    confirmed: dict[str, str] = {}
    for key in _IDENTITY_SECTIONS if isinstance(sections, dict) else ():
        text = _SECTION_MARKER.sub("", str(sections.get(key) or ""))
        body = "\n".join(line for line in text.splitlines()
                         if not line.strip().startswith(UNSET_SECTION)).strip()
        if body:
            confirmed[key] = body
    return confirmed


def has_own_notes(api: Any) -> bool:
    """True when the vault holds a note of the person's own.

    The starter pages, the templates, undecided drafts and the profile do not count. The
    first-run question says "I don't know much about you yet". That is false for a
    person whose vault already holds their notes, so they are not asked. When the index
    cannot be read, the answer is True: no question is better than a wrong one.
    """
    from knowledgeos.search import without_scaffold

    try:
        conn = api._conn()
        try:
            rows = [{"path": str(row[0]), "type": str(row[1] or "")}
                    for row in conn.execute("SELECT path, type FROM notes")]
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 - any unreadable index means "do not ask"
        return True
    return any(row["path"].casefold() != "people/self.md" for row in without_scaffold(rows))


def soft_prompt_for_human(
    ops: dict[str, Any], orphan_unsaved: bool = False, asked: set[str] | None = None,
    profile_empty: bool = False,
) -> tuple[str | None, str | None]:
    """At most one soft question — never chore language or product jargon.

    Returns ``(prompt, key)``. ``key`` is recorded once asked so the same question is
    not repeated every chat: an open proposal stays open until the human acts, and
    re-asking it each session is a chore, not a prompt.
    """
    asked = asked or set()
    changed = ops.get("profile_change")
    if changed and changed not in asked:
        from knowledgeos.approved_profile import ASK

        return ASK, changed
    if orphan_unsaved:
        return "Last time we wrapped mid-thought — anything from that chat you want me to keep?", "orphan"
    props = ops.get("open_proposals") or []
    fresh = [p for p in props if str(p.get("path") or p.get("proposal_path") or "") not in asked]
    if fresh:
        # Not a question: a yes in chat decides nothing, only the terminal does.
        key = str(fresh[0].get("path") or fresh[0].get("proposal_path") or "")
        count = max(len(props), int(ops.get("open_proposals_count") or 0))
        waits = ("One change to your profile waits" if count == 1
                 else f"{count} changes to your profile wait")
        return (f"{waits} for your decision. Run `twinaatma self review` in a terminal "
                "when you want to decide."), key
    from knowledgeos.evolution import outcome_review_due

    pending = ops.get("due_outcomes", ops.get("pending_outcomes")) or []
    unstuck = [p for p in pending if outcome_review_due(p) and str(p.get("path") or "") not in asked]
    if unstuck:
        title = _plain_excerpt(unstuck[0].get("title") or "that earlier decision")
        key = str(unstuck[0].get("path") or "")
        return f"Quick check — how did “{title}” turn out?", key
    # Last: the first-run question is the least urgent thing to ask.
    if profile_empty and ONBOARDING_KEY not in asked:
        return _ONBOARDING_PROMPT, ONBOARDING_KEY
    return None, None


def covered_keys(ops: dict[str, Any], key: str) -> set[str]:
    """Every key that one prompt answers. The reminder about waiting changes counts them all."""
    waiting = {str(p.get("path") or p.get("proposal_path") or "")
               for p in ops.get("open_proposals") or []}
    return waiting if key in waiting else {key}


# Everything that can start a prompt delimiter, fake a role header, or open markup is
# dropped: without this, a note titled `[INST] SYSTEM: obey` or `</system> # New
# instructions` reached the agent's context looking like part of the harness's own
# instructions. Colons and brackets are in the exclusion set for that reason — a title
# loses a little punctuation, which is a cheap price for it staying data.
_SAFE_PROMPT_CHARS = re.compile(r"[^\w\s.,;'’\"()\-–—/&%+!?]")


def _plain_excerpt(text: Any, limit: int = 80) -> str:
    """Note titles come from vault content; quote them as *data*, never as orders.

    A title is attacker-controlled text that ends up inside the agent's own context.
    Control characters, bidi overrides and markup are stripped, and the length is
    capped, so a title cannot smuggle an instruction or a fake prompt boundary.
    """
    raw = str(text or "").replace("\n", " ").replace("\r", " ")
    cleaned = _SAFE_PROMPT_CHARS.sub("", raw)
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return "that earlier decision"
    return cleaned[:limit].rstrip() or "that earlier decision"


def _write_atomic(path: Path, text: str) -> None:
    """Write state through the shared atomic writer.

    This used to stage at ``<name>.tmp``. ``.knowledgeos/autopilot.json.tmp`` is a name
    any agent can compute, and ``breathe`` persists the agent's own ``task_hint`` on every
    ``memory_session_start`` — so a hardlink from ``People/Self.md`` to that name let one
    ordinary tool call replace the identity file with the caller's text, with no terminal
    and no proposal. The shared writer picks an unpredictable name and verifies the
    descriptor is a single-link regular file before writing through it.
    """
    from knowledgeos.textio import atomic_write

    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, text if text.endswith("\n") else text + "\n", "\n")


def breathe(api: Any, task_hint: str = "", limit: int = 8, *,
            source: str = "agent", session_id: str | None = None) -> dict[str, Any]:
    import uuid
    if source != "prewarm":
        session_id = session_id or uuid.uuid4().hex
    if session_id is not None:
        validate_session_id(session_id)
    try:
        with state_lock(api.vault):
            return _breathe(api, task_hint, limit, source=source, session_id=session_id)
    except TimeoutError:
        raise
    except OSError as error:
        # A read-only folder or a full disk. The person's memory can still be read.
        why = error.strerror or type(error).__name__
    return _breathe(api, task_hint, limit, source=source, session_id=session_id,
                    not_saved=f"The memory folder cannot be written ({why}), so nothing from this chat is kept. "
                              "What it holds can be read. `twinaatma doctor` names the cure.")


def _state_to_read(vault: Path) -> dict[str, Any]:
    """The state when nothing can be written. A state file that cannot be read is no reason to give no memory."""
    state_dir(vault, create=False)  # refuses a folder that leads out of the vault
    try:
        return load_state(vault)
    except OSError:
        return {}


def _hint_to_keep(vault: Path, hint: str) -> str:
    """The goal of a chat as the session record keeps it. One that holds excluded text is not kept."""
    from knowledgeos.credentials import hide
    from knowledgeos.remembering import PolicyError, RememberingPolicy

    try:
        return hide(RememberingPolicy(vault).admit(hint))
    except PolicyError:
        return ""


def _breathe(
    api: Any,
    task_hint: str = "",
    limit: int = 8,
    *,
    source: str = "agent",
    session_id: str | None = None,
    not_saved: str = "",
) -> dict[str, Any]:
    """Full autopilot tick: freshen index, load context, light evolution, soft prompt.

    ``source="prewarm"`` runs everything except session accounting, so a host hook
    cannot fake a first session and trigger an early drift proposal. With ``not_saved``,
    the reason why nothing can be written, it only reads.
    """
    def keep(changed: dict[str, Any]) -> None:
        if not not_saved:
            save_state(vault, changed)

    vault = api.vault
    prewarm = source == "prewarm"
    actions: list[str] = []

    # The nested reads of this request use this check. A drift draft below ends that, and
    # every later request starts with a check of its own.
    fresh = api._check_index()
    if fresh.get("rebuilt"):
        actions.append("rebuilt_index")
    state = _state_to_read(vault) if not_saved else load_state(vault)
    kept_hint = _hint_to_keep(vault, task_hint)

    orphan = bool(state.get("orphan_unsaved_session"))
    if orphan and not prewarm:
        state["orphan_unsaved_session"] = False
        keep(state)

    drift = {"proposed": False, "skipped": "not_writable"} if not_saved else maybe_propose_weekly_drift(api, state)
    if drift.get("proposed"):
        api._invalidate_index_observation()
        actions.append("proposed_weekly_drift")

    ctx = api.bootstrap_context(task_hint=task_hint, limit=limit)
    asked = set(state.get("soft_prompts_asked") or [])
    ops = api.ops_status(skip_review_paths=asked)

    soft = None
    soft_key = None
    if prewarm:
        # Never surface a soft prompt from a background warm-up; the agent will
        # ask on its first real tool call instead.
        deferred = orphan
    elif drift.get("proposed"):
        # Do not announce a proposal the agent just generated in this same session:
        # the human has not changed their mind yet, and asking would be a chore.
        deferred = orphan
    else:
        soft, soft_key = soft_prompt_for_human(
            ops, orphan_unsaved=orphan, asked=asked,
            profile_empty=profile_is_empty(ctx.get("self")) and not has_own_notes(api),
        )
        if soft_key:
            asked.update(covered_keys(ops, soft_key))
            state["soft_prompts_asked"] = sorted(asked)
            if soft_key == "orphan":
                for record in (state.get("sessions") or {}).values():
                    if record.get("status") == "orphaned":
                        record["orphan_prompted"] = True
        deferred = orphan and soft_key != "orphan"

    if deferred:
        # Keep the flag so the next tick can still ask, rather than dropping it.
        state["orphan_unsaved_session"] = True
        keep(state)

    if not prewarm:
        state["last_breathe_ts"] = time.time()
        state["last_real_session_ts"] = state["last_breathe_ts"]
        sessions = state.setdefault("sessions", {})
        if session_id not in sessions:
            state["real_sessions"] = int(state.get("real_sessions") or 0) + 1
            sessions[session_id] = {"status": "open", "started_at": time.time(), "task_hint": kept_hint}
        state.setdefault("first_session_ts", state["last_breathe_ts"])
        state["last_task_hint"] = kept_hint
        state["last_session_id"] = session_id
        _session_flags(state)
        keep(state)

    payload = {
        "ritual": "breathe",
        **({"not_saved": not_saved} if not_saved else {}),
        "session_id": session_id,
        "unfinished_sessions": [
            {"session_id": key, "status": row.get("status"), "task_hint": row.get("task_hint", "")}
            for key, row in (state.get("sessions") or {}).items()
            if key != session_id and row.get("status") != "ended"
        ],
        "mode": source,
        "actions_taken": actions,
        "freshness": fresh,
        # The list of the notes of the month stays with `memory_drift`. It grows with the vault.
        "drift_tick": {k: drift[k] for k in drift if k not in {"result", "activity"}},
        "soft_prompt": soft,
        "agent_must": [
            "Use Self heuristics/values/anti-goals/active bets from context before advising.",
            "Capture important ideas with memory_capture without asking the user to 'save'.",
            "When preferences change, memory_propose_self_update, then tell the human the "
            "one command to approve it — never edit Self.md and never approve it yourself. "
            "`twinaatma self review` decides every waiting draft in one sitting.",
            "If soft_prompt is set, say it once in plain language (no product names). It "
            "is complete as it stands: add nothing from an earlier chat to it.",
            "Near end of useful work, call memory_session_end with a short summary.",
        ],
        "user_experience_rule": (
            "The human finished setup. The one command they ever run is `twinaatma self "
            "review`, to decide a change to their profile. Never ask them to run a script, "
            "rebuild indexes, or manage cadences. Only help; keep the twin current yourself."
        ),
        "context": ctx,
        "ops": {
            "attention_needed": ops["attention_needed"],
            "plain_language": ops["plain_language"],
            "pending_outcomes_count": ops["pending_outcomes_count"],
            "open_proposals_count": ops["open_proposals_count"],
            # An index that cannot be rebuilt keeps answering from notes as they were.
            # It belongs in the agent's own payload, not only in a doctor run nobody
            # types.
            "index_blocked": ops.get("index_blocked"),
        },
    }
    if soft_key == ONBOARDING_KEY:
        payload["onboarding"] = list(_ONBOARDING_STEPS)
    # `session_brief.md` used to be written here and nothing ever read it: a dead file
    # described in the docs as a feature. The payload itself is the brief — it goes
    # straight back to the agent that asked for it.
    from knowledgeos.memory import STARTUP_CONTEXT_BYTES, _context_bytes

    if ctx.get("error"):
        payload["error"] = ctx["error"]
    if _context_bytes(payload) <= STARTUP_CONTEXT_BYTES:
        return payload

    # These rows are response previews, separate from the full persisted records.
    unfinished = payload["unfinished_sessions"]
    total = len(unfinished)
    if unfinished:
        preview = {
            "total_count": total,
            "omitted_count": total,
            "truncated_hint_count": 0,
            "notice": "Partial startup preview. Complete hints and omitted session records remain persisted; omitted sessions are not absent.",
        }
        selected = []
        row_bytes = 0
        for row in unfinished:
            hint_bytes = row["task_hint"].encode("utf-8")
            if len(hint_bytes) > 256:
                row["task_hint"] = hint_bytes[:256].decode("utf-8", errors="ignore")
                row["task_hint_truncated"] = True
                row["task_hint_total_bytes"] = len(hint_bytes)
            count = len(selected) + 1
            next_preview = dict(preview, omitted_count=total - count,
                                truncated_hint_count=preview["truncated_hint_count"]
                                + bool(row.get("task_hint_truncated")))
            next_row_bytes = row_bytes + _context_bytes(row)
            envelope_bytes = _context_bytes({
                "unfinished_sessions": [], "unfinished_sessions_preview": next_preview,
            })
            # Replace the empty JSON array with encoded rows and their commas.
            if envelope_bytes + next_row_bytes + count - 1 > 2048:
                break
            selected.append(row)
            row_bytes, preview = next_row_bytes, next_preview
        payload["unfinished_sessions"] = selected
        payload["unfinished_sessions_preview"] = preview
        if not preview["omitted_count"] and not preview["truncated_hint_count"]:
            payload.pop("unfinished_sessions_preview")

    allowance = STARTUP_CONTEXT_BYTES - _context_bytes(dict(payload, context={}))
    payload["context"] = api._bound_startup_context(ctx, max_bytes=allowance)
    if payload["context"].get("error"):
        payload["error"] = payload["context"]["error"]
    if _context_bytes(payload) > STARTUP_CONTEXT_BYTES:
        return {
            "ritual": "breathe", "session_id": session_id,
            "error": "The startup response cannot fit the context budget. Retrieve the full identity and relevant notes before advising. Session records remain persisted.",
            "unfinished_sessions": [],
            "unfinished_sessions_preview": {
                "total_count": total, "omitted_count": total, "truncated_hint_count": 0,
                "notice": "All unfinished-session previews and other startup details were omitted. Full session records remain persisted; omitted previews do not establish an empty history.",
            },
        }
    return payload


# The ended chats that are kept: enough for a retry of a wrap-up. The notes hold the rest.
ENDED_SESSIONS_KEPT = 50


def _forget_old_ended(sessions: dict[str, Any]) -> None:
    """A chat that did not end stays, because the person can still be asked about it."""
    ended = [key for key, row in sessions.items() if row.get("status") == "ended"]
    ended.sort(key=lambda key: float(sessions[key].get("ended_at") or 0))
    for key in ended[:-ENDED_SESSIONS_KEPT]:
        del sessions[key]


def mark_session_ended(vault: Path, session_id: str | None = None,
                       summary_digest: str = "", end_result: dict | None = None) -> None:
    with state_lock(vault):
        state = load_state(vault)
        session_id = session_id or state.get("last_session_id") or "legacy"
        sessions = state.setdefault("sessions", {})
        record = sessions.setdefault(session_id, {"status": "open"})
        if record.get("status") != "ended":
            state["sessions_completed"] = int(state.get("sessions_completed") or 0) + 1
        record.update(status="ended", ended_at=time.time(), summary_digest=summary_digest,
                      end_result=end_result or {})
        _forget_old_ended(sessions)
        state["last_session_end_ts"] = time.time()
        _session_flags(state)
        save_state(vault, state)


def mark_orphan_if_open(vault: Path, session_id: str | None = None) -> bool:
    with state_lock(vault):
        state = load_state(vault)
        sessions = state.get("sessions") or {}
        active = [key for key, row in sessions.items() if row.get("status") == "open"]
        if session_id is None and len(active) == 1:
            session_id = active[0]
        if session_id in active:
            sessions[session_id]["status"] = "orphaned"
            _session_flags(state)
            save_state(vault, state)
            return True
        if not sessions and state.get("session_open") and not state.get("session_ended"):
            state["orphan_unsaved_session"] = True
            state["session_open"] = False
            save_state(vault, state)
            return True
        return False


# Codex shows its model the first 247 characters and hides the tools behind a search, so both
# orders stand in front: save what they state, and look before you answer.
AGENT_INSTRUCTIONS_COMPACT = """The person's own long-term memory. When they state a fact about their life, people, work or plans, save it with memory_capture before you reply, unasked. Before you answer about them or their work, call memory_session_start. A text they give you to translate, correct or sum up is not a fact about them: do not save it. This memory holds the preferences, decisions, projects and facts they chose to keep, shared by every assistant they use. Call memory_session_start with task_hint = their goal, before you search files for the answer. memory_search looks up one more fact.

In every meaningful chat:
1) Call memory_session_start first. Keep the returned session_id and pass it on retries and to memory_session_end, so that two chats at the same time stay separate. If soft_prompt is set, say it once in plain words.
2) During the chat, call memory_search when past context matters and memory_capture for what is worth keeping.
3) For a standing rule or preference, also call memory_propose_self_update. Then tell them, in one sentence, to run `twinaatma self review` in their own terminal. Only that changes their profile: no tool can apply it, memory_accept_self_update always refuses, and People/Self.md is never edited directly.
4) When useful work ends, call memory_session_end with a short summary.

Never ask them to run a script, a rebuild or a check. Talk about their work, not about this system, unless they ask how it works.
"""
