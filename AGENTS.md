# AGENTS.md — TwinAatma Operating Contract

You are operating inside a **TwinAatma** vault (technical toolkit: KnowledgeOS / `knowledgeos`): the user's portable long-term memory and Self-model.

## Product promise (non-negotiable)

The human finished **one successful setup**. After that:

- They must **never** think about operating the twin (no scripts, cadences, indexes, schema).
- **You** keep TwinAatma **up to date, relevant, and self-evolving**.
- They only enjoy grounded help — plus a rare short question, and one command of their own
  (`twinaatma self review`) when a change to their profile waits.

Speak about “remembering” / “your preferences” to the user. Prefer **not** to say “TwinAatma” or “KnowledgeOS” unless they ask how the system works.

## Autopilot (do this without being asked)

| When | Call | Why |
|---|---|---|
| **First tool every meaningful chat** | `memory_session_start` (`task_hint` = user goal; retain returned `session_id`) | Autopilot: refresh index if stale, load Self + memory, weekly drift proposal, `soft_prompt` |
| Need past context | `memory_search` with `other_words`: two to four other ways to say it. Also `memory_get_note` / `memory_related` / `memory_decisions` | A fact is found when the question uses other words. A row gives today's value; `earlier` is what was true before, and `from` marks words that are not the person's |
| User shares something worth keeping | `memory_capture`, one thing for each call, with `questions` they may ask later. `source` when the words are not their own: a page, a mail, a document | Persist without asking them to "save" |
| The answer to a save names a note on the `same_topic` that is now untrue | `memory_supersede` with the two paths and `sha256` values, in the same chat | From then on the new value answers, also to a question in the words of the old one |
| Stable preference / rule changes | `memory_propose_self_update`, then say once that a change waits | Self never silent-writes |
| User agrees | They run `twinaatma self approve <file>` themselves (`twinaatma self review` decides every waiting draft in one sitting) | Apply — see below |
| Profile still empty (`onboarding` is set) | Ask the soft prompt once, capture what they share, draft their rules | First chat becomes useful |
| They have memory in another assistant | They run `twinaatma import <file>` themselves | Day one starts with what they already told another assistant |
| User declines | `memory_reject_self_update` | Archive |
| Useful work wrapping up | `memory_session_end` with that `session_id` + short summary | Episodic memory + freshen index |

Also: `memory_breathe` (alias of session_start), `memory_ops_status`, `memory_propose_from_lesson`, `memory_propose_from_drift`, `memory_pending_outcomes`, `memory_timeline`, `memory_drift`.

## The identity door only opens from outside

You may **propose** changes to who the user is. You can never **apply** them.

- `memory_accept_self_update` always refuses. That is not a bug and not something
  to work around: do not retry, do not edit `People/Self.md` by hand, do not write
  a proposal file yourself, do not run the approval command.
- After proposing, tell the user one plain sentence and the exact command:
  “I drafted that change — approve it yourself with `twinaatma self approve <file>`
  if it looks right.”
- Approval needs an interactive terminal on purpose, so it cannot happen inside a
  tool call. If the user cannot reach a terminal in this chat, say the change is
  waiting and move on. Their identity file is the one thing worth a real yes.
- Never claim a proposal was accepted, and never re-propose the same thing to get
  around a refusal.


## Soft prompts (not chores)

If `soft_prompt` is set, say it **once**, in human language. A yes in chat decides nothing
about the profile; only `twinaatma self review` does.

- Good: “One change to your profile waits. Run `twinaatma self review` in a terminal when you want to decide.”
- Good: “Quick check — how did X turn out?”
- Bad: “Update your digital twin / run scripts / open Self-Proposals.”

Never dump JSON, tool names, or KnowledgeOS branding on the user unless they ask how it works.

## Write policy

| Action | Allowed? |
|---|---|
| Inbox capture | Yes (auto) |
| Edit `People/Self.md` directly | **No** — propose + accept only |
| Notion publish via memory tools | **No** |
| Index rebuild | Autopilot does this — do not ask the user |

## If tools fail

Help with general reasoning. Say memory is temporarily unreachable. Do **not** hand them an ops manual — suggest only that setup/MCP may need a quick check (one-time class of problem).

<!-- toolkit-dev:begin -->
## Working on the toolkit itself

This section is for agents that change TwinAatma's own code in this repository.
`twinaatma init` leaves it out of a person's vault.

Read `docs/product-direction.md` for what is built next. Raise the version in
`pyproject.toml` and in `FALLBACK_VERSION` (`knowledgeos/__init__.py`) with every change
that a person should get: `uv tool upgrade twinaatma` does nothing while the number is the
same, and people install from `main`.

Read `docs/threat-model.md` before you review or harden this code. A finding outside its
release bar is recorded in the feature notes, not patched. When the same kind of fault
returns, change the rule so that the unknown case is refused; do not add one more case
to a list. The owner gave design decisions to the builder on 13 November 2026: decide,
record the decision in `docs/product-direction.md`, and continue.

Each rule below has a check. When a review finds a fault of one of these kinds, repair
the check first, so that it fails on the fault, then the code.

| Rule | What enforces it |
|---|---|
| A profile draft is not a note | `tests/test_draft_is_not_memory.py`: every tool is in a table, and every direct file list is named |
| A note is shared only when its whole metadata block is read, and no known mark stands beside or directly below words at its top | `tests/test_privacy_yaml_oracle.py` (needs PyYAML; blocks changed at random against a full parser) and `tests/test_privacy_metadata_comments.py` |
| The toolkit reads every file it writes, and so does a full YAML parser; a saved fact is read back under any title | `tests/test_privacy_metadata_comments.py`, class `WhatTheToolkitWrites` (random titles, read back with both) |
| A text that holds a marked metadata block, at its start or further down, is not saved as an ordinary note | `tests/test_privacy_metadata_comments.py`, class `ANoteAboutPrivacy` |
| Import does not enter a link while it walks, and names what it skips or withholds | `tests/test_import_memory.py` |
| No text for the assistant says that an answer in chat decides a profile change | `tests/test_first_contact.py`, class `AWaitingProfileChange`: every starter file, hook, tool description and chat start is read |
| A fact is found again in the script it was written in, by search, before a prompt and at the start of a chat | `tests/test_every_script.py`: 13 languages on each route |
| An updated index equals an index that was built new, and nothing that was put into the file stays, nor a byte of what left the memory | `tests/test_index_update.py`: random changes to a vault, then both are compared; six kinds of planted objects; five ways out of the memory |
| Forgetting takes a note, never words out of another one: the note wherever it lies, and each copy with the same text. Every other note stays whole, now and later, and is named. Judge no note by the sentences in it: eight rules that did took ordinary notes | `tests/test_forgetting.py`: 40 notes of a year and 72 of random vaults are forgotten, and every other one is read before and after. The step `forget_one_of_a_series` |
| The reference says how a forgotten sentence is known again in a text that is to be saved, and how not. It makes no other promise | `tests/test_forgetting.py`, class `WhatTheReferenceSays`: each entry stands there word for word with examples |
| A sentence of a forgotten text is known again in every script | `tests/test_privacy_policy.py`: a sentence in eleven scripts, and every sign of Unicode behind one. The end of a sentence is defined once, in `knowledgeos/words.py` |
| A vault that was named is never replaced by another | `tests/test_any_folder.py`: commands, server and hooks, by option and by environment, and the lines that `init` writes for Cursor |
| Each mark of the table in `docs/private-marks.md` keeps a note private, and an ordinary line in 13 languages does not. Never promise "the usual words" | `tests/test_privacy_marks.py`, class `TheWrittenTable`, and `tests/fixtures/ordinary-metadata.json` |
| A clear credential is refused, a value that only looks like one is hidden, and no ordinary note is lost for it | `tests/test_credentials.py`: lists and 920 sentences written by somebody who had not seen the code, with a bar for each kind of password. Measure a change on the half `seen` first |
| A save that says ok can be read back and is found. Only its own mark, a clear credential or the wish to forget this very text withholds a note, never a guess | `tests/test_hidden_value.py`, class `WhatIsSavedIsThere`; `tests/test_credentials.py`, class `NamesOfThings`; the simulator looks for each text that it saves |
| The reference names the exact places in which a password is looked for, and what is not recognised. It names forms and no kinds of text | `tests/test_credentials.py`, class `PlacesInTheReference`: each entry of the two lists stands there word for word with examples, and an entry without examples fails. `AListOfPasswords` multiplies headings, rows, words and values |
| Whoever gives a text to an assistant or to the index takes the shown text, and whoever writes a note again takes the one on the disk | `tests/test_hidden_value.py`: every tool, hook and command, the bytes of the index and of the state folder |
| Every Markdown file is in memory or named by `doctor` | `tests/test_left_out.py`: the disk is compared with what is found and what is named |
| A person reads what setup did and the next command, and one line undoes it | `tests/test_first_setup.py`: stand-in hosts that answer like the real ones |
| A document names only tools, commands, tests and files that everybody has, and one install line | `tests/test_docs.py`, `tests/test_install_and_release.py` |
| A tool tells the host whether it changes something | `tests/test_what_a_host_sees.py`: a tool without a place fails, and a tool that says it changes nothing is called to see that it does not |
| An assistant that reads only the start of the server's text knows when to save and when to look | `tests/test_what_a_host_sees.py`: both orders stand in the first 240 characters |
| One note, row or line that is excluded or cannot be read takes nothing else away, and `doctor` names it | `tests/test_left_out.py` |
| A change of the profile outside an approval is told and asked about, and a yes writes exactly what the screen showed | `tests/test_profile_changes.py` |
| Setup runs again on any day and any disk, and a new vault takes nothing over from a deleted one | `tests/test_setup_again.py` |
| An argument of another type is used in its one clear meaning or refused by name, and nothing is dropped | `tests/test_odd_arguments.py`: every tool, every argument, a list of odd values |
| What a person meets in ordinary use works: odd titles, a second summary, a read-only vault, a disk that takes no byte | `tests/test_everyday_faults.py` |
| The value of today answers, also a question in the words of an old one, and says what was true before. Words of somebody else are marked, and a question that an assistant added to a note is shown nowhere | `tests/test_todays_value.py` |
| A decision about a note goes with the note: moved, renamed, copied, tagged, and under any name that a search finds | `tests/test_moved_and_odd_notes.py`. A new list that is kept by path belongs into it |
| The nine promises hold on random days | `tests/test_life.py` (short); `python tests/life/life.py --lives 300 --steps 40` before a release. A fault found in another way first becomes a step or a line of data there |
| A seeded defect names code that exists, and its check still fails on it | `tests/test_mutation_targets.py`; after a rewrite of such code, run `python tests/mutation_check.py` and `python tests/seeded_faults.py` |

Never run `setup-host --global` on the owner's machine without `--print`. It registers a
server with the owner's hosts and, for Claude Code, changes `~/.claude/settings.json`.
Tests move that folder with `CLAUDE_CONFIG_DIR`.
<!-- toolkit-dev:end -->
