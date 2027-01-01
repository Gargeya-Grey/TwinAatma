"""In-package diagnostic doctor (stdlib only).

Lives in the package so the binary works on a data-only vault with no ``scripts/``.
"""
from __future__ import annotations

import collections
import contextlib
import datetime
import hashlib
import os
import re
import sys
from pathlib import Path

REQUIRED_DIRS = [
    "Inbox",
    "Concepts",
    "Projects",
    "Experiments",
    "Research",
    "Decisions",
    "People",
    "MOCs",
    "Templates",
    "Assets",
    "Archive",
]


def _check_hook_interpreter(vault: Path, hooks_dir: Path) -> bool:
    """A hook launched as bare ``python`` resolves through PATH, and CWD is on PATH
    for some hosts — a `python.bat` dropped in the vault would then run instead.

    `init` now pins an absolute interpreter. This reports installs that predate that
    fix instead of leaving them quietly exposed.
    """
    import json
    import shlex

    config = hooks_dir.parent / "hooks.json" if hooks_dir.name == "hooks" else hooks_dir / "hooks.json"
    if not config.exists():
        return True
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"  [ERROR] hooks.json cannot be read as JSON: {exc}. Repair the config and retry.")
        return False
    if not isinstance(data, dict) or not isinstance(data.get("hooks"), dict):
        print("  [ERROR] hooks.json must contain a 'hooks' object. Repair the config and retry.")
        return False
    commands = []
    valid = True
    for event, group in data["hooks"].items():
        if not isinstance(group, list):
            print(f"  [ERROR] Hook event '{event}' must contain a list of commands.")
            valid = False
            continue
        for entry in group:
            if not isinstance(entry, dict) or not isinstance(entry.get("command"), str) or not entry["command"].strip():
                print(f"  [ERROR] Hook event '{event}' has no usable command string.")
                valid = False
                continue
            commands.append(entry["command"])
    # In the toolkit checkout the vault *is* the install: `.cursor/hooks/` there is the
    # source of the shipped hook, and `.cursor/hooks.json` is the template `init`
    # rewrites. Flagging the developer's own tree would train everyone to ignore these
    # warnings, which is how a real one gets missed.
    from knowledgeos.indexer import _is_toolkit_repo

    if _is_toolkit_repo(vault):
        return valid
    from knowledgeos.safe_exec import resolve_executable

    for command in commands:
        try:
            tokens = shlex.split(command, posix=os.name != "nt")
        except ValueError as exc:
            print(f"  [ERROR] Hook command cannot be parsed: {exc}.")
            valid = False
            continue
        executable = tokens[0].strip('"') if tokens else ""
        path = Path(executable)
        available = path.is_file() if path.is_absolute() else bool(resolve_executable(executable))
        if not available:
            print(f"  [ERROR] Hook executable is missing or unusable: {executable}. Reinstall or update hooks.json.")
            valid = False
    relative = [
        command
        for command in commands
        if command.strip().lower().startswith("python ") or command.strip() == "python"
    ]
    if relative:
        print("  [WARNING] A hook is launched with bare 'python', which resolves through PATH.")
        print("            Re-run `twinaatma init` to pin an absolute interpreter.")
    # Without -P, CPython puts the script's own directory first on sys.path, and that
    # directory is inside the vault. A file there called json.py is imported by the hook
    # itself. This is the vector that made "the vault cannot get code executed" false.
    # A hook that runs `twinaatma hook <name>` has no script directory at all, so the
    # rule only applies to commands that name a `.py` file.
    scripted = [command for command in commands if ".py" in command or "knowledgeos hook" in command]
    if scripted and not all({"-P", "-I"} & set(command.split()) for command in scripted):
        print("  [WARNING] A hook is launched without -P, so its own folder is on sys.path.")
        print("            A file there named json.py would run on every chat.")
        print("            Re-run `twinaatma init` to fix the command.")
    # A hook that runs code *out of the vault* is a vault-write-to-code path: an agent
    # that can write notes can rewrite the file whose next execution is a chat. `init`
    # stopped shipping the code there, so a `.py` in the hooks folder is either a
    # leftover from an older install or something planted.
    code_in_vault = sorted(p.name for p in hooks_dir.glob("*.py")) if hooks_dir.is_dir() else []
    # (an absent hooks directory is the healthy state now, not a reason to skip checks)
    if code_in_vault:
        print(f"  [WARNING] Executable hook code sits in the vault: {', '.join(code_in_vault)}")
        print("            A note write could replace it, and it would run on the next chat.")
        print("            The hooks now run from the installed toolkit; delete these files.")
    # A binary install launches `twinaatma hook <name>`. Without `--vault` the hook script
    # falls back to `Path(__file__).parents[2]`, which inside the bundle is the extracted
    # bundle directory, so it pre-warms a vault that is not the user's and reports success.
    binary_hooks = [
        command for command in commands if " hook " in f" {command.strip()} "
    ]
    if any(" hook " in f" {c.strip()} " and "--vault" not in c.split() for c in binary_hooks):
        print("  [WARNING] A hook runs the installed binary without --vault, so it acts on")
        print("            the application folder instead of your vault.")
        print("            Re-run `twinaatma init` to write the vault path into the command.")
    unexpected = sorted(
        p.name + ("/" if p.is_dir() else "")
        for p in (hooks_dir.iterdir() if hooks_dir.is_dir() else [])
        if p.name not in {"twin_session_start.py", "twin_session_end.py"}
    )
    if unexpected:
        print(f"  [WARNING] Unexpected files in the hooks directory: {', '.join(unexpected)}")
        print("            A hook can import anything in this folder. Remove what you")
        print("            did not install.")
    return valid


def _check_version_and_schema(vault: Path) -> None:
    """Say which toolkit this is, what the vault declares, and whether they fit.

    A warning at most: an older vault is read as it is, and the next write keeps its schema.
    """
    from knowledgeos import __version__
    from knowledgeos.schema import SCHEMA_V02, SCHEMA_V03
    from knowledgeos.vault_resolve import vault_declarations, vault_version_check

    declared = vault_declarations(vault)
    schema = str(declared.get("schema") or "")
    minimum = str(declared.get("toolkit_min_version") or "")
    print(f"  [INFO] Installed toolkit version: {__version__}.")
    if not declared:
        print("  [INFO] The vault declares no schema (no readable vault marker); compatibility is unknown.")
        return
    print(
        f"  [INFO] This vault declares schema {schema or '(none)'}"
        + (f" and needs toolkit {minimum} or newer." if minimum else ".")
    )
    problems = []
    newer = vault_version_check(vault)
    if newer:
        problems.append(newer)
    if schema and schema not in {SCHEMA_V02, SCHEMA_V03}:
        problems.append(
            f"This toolkit reads schemas {SCHEMA_V02} and {SCHEMA_V03}, not {schema}. "
            "Update the toolkit before writing notes."
        )
    for problem in problems:
        print(f"  [WARNING] {problem}")
    if not problems:
        print(f"  [OK] Toolkit {__version__} is compatible with this vault (schema {schema or 'not declared'}).")


# Names that sync tools give the second copy of a note edited on two devices.
_CONFLICT_NAME = re.compile(
    r"(?i)\.sync-conflict-\d{8}-\d{6}"  # Syncthing
    r"|conflicted copy"  # Dropbox, Nextcloud
    r"|\(case conflict"  # Dropbox on case-insensitive folders
    r"|\bconflict(?:ed)?[ ._-]copy\b"
)
_ID_LINE = re.compile(r"(?m)^id:[ \t]*['\"]?([^\s'\"#]+)")
_FRONTMATTER = re.compile(r"\A---\r?\n(.*?)(?:\r?\n---[ \t]*(?:\r?\n|\Z))", re.S)


def find_conflict_copies(vault: Path) -> tuple[list[str], dict[str, list[str]], int]:
    """``(named_copies, shared_ids, hidden)``. Read-only: no note is renamed, merged or rewritten.

    ``named_copies`` carry a sync tool's conflict name. ``shared_ids`` maps an ``id:`` to the
    notes that all claim it. ``hidden`` counts findings inside excluded sources, which are
    not named.
    """
    from knowledgeos.indexer import iter_markdown
    from knowledgeos.remembering import RememberingPolicy

    policy = RememberingPolicy(vault)
    copies: list[str] = []
    ids: dict[str, list[str]] = {}
    hidden = 0
    for path in iter_markdown(vault):
        rel = path.relative_to(vault.resolve()).as_posix()
        text = policy.read(path)
        named = _CONFLICT_NAME.search(path.name) is not None
        if text is None:
            hidden += int(named)
            continue
        if named:
            copies.append(rel)
        block = _FRONTMATTER.match(text)
        match = _ID_LINE.search(block.group(1)) if block else None
        if match:
            ids.setdefault(match.group(1), []).append(rel)
    shared = {key: sorted(paths) for key, paths in ids.items() if len(paths) > 1}
    return sorted(copies), shared, hidden


def _check_conflict_copies(vault: Path) -> None:
    try:
        copies, shared, hidden = find_conflict_copies(vault)
    except Exception as exc:  # a diagnostic must not stop the report
        print(f"  [WARNING] Could not check for sync conflict copies: {exc}")
        return
    if not (copies or shared or hidden):
        print("  [OK] No sync conflict copies found.")
        return
    print(
        "  [WARNING] A sync conflict means the same note changed on two devices and the sync "
        "tool kept both."
    )
    print("            TwinAatma never merges, renames or deletes either copy. Compare them and")
    print("            keep the one you want yourself.")
    if copies:
        print(f"  [WARNING] {len(copies)} sync conflict copy file(s):")
        for rel in copies:
            print(f"            {rel}")
    if hidden:
        print(f"  [WARNING] {hidden} more sync conflict copy file(s) are in excluded sources and not named.")
    for note_id, paths in sorted(shared.items()):
        print(f"  [WARNING] {len(paths)} notes share the id {note_id}, so they may be conflict copies:")
        for rel in paths:
            print(f"            {rel}")


_NAMED = 20  # notes named for one reason


def find_left_out(vault: Path) -> dict[str, list[tuple[str, str]]]:
    """What no assistant gets, by reason: ``{reason: [(path, detail)]}``. Read-only.

    The reasons are those of `remembering.WHY_WITHHELD`, those of the walk itself
    (`indexer._markdown_inventory`), and ten of this module: ``unknown_mark`` (a privacy key
    with a word that is not known), ``template`` (a file of the person in the root
    ``Templates/``), ``hidden_name`` (the name itself is withheld), ``forgotten_too`` (a copy of a forgotten note, or the
    note itself in another place), ``forgotten_changed`` (something was written into it later), ``replaced_by_nothing`` (a newer note replaced it, and that one is gone), and four
    for notes that are in memory: ``hidden_word`` (without a word that looks like a password), ``telling_name`` (its
    name says such a word) and two for a sentence of a forgotten note: ``still_says`` (few others say it) and ``shares_a_line``.
    """
    from knowledgeos import marks
    from knowledgeos.answers import current_of
    from knowledgeos.credentials import hide
    from knowledgeos.data_ops import is_side_file
    from knowledgeos.indexer import _OTHER_MARKDOWN, _markdown_inventory, observe_sources
    from knowledgeos.parser import split_frontmatter
    from knowledgeos.remembering import RememberingPolicy, _AdmittedSource, _UnavailableSource
    from knowledgeos.resources import toolkit_root

    vault = vault.resolve()
    policy = RememberingPolicy(vault)
    names: dict[str, str] = {}
    found: dict[str, list[tuple[str, str]]] = {}
    passed: dict[str, str] = {}
    shared: dict[str, set] = {}
    paths = _markdown_inventory(vault, names, passed)
    # The contract that `init` puts into the main folder is nobody's note.
    passed = {rel: reason for rel, reason in passed.items() if reason != "instructions" or not _is_our_contract(vault / rel)}
    for rel, reason in {**names, **passed}.items():
        found.setdefault("hidden_name" if policy.content_reason(rel) else reason, []).append((rel, ""))
    for path in paths:
        source, rel, detail = policy._observe_source(path), path.relative_to(vault).as_posix(), ""
        if isinstance(source, _AdmittedSource):
            shared[rel] = policy.forgotten_sentences.said_in(source.text)
            shown = path.relative_to(vault).with_name(hide(path.stem) + path.suffix).as_posix()
            if shown != rel:
                found.setdefault("telling_name", []).append((shown, ""))
            if source.shown != source.text:
                lines = zip(source.text.split("\n"), source.shown.split("\n"))
                found.setdefault("hidden_word", []).append((shown, f"line {next(n for n, (a, b) in enumerate(lines, 1) if a != b)}"))
            continue
        if isinstance(source, _UnavailableSource) and source.reason == "gone":
            continue
        reason = source.reason
        if reason == "marked":
            detail = marks.unknown_level(split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))[0]) or ""
            reason = "unknown_mark" if detail else reason
        if reason not in {"marked", "forgotten"} and policy.content_reason(rel):
            reason = "hidden_name"
        if reason == "forgotten" and rel not in policy.state["forgotten"]:
            reason = "forgotten_too"
        elif reason == "forgotten":
            with contextlib.suppress(OSError):  # a file that cannot be read is forgotten, and no more is known of it
                if hashlib.sha256(path.read_bytes()).hexdigest() != policy.state["forgotten"][rel]["sha256"]:
                    reason = "forgotten_changed"
        found.setdefault(reason, []).append((rel, detail))
    many = collections.Counter(sentence for said in shared.values() for sentence in said)
    for rel, said in shared.items():
        if said:  # the people of a weekly meeting stand in more than three
            found.setdefault("still_says" if any(many[sentence] <= 3 for sentence in said) else "shares_a_line", []).append((rel, ""))
    observe_sources(vault)  # where each replaced note lies now
    replaced = RememberingPolicy(vault).superseded
    for rel in replaced:
        if policy.source(vault / rel) and not policy.source(vault / current_of(replaced, rel)):
            found.setdefault("replaced_by_nothing", []).append((rel, ""))
    shipped = {item.name for item in (toolkit_root() / "Templates").glob("*.md")}
    patterns = [folder for folder in vault.iterdir() if folder.name == "Templates"]  # `templates` is another folder, also on a Mac
    for item in (item for folder in patterns for item in folder.rglob("*")):
        rel = item.relative_to(vault).as_posix()
        if (item.name.lower().endswith((".md", *_OTHER_MARKDOWN)) and rel not in {f"Templates/{name}" for name in shipped}
                and item.is_file() and not is_side_file(item)):
            found.setdefault("hidden_name" if policy.content_reason(rel) else "template", []).append((rel, ""))
    return {reason: sorted(rows) for reason, rows in found.items()}


def _is_our_contract(path: Path) -> bool:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            first = handle.readline()
            return any(name in first for name in ("TwinAatma", "KnowledgeOS"))
    except OSError:
        return False


def count_withheld_by_metadata(vault: Path) -> tuple[int, int]:
    """``(marked, not_read)``: the notes their own metadata keeps away from assistants.

    ``marked`` notes carry a privacy key. ``not_read`` notes have a metadata block in a
    form the toolkit does not take apart, so they stay private too. Read-only.
    """
    found = find_left_out(vault)
    return len(found.get("marked", ())) + len(found.get("unknown_mark", ())), len(found.get("not_understood", ()))


def count_privacy_marked(vault: Path) -> int:
    """How many notes their own metadata keeps away from assistants. Read-only."""
    return sum(count_withheld_by_metadata(vault))


def _check_policy(vault: Path) -> bool:
    """Whether the list of what was forgotten can be used, and the cure when it cannot."""
    from knowledgeos.remembering import PolicyError, RememberingPolicy

    copy = vault / ".knowledgeos" / "remembering-policy.json"
    try:
        policy = RememberingPolicy(vault)
    except PolicyError:
        try:
            record = RememberingPolicy.record_path(vault)
        except PolicyError:
            print("  [ERROR] The state folder lies inside the vault or cannot be read, so memory is closed.")
            print("          Set KNOWLEDGEOS_STATE_DIR to a folder outside the vault.")
            return False
        print("  [ERROR] The list of forgotten notes cannot be read, so memory gives and saves nothing.")
        print("          Restore one of these two files from a backup:")
        print(f"            {record}")
        print(f"            {copy}")
        print("          Without a backup, delete both. Memory then works again, and what you had")
        print("          forgotten is ordinary again: forget those notes once more.")
        return False
    if "record" in policy.trouble:
        print("  [WARNING] The signed list of forgotten notes was not signed by this computer, or is damaged.")
        print("            The copy in the vault still withholds those notes. No other note can be")
        print("            forgotten until you restore the file from a backup, or delete it:")
        print(f"            {policy.record_path(vault)}")
    if "copy" in policy.trouble:
        print("  [WARNING] The copy of the list of forgotten notes cannot be read. The signed list still")
        print("            counts. Delete the copy; it is written again when you forget something:")
        print(f"            {copy}")
    if "unsigned" in policy.trouble:
        print(f"  [WARNING] {policy.only_in_copy} note(s) are withheld only by the copy of that list in the vault.")
        print("            Another computer of yours or an older version wrote them there. When you")
        print("            know of neither, delete the file, and the notes are in memory again:")
        print(f"            {copy}")
    if not policy.trouble:
        print("  [OK] The list of forgotten notes is readable.")
    return True


def _check_folders(vault: Path) -> bool:
    """Whether a save, a draft and the state of the memory have a place to go."""
    from knowledgeos.gate import _state_home

    fine = True
    for name in ("Inbox", "People", "People/Self-Proposals"):
        folder = vault / name
        if os.path.lexists(folder) and (folder.is_symlink() or not folder.is_dir()):
            print(f"  [ERROR] {name} is a file or a link, not a folder of this vault, so nothing can be saved in it.")
            print(f"          Move it away: {folder}")
            fine = False
    state = _state_home()
    while not state.exists():
        state = state.parent
    for folder in (vault, vault / "Inbox", vault / ".knowledgeos", vault / "People", vault / "People" / "Self-Proposals",
                   state):
        if folder.is_dir() and not os.access(folder, os.W_OK):
            print(f"  [ERROR] This folder cannot be written, so nothing new can be remembered: {folder}")
            fine = False
    return fine


def _check_profile_is_given(vault: Path) -> bool:
    """Ask for the profile as an assistant does."""
    from knowledgeos.memory import MemoryAPI, dispatch

    answer = dispatch(MemoryAPI(vault), "memory_self_get")
    if "error" in answer:
        print(f"  [ERROR] No assistant can read the profile: {answer['error']}")
        print("          People/Self.md must be an ordinary file without a privacy key in its metadata.")
        return False
    return True


def _check_approved_profile(vault: Path) -> None:
    from knowledgeos.approved_profile import NOTICE, change

    try:
        changed = change(vault, vault / "People" / "Self.md")
    except Exception as exc:  # noqa: BLE001 - a diagnostic must not stop the doctor
        print(f"  [WARNING] Could not compare the profile with what you approved: {exc}")
        return
    if changed:
        print(f"  [WARNING] {NOTICE}")
        print("            See what changed and decide:  twinaatma self review")
    else:
        print("  [OK] The profile is the one that you approved.")


def _name(rows: list[tuple[str, str]]) -> None:
    for rel, detail in rows[:_NAMED]:
        print(f"            {rel}" + (f"  ({detail})" if detail else ""))
    if len(rows) > _NAMED:
        print(f"            and {len(rows) - _NAMED} more")


def _check_left_out(vault: Path) -> None:
    """Say which notes no assistant gets, why, and what brings each one back."""
    from knowledgeos.remembering import WHY_WITHHELD, RememberingPolicy

    try:
        found = find_left_out(vault)
        left_out = RememberingPolicy(vault).read_by_line(vault / "People" / "Self.md")[1]
    except Exception as exc:  # noqa: BLE001 - a diagnostic must not stop the doctor
        print(f"  [WARNING] Could not list the notes that are not in memory: {exc}")
        return
    if left_out:
        print(f"  [WARNING] {left_out} line(s) of your profile are withheld: they hold what looks like a key.")
        print("            Take them out of People/Self.md.")
    without_a_word = found.pop("hidden_word", [])
    if without_a_word:
        print(f"  [INFO] {len(without_a_word)} note(s) hold a word that looks like a password. An assistant gets the note without")
        print("         that word. A real password belongs in a password manager. When it is none, take the word")
        print("         \"password\" out of that line.")
        _name(without_a_word)
    still, line = found.pop("still_says", []), found.pop("shares_a_line", [])
    if still:
        print(f"  [INFO] {len(still)} note(s) say a sentence of a note that you forgot. They stay in memory, because they say")
        print("         more. When one tells what you wanted to forget, ask an assistant to forget it too.")
        _name(still)
    if line:
        print(f"  [INFO] {len(line)} other note(s) share a line with a note that you forgot, which more than three notes have, such as")
        print("         who was present. They are not named here. To look for a fact in them, search for it.")
    telling = found.pop("telling_name", [])
    if telling:
        print(f"  [INFO] {len(telling)} note(s) have a name that says what looks like a password. Every answer says the")
        print("         name of its note, so give the file another name when it is one.")
        _name(telling)
    if not found:
        print("  [OK] No note is left out of memory.")
        return
    def _without_its_name(rows):
        return [(f"a file in {Path(rel).parent.as_posix()}/" if len(Path(rel).parts) > 1 else "a file in the main folder",
                 f"changed on {datetime.date.fromtimestamp((vault / rel).lstat().st_mtime)}") for rel, _detail in rows]

    # Counted, not named: this output is often pasted into a chat.
    marked, forgotten = len(found.pop("marked", ())), len(found.pop("forgotten", ()))
    too, changed, hidden = found.pop("forgotten_too", ()), found.pop("forgotten_changed", ()), found.pop("hidden_name", ())
    if marked:
        print(f"  [OK] {marked} note(s) carry a privacy marker, so assistants are not offered them.")
        print("       A note with a privacy key stays private unless its value is one of: ordinary,")
        print("       public, shared, open, normal, none, low, or a plain no (false, no, off, 0,")
        print("       null, ~, empty). Change the value to share a note.")
    if forgotten or too or changed:
        print(f"  [OK] {forgotten + len(too) + len(changed)} note(s) are forgotten.")
    if too:
        print(f"       {len(too)} of them have the text of a forgotten note, or are that note in another place:")
        _name(_without_its_name(too))
    if changed:
        print(f"       {len(changed)} of them were changed after that, and stay forgotten. When such a file is about something else")
        print("       now, give it another name:")
        _name(_without_its_name(changed))
    if hidden:
        print(f"  [WARNING] {len(hidden)} not in memory: the name of the file holds a key or a password.")
        print("            Give the file another name. The name is not said here:")
        _name(_without_its_name(hidden))
    own = {
        "unknown_mark": "a word after a privacy key is not known, so the note stays private. Use `privacy: private` or `privacy: public`",
        "template": "a file in Templates/ is a pattern for new notes. Move it to another folder when it is a note",
        "instructions": "assistants read a file of this name as instructions. Give a note another name",
        "copy_of_init": "`x.new.md` beside `x.md` is a copy that setup makes. Give a note another name",
        "program_folder": "it lies in a folder of a program. Move a note to another folder",
        "other_ending": "a note is a file that ends in `.md`. Rename it",
        "replaced_by_nothing": "a newer note replaced it, and that one is gone or private. Say to an assistant what is true today, and let it forget this one",
    }
    for reason, rows in found.items():
        level = "INFO" if reason in {"template", "link", "copy_of_init", "program_folder", "instructions"} else "WARNING"
        print(f"  [{level}] {len(rows)} not in memory: {own.get(reason) or WHY_WITHHELD[reason]}.")
        _name(rows)


def run_doctor(vault: Path) -> int:
    from knowledgeos.database import takes_new_data
    from knowledgeos.indexer import index_schema_problem, is_of_an_older_version, index_state
    from knowledgeos.vault_resolve import is_vault_root

    db = vault / "knowledge_index.db"
    print("=== TwinAatma Diagnostic Doctor ===")
    print(f"Vault Root: {vault}\n")
    passed = True

    print("[*] Checking Python version...")
    version = sys.version_info
    if version < (3, 9):
        print(f"  [ERROR] Python {version.major}.{version.minor} detected. TwinAatma requires 3.9+.")
        passed = False
    else:
        print(f"  [OK] Python {version.major}.{version.minor}.{version.micro}.")

    if getattr(sys, "frozen", False):
        print("  [OK] Running from the packaged binary.")

    print("\n[*] Checking vault marker...")
    if is_vault_root(vault):
        print("  [OK] Directory is a vault root.")
    else:
        print("  [ERROR] No .knowledgeos-vault.json or People/Self.md here.")
        passed = False

    print("\n[*] Checking toolkit version and vault schema...")
    _check_version_and_schema(vault)

    print("\n[*] Checking folder structure...")
    missing = [d for d in REQUIRED_DIRS if not (vault / d).exists()]
    if missing:
        print(f"  [WARNING] Missing directories: {', '.join(missing)} (created on demand).")
    else:
        print("  [OK] All core vault directories are present.")
    passed &= _check_folders(vault)

    # A missing required section used to be a `[WARNING]` and the run still ended
    # `PASSED` with exit 0, even though `memory_propose_self_update` for that section
    # fails and the twin can never record that kind of preference. `doctor` is the one
    # command whose whole job is to say whether the install works, so a fault that
    # blocks a documented operation is an error, not a note.
    print("\n[*] Checking identity sections...")
    self_file = vault / "People" / "Self.md"
    if not self_file.is_file():
        print("  [ERROR] People/Self.md is missing; preference changes cannot be applied.")
        passed = False
    else:
        try:
            from knowledgeos.gate import SECTION_ALIASES, section_body
            from knowledgeos.host_setup import _shell_line

            identity = self_file.read_text(encoding="utf-8", errors="replace")
        except (OSError, UnicodeError) as exc:
            print(f"  [ERROR] People/Self.md could not be read: {exc}")
            passed = False
        else:
            # Every key the gate accepts is one a preference can target, so every one
            # has to exist. There is no read-only section: `propose` validates against
            # exactly this mapping.
            try:
                absent = [key for key in sorted(SECTION_ALIASES) if section_body(identity, key) is None]
            except ValueError as exc:
                print(f"  [ERROR] Invalid identity sections: {exc}")
                passed = False
                absent = None
            if absent:
                passed = False
                print(
                    "  [ERROR] Self.md is missing section(s) the gate writes: "
                    f"{', '.join(absent)}."
                )
                print("  [ERROR] A change to those sections cannot be drafted. This command writes a complete")
                print("          profile beside yours, as People/Self.new.md, to copy the headings from:")
                print(f"            {_shell_line(['twinaatma', 'init', str(vault), '--force'])}")
            elif absent is not None:
                print("  [OK] All writable identity sections are present.")
            passed &= _check_profile_is_given(vault)

    print("\n[*] Checking Git (optional)...")
    if not (vault / ".git").exists():
        print("  [INFO] Not a git repo; drift falls back to note timestamps.")
    else:
        from knowledgeos.safe_exec import run_trusted

        # Not `subprocess.run(["git", ...])`: doctor runs with the vault as its working
        # directory, and on Windows that resolves `git` to `./git.exe` first. A planted
        # binary would run here just by the human typing `doctor`.
        proc = run_trusted("git", ["--version"], cwd=vault, timeout=20)
        if proc is not None and proc.returncode == 0:
            print("  [OK] Git present and repository initialized.")
        else:
            print("  [WARNING] Git not usable from PATH.")

    print("\n[*] Checking search index...")
    try:
        state = index_state(db)
    except (OSError, ValueError) as exc:
        print(f"  [ERROR] Unsafe or inaccessible index path: {exc}")
        print("          Original paths are preserved; automatic recovery is blocked.")
        print(f"          Path: {db}")
        passed = False
        state = "unsafe"
    if state == "unsafe":
        pass
    elif state in ("ok", "unwritable"):
        if state == "unwritable":
            print("  [WARNING] The index cannot be written: the disk is full, or the folder is read-only.")
            print("          Questions are still answered, from the notes themselves. That takes longer.")
        # Shaped right is not the same as *holding the vault*. An index that is empty —
        # or missing most of its notes — answers every search with `[]`, which reads as
        # "nothing matches" and is the most confidently wrong answer the product can
        # give. `doctor` called a 0-row index in a 42-note vault `[OK] Index healthy` and
        # exited 0. Reported as a warning because the next read repairs it, but said out
        # loud, because until that read happens search is wrong.
        from knowledgeos.indexer import index_coverage_problem
        from knowledgeos.remembering import PolicyError

        try:
            coverage = index_coverage_problem(vault)
        except PolicyError:
            print("  [ERROR] Remembering policy is unavailable; index coverage could not be checked.")
            passed = False
        except OSError as exc:
            print(f"  [ERROR] The vault folder cannot be read: {exc}")
            passed = False
        else:
            if coverage:
                print(f"  [WARNING] Index is incomplete: {coverage}.")
                if state == "ok":
                    print("          The next memory call brings it up to date, when the disk has room.")
            else:
                print(f"  [OK] Index healthy ({db.stat().st_size} bytes).")
    elif state == "missing":
        print("  [INFO] Index missing; rebuilt automatically on the next memory call.")
    elif state == "locked":
        print("  [INFO] Index is in use by another process; that is not an error.")
    elif db.exists() and is_of_an_older_version(db):
        print("  [INFO] Index was made by an older version; the next memory call builds it again in its place.")
    elif db.exists() and (problem := index_schema_problem(db)) is not None:
        # Openable but the wrong shape: no `links`, a `notes_fts` that is an ordinary
        # table, columns a query names that are not there. `doctor` used to print
        # "Index healthy" for these, and the failure then surfaced as an empty search
        # (which reads as a real answer) or `no such column: type` out of a tool call.
        print(f"  [ERROR] Index database cannot answer a search: {problem}.")
        print("          The next memory call will move it aside and rebuild from the notes." if takes_new_data(vault, db.stat().st_size) else
              "          The disk is full, or the folder is read-only. When it can be written again, it is rebuilt from the notes.")
        print(f"          Path: {db}")
        passed = False
    else:
        print("  [WARNING] Index is unreadable and will be quarantined on the next rebuild.")
    # A lock path that is not a file is not contention — nobody holds it, and no rebuild
    # can ever take it. `breathe` used to swallow the resulting error, so the vault went
    # quietly stale forever. This is the one place a human finds out.
    from knowledgeos.indexer import LOCK_REL

    lock_path = vault / LOCK_REL
    # Static check only: *taking* the lock here would block for the full wait when another
    # process is legitimately rebuilding, and `doctor` is not allowed to be slow on a
    # healthy vault. Whether a lock can be taken is decided by the writer.
    if lock_path.exists() and not lock_path.is_file():
        print(f"  [ERROR] {LOCK_REL} exists but is not a file, so the index cannot rebuild.")
        print(f"          Remove it: {lock_path}")
        passed = False

    print("\n[*] Checking vault state folder...")
    state_folder = vault / ".knowledgeos"
    if state_folder.exists() and not state_folder.is_dir():
        # One ordinary write turns the state folder into a file, and every session tool
        # then answered `{"error": ...}` while this report said PASSED. The twin keeps its
        # session bookkeeping and index manifest there, so this is a broken install, not a
        # cosmetic problem.
        print("  [ERROR] .knowledgeos exists but is not a folder, so state cannot be kept.")
        print(f"          Remove it: {state_folder}")
        passed = False
    else:
        print("  [OK] State folder usable.")

    print("\n[*] Checking Self.md sections...")
    self_path = vault / "People" / "Self.md"
    if not self_path.exists():
        print("  [ERROR] People/Self.md missing.")
        passed = False
    else:
        from knowledgeos.self_model import SECTION_ALIASES, load_self

        try:
            model = load_self(self_path)
            found = sorted(model.sections)
        except (OSError, ValueError) as exc:
            print(f"  [ERROR] Self.md sections could not be parsed: {exc}")
            passed = False
            found = []
        expected = sorted(SECTION_ALIASES)
        if found == expected:
            print(f"  [OK] All {len(expected)} sections parsed.")
        else:
            print(f"  [WARNING] Sections found: {', '.join(found) or '(none)'}")
            print(f"            Expected: {', '.join(expected)}")

        _check_approved_profile(vault)

    print("\n[*] Checking identity gate...")
    try:
        from knowledgeos.gate import ledger_health, list_open

        health = ledger_health(vault)
        pending = list_open(vault)
        if health["signed"] and not (health["rejected_rows"] and not health["rows"]):
            print(f"  [OK] Proposal ledger is signed ({health['rows']} entries, outside the vault).")
            print(f"       Key: {health['key_source']}")
            print("       This detects tampering with vault-side content. It is not a")
            print("       defence against a program that can read your whole disk.")
        elif health["signed"]:
            # Every row failed: nothing in the ledger is trusted, so do not call it healthy.
            print("  [WARNING] No ledger row verifies under this install's signing key.")
            print(f"            Key: {health['key_source']}")
        else:
            print("  [WARNING] No signing key available; the ledger cannot be verified.")
        try:
            from knowledgeos.gate import untrusted_proposals

            orphans = untrusted_proposals(vault, vault / "People" / "Self-Proposals")
        except Exception:
            orphans = []
        if orphans:
            print(
                f"  [WARNING] {len(orphans)} Self proposal file(s) are not in the ledger, so "
                "they cannot be approved:"
            )
            for path in orphans:
                print(f"            {path}")
            print(
                "            This install has no signing record for them: they came from another device, "
                "an older version, or a signing state that is missing here."
            )
            print(
                "            To approve them here, restore the signing-state backup of the install that "
                "made them. Otherwise propose them again on this device."
            )
        if health["rejected_rows"]:
            print(
                f"  [WARNING] {health['rejected_rows']} ledger row(s) failed signature "
                "verification and were ignored."
            )
            print(
                "            They were signed by a different key: this install's signing key was "
                "lost or replaced,"
            )
            print("            or the ledger came from another device or install.")
            print("            Those proposals cannot be approved here. Restore the signing key backup, or propose them again.")
        from knowledgeos.gate import vault_marker_mismatch

        mismatch = vault_marker_mismatch(vault)
        if mismatch:
            # The marker is a vault file; the binding is not. If they disagree, someone
            # edited the marker. The ledger stays where it was bound, so pending proposals
            # are still listed — this line is how the human finds out why the count they
            # expected is not the count they see.
            print(f"  [WARNING] {mismatch}")
        if pending:
            print(f"  [INFO] {len(pending)} Self proposal(s) waiting for you:")
            for item in pending:
                print(f"         {item['path']}")
            print("         Approve with: twinaatma self approve <file>")
    except Exception as exc:  # pragma: no cover - defensive
        print(f"  [WARNING] Could not read the gate ledger: {exc}")

    print("\n[*] Checking for sync conflict copies...")
    _check_conflict_copies(vault)
    print("\n[*] Checking what is not in memory...")
    if _check_policy(vault):
        _check_left_out(vault)
    else:
        passed = False

    print("\n[*] Checking toolkit assets...")
    try:
        from knowledgeos.resources import missing_assets, toolkit_root

        gaps = missing_assets()
        if gaps:
            print(f"  [ERROR] This install is missing: {', '.join(gaps)}")
            print(f"          Expected under {toolkit_root()} — reinstall the package or binary.")
            passed = False
        else:
            print(f"  [OK] Starter kit present in {toolkit_root()}.")
    except Exception as exc:  # pragma: no cover - defensive
        print(f"  [WARNING] Could not check toolkit assets: {exc}")

    print("\n[*] Checking Cursor hooks...")
    # The hook *config* is what matters now: `init` no longer puts executable code in the
    # vault, so a missing `.cursor/hooks/` is the healthy state, not "no hooks installed".
    # Checking the directory first meant that as soon as the code moved out, every
    # command was left unchecked — the guard would have silently stopped running.
    hooks_dir = vault / ".cursor" / "hooks"
    config = vault / ".cursor" / "hooks.json"
    if not config.exists():
        print("  [INFO] No Cursor hooks configured (only needed for the Cursor host).")
    else:
        if not _check_hook_interpreter(vault, hooks_dir):
            passed = False
    if hooks_dir.exists():
        clashes = sorted(
            p.name for p in hooks_dir.iterdir() if ".new" in p.name or p.name.endswith(".bak")
        )
        if clashes:
            print(f"  [WARNING] Unresolved hook conflicts: {', '.join(clashes)}")
            print("            Your originals were kept; review and merge them by hand.")
        else:
            print("  [OK] No unresolved hook conflicts.")
        for hook in sorted(hooks_dir.glob("*.py")):
            try:
                compile(hook.read_text(encoding="utf-8", errors="replace"), str(hook), "exec")
            except SyntaxError as exc:
                print(f"  [ERROR] Hook {hook.name} does not compile: {exc}")
                passed = False

    print("\n[*] Checking Notion configuration (optional)...")
    has_key = bool(os.environ.get("NOTION_API_KEY"))
    has_db = bool(os.environ.get("NOTION_DATABASE_ID") or os.environ.get("NOTION_DATA_SOURCE_ID"))
    if has_key and has_db:
        print("  [OK] Notion credentials detected in environment.")
    elif has_key or has_db:
        print("  [WARNING] Partial Notion configuration (need both key and database id).")
    else:
        print("  [INFO] Notion not configured; core TwinAatma does not need it.")

    print("\n--- Diagnostic Summary ---")
    if passed:
        print("[OK] Environment check PASSED.")
        return 0
    print("[FAIL] Environment check FAILED; resolve the errors above.")
    return 1


def main(argv: list[str] | None = None) -> int:
    from knowledgeos.vault_resolve import NotAVault, require_vault

    args = list(sys.argv[1:] if argv is None else argv)
    explicit = None
    if "--vault" in args:
        index = args.index("--vault")
        if index + 1 < len(args):
            explicit = args[index + 1]
    try:
        vault = require_vault(explicit)
    except NotAVault as exc:
        print(exc, file=sys.stderr)
        return 1
    return run_doctor(vault)


if __name__ == "__main__":
    raise SystemExit(main())
