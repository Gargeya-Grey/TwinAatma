# Reference

The details behind the [README](../README.md). You do not need this page to use TwinAatma.

## What setup changes

`twinaatma init <folder>` makes the folders, your profile `People/Self.md`, the rules for the
assistant (`AGENTS.md`), a configuration for Cursor and a search index. It never overwrites a
file: when a file of yours has the same name, the new one is put beside it as `*.new` and
named. `--dry-run` shows the plan and writes nothing. The vault holds data only. The programs
stay in the installed toolkit, so a change to a note never changes what runs.

`twinaatma setup-host --host claude-code --global` registers the vault through the `claude`
command. Claude Code has a memory of its own and uses that one first, so this step also adds
two entries under `hooks` in `~/.claude/settings.json`. One shows the assistant your profile
when a session starts. The other shows it the saved notes that match, before each prompt. They
change no note and not your profile. Everything else in that file stays, and `--no-hooks`
skips the two entries.

`twinaatma setup-host --host codex --global` registers the vault through the `codex` command.

Add `--print` to see what a step would do. Run a step again after you moved the vault: the new
place takes over. Add `--remove` to undo it.

Other hosts:

| Host | How |
|---|---|
| Cursor | Open the vault folder. Its configuration is in `.cursor/mcp.json`. After a move: `twinaatma setup-host --host cursor --write` |
| VS Code | `twinaatma setup-host --host vscode --write` inside the vault |
| Codex, in the vault folder only | `twinaatma setup-host --host codex --write`. It keeps your other settings. A merge into an existing file needs Python 3.11 or newer |
| Claude Desktop, Windsurf | `twinaatma setup-host --host claude-desktop --print` (or `windsurf`), then paste the result into the MCP settings of the app |

Claude Code and Codex are the two that were tried in real chats.

## Import

`twinaatma import <file or folder>` reads a text or markdown file: an export from another
assistant, a `CLAUDE.md`, an `AGENTS.md`, or a folder of agent memory files. It only reads the
source.

- Each fact becomes an ordinary note that says where it came from. The same file twice adds
  nothing.
- A paragraph of a single word is left out. A list entry of a single word is kept.
- A line that is a rule at its start ("Always …", "Never …", "I prefer …") goes into **one
  profile draft** for you to decide. A rule you rejected is not drafted again.
- What looks like a password or a key is left out. A file that marks itself private is left out
  whole. The report names each file that was skipped.
- One run writes at most 500 notes and drafts at most 12 rules. The same command goes on from
  there. A folder with more than 200 text files needs `--many-files`.
- `--dry-run` counts and writes nothing.

## Forgetting

Ask your assistant to forget a note. The file stays where it is, and no assistant gets it any
more: not by its name, not by a question, and not when a sentence, the title or a long heading
of it stands in another note. A line that comes from a template, or a heading that another of
your notes has too, hides nothing.

Forgetting has no undo. When you say the same sentence again, the memory does not save it, and
the assistant hears why. To bring back a forgotten fact, say it again in other words: "I live in
Pune" can come back as "My home is in Pune". `twinaatma doctor` counts what is forgotten, and
names each note that is hidden because it quotes it.

## Private notes

The memory never gives an assistant a note with a line such as `privacy: private` in its
metadata. The same is true for `sensitivity` and other privacy keys, unless the value says that
the note may be shared: `ordinary`, `public`, `shared`, `open`, `normal`, `none`, `low`, or a plain no
(`false`, `no`, `off`, `0`, `null`, `~`, empty).

A note also stays private when its metadata has a form that the toolkit does not read (a
`{...}` mapping that is not JSON, a tag, an anchor). Write plain `key: value` lines to share it.
`twinaatma doctor` counts both kinds.

The vault is an ordinary folder. An assistant that you let read files there can open a private
note itself, like any other file of yours.

## How a change to your profile is decided

An assistant drafts a change. `twinaatma self review` shows you each waiting draft: `y` applies
it, `d` discards it, anything else keeps it for later. `twinaatma self approve <file>` decides
one. Both need a real terminal, so an assistant cannot do this inside a chat. The tool
`memory_accept_self_update` always refuses, by design.

A draft is applied only when all of this is true:

1. The toolkit made it. A signed record of each draft is kept outside the vault.
2. It still waits: it was not applied, rejected or replaced.
3. Its text is the text that was recorded.
4. The section of your profile has not changed since the draft was written.
5. The change keeps the headings of the profile, holds visible text, and does not delete most of
   a section unless the draft says that it means to.

In any other case `People/Self.md` stays as it is.

## Where things are

```text
brain/
├── Inbox/          new captures
├── Concepts/       ideas and principles
├── Projects/       active work
├── Experiments/    things you test
├── Research/       longer investigations
├── Decisions/      what you decided, and why
├── People/         Self.md (your profile) and people you know
├── MOCs/           maps of notes
├── Templates/      starting points for notes
├── Assets/         images and attachments
├── Archive/        retired material
├── .cursor/        configuration for Cursor
└── .knowledgeos/   state of the tool; can be built again
```

The signed record of your decisions lives **outside** the vault, because a record that an
assistant can write to protects nothing: `~/.local/share/TwinAatma` on macOS and Linux,
`%LOCALAPPDATA%\TwinAatma` on Windows. A backup, or a move to another computer, takes the vault
**and this folder**. Without it your notes and your profile are still complete, but drafts that
wait have to be drafted again. What you asked to forget stays forgotten: the vault holds a copy
of that list. The copy can only withhold more, never less.

## Commands

```bash
twinaatma doctor                   # is everything in order?
twinaatma validate                 # check the metadata and the links of the notes
twinaatma self pending             # which profile changes wait
twinaatma self review              # decide them
twinaatma self summary             # your profile as JSON
twinaatma import <file|folder>     # bring in memory from another assistant
twinaatma ids assign [--write]     # give notes stable ids
twinaatma setup-host --help        # every host and option
twinaatma memory list              # the tools an assistant gets, for debugging
```

A command uses the one vault that this computer knows and says which. With several vaults, name
one with `--vault <folder>`.

## How it works

```text
Obsidian or any editor  <-- markdown you own -->  your vault
                                                      ^
                                                      |  MCP, on your computer
                                                      v
                                     Claude Code, Codex, Cursor, any MCP host
```

| Part | What it does |
|---|---|
| Vault | Markdown files. The only source of truth |
| Index | A search index (SQLite) that is built from the files and can be deleted at any time |
| Gate | The only way into `People/Self.md`, behind your yes |
| Autopilot | Keeps the index current and drafts changes, without chores for you |

The name of the Python package is `knowledgeos`, an older name. It appears in some files and
settings.
