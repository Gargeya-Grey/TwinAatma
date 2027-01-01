<p align="center">
  <img src="docs/brand/twinaatma-header.gif" alt="TwinAatma — pixel art brain among galaxies, your cognitive twin" width="720" />
</p>

<h1 align="center">TwinAatma</h1>

<p align="center">
  <strong>The memory you own and carry between AI assistants</strong> — and that no agent can quietly rewrite.
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9%2B-blue.svg" alt="Python 3.9+" /></a>
  <a href="https://obsidian.md/"><img src="https://img.shields.io/badge/Obsidian-compatible-purple.svg" alt="Obsidian compatible" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="MIT License" /></a>
</p>

*Twin-AAT-maa: twin + aatma, the Hindi and Sanskrit word for self.*

Every assistant now remembers you, but each one keeps that memory on its own servers,
and you cannot take it with you. TwinAatma keeps it on your disk instead:

- **You own it.** Plain markdown files in a folder. No account and no cloud.
- **You carry it.** Any assistant that speaks MCP can use the same memory: Claude Code,
  Codex, Cursor, VS Code, Claude Desktop, Windsurf. You can bring in what another
  assistant already knows about you.
- **No agent can quietly rewrite it.** Agents save facts freely. Your profile
  (`People/Self.md`) changes only when you read the change and say yes in a terminal.
  A tool call cannot do that for you.

Tell Claude Code on Monday that your staging database is in Frankfurt. Ask Codex on Thursday
where it is. It knows.

## First day

About five minutes, on macOS, Windows or Linux.

**1. Install.** TwinAatma is installed with [uv](https://docs.astral.sh/uv/), which also gets
Python when you have none. If you do not have uv yet:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

On Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Open a new terminal window. Then:

```bash
uv tool install https://github.com/Gargeya-Grey/TwinAatma/archive/refs/heads/main.zip
```

**2. Make your vault,** the folder that holds your memory:

```bash
twinaatma init brain --name "Your Name"
cd brain
```

**3. Connect the assistant you use.** Once is enough, for every folder you work in:

```bash
twinaatma setup-host --host claude-code --global
twinaatma setup-host --host codex --global
```

For Claude Code this also adds two entries under `hooks` in `~/.claude/settings.json`, so that
your memory is read before each answer. Add `--print` to see what a step would do. For Cursor,
open the vault folder in it. The assistant lists the server as `knowledgeos`, the name of the
toolkit inside. [Other hosts](docs/reference.md#what-setup-changes) take one
more step.

**4. Chat.** Start a new chat in any folder and tell the assistant something to remember, in any
language. Then ask for it in another chat.

**5. Bring what another assistant already knows (optional).** Ask that assistant to "list
everything you remember about me as a bulleted list", save the answer as a text file, then:

```bash
twinaatma import ~/Downloads/assistant-memory.md --label "ChatGPT memory"
twinaatma self review
```

[Try it in ten minutes](docs/try-it.md) is the same path with the expected result of each step.

## After that, just chat

| When | What happens |
|---|---|
| A chat starts | The assistant gets your profile and the notes that matter |
| You say something worth keeping | It is saved as a note. You do not have to say "save" |
| You state a rule or a preference | The assistant drafts a change to your profile and tells you once that it waits |
| You run `twinaatma self review` | You read each waiting change: `y` applies it, `d` discards it |
| A useful chat ends | A short summary is kept |

There is no index to rebuild and nothing to tidy. The one thing that stays yours is the yes to a
change of your profile.

## Is it more than a folder of notes?

One invented person, one year, 317 notes in five languages. An AI model of another company, which
had not seen the program, wrote the year and the 100 questions. The same facts and the same searches went to each memory:

| | One big file | Folder and `grep` | Page search | Page search with added questions | TwinAatma |
|---|---|---|---|---|---|
| The right fact is in the answer | **86 of 86** | 69 of 86 | 73 of 86 | 82 of 86 | 81 of 86 |
| An old value, with nothing that says it is old | 26 | 14 | 15 | 18 | **1** |
| A note marked private is handed over | 9 | 5 | 7 | 6 | **0** |
| Words the assistant reads for one question | 10,790 | 256 | 248 | 255 | **135** |
| Words in each new chat, before any question | 10,790 | **0** | **0** | **0** | about 2,200 |
| Seconds for one search | **0.00** | **0.00** | **0.00** | **0.00** | 0.12 |
| Right answers of a real assistant, 20 questions | 18 | 17 | 15 | 18 | 19 |

What it says, also where TwinAatma loses:

- One big file finds everything, and costs its whole length in every chat. When somebody corrects that file
  by hand after every change, it holds no old value either (82 of 86 right, 9,072 words).
- Finding comes mostly from one idea: your assistant saves each fact with a few questions that it
  answers, also in English when the fact is in another language. A page search that is given the
  same questions finds one fact more.
- What is left to TwinAatma is that it knows which value is true today, keeps a private note to
  itself, and says it in about half the words. A real assistant took no old value for the present one
  from any of these memories, because it read the dates.
- It costs about 2,100 words in each new chat, for the tools and the rules, and about 900 more when
  the assistant reads your profile and the nearest notes at the start. In Claude Code about 280 words
  come before each answer, and 415 at most in this test. In a chat where you ask nothing about yourself, those words are the price.
- With 20 questions, one or two right answers more or less are chance.
- The 100 questions were asked of version 0.6.0. The ranking has not changed since then. The words in each
  new chat are those of 0.6.4.

[How it was measured](tests/compare/README.md), with the targets that were written down first, the
three that were missed, and the command to run it yourself.

## Update and undo

```bash
uv tool upgrade twinaatma
```

Then start your assistant again: a chat that is still open keeps the old version, and can say that
the memory is unavailable. If two computers share a vault, update both. If you forgot a note with
0.6.3 or older, run `twinaatma doctor` once: it names the notes that say a sentence of it and are given again.

To undo everything, in this order:

```bash
twinaatma setup-host --host claude-code --global --remove
twinaatma setup-host --host codex --global --remove
uv tool uninstall twinaatma
```

Your notes stay in your vault folder. They are plain files, with or without TwinAatma.
One small folder outside the vault stays too, with the record of your decisions:
`~/.local/share/TwinAatma` ([Windows](docs/reference.md#where-things-are)). Keep it if you may
come back; delete it if you will not.

## If something does not work

- `twinaatma: command not found`: run `uv tool update-shell` and open a new terminal window.
- `twinaatma doctor` checks the vault and says what is wrong.
- No uv? `pipx install` and `pipx upgrade` work with the same address.
- Anything else: [open an issue](https://github.com/Gargeya-Grey/TwinAatma/issues). Please leave
  private notes out of it.

## Privacy, in plain words

TwinAatma sends your notes nowhere. When an assistant uses a note in a chat, that text goes to
the company that runs the assistant, like the rest of the chat. The memory does not hand out a
note [marked `privacy: private`](docs/reference.md#private-notes).

The yes to a profile change holds against an assistant that uses its memory tools, also when a
text it read talked it into something. It does not hold against a program that you let run any
command on your computer. [The threat model](docs/threat-model.md) says where the line is.

## More

- [Reference](docs/reference.md): hosts, import, private notes, commands, where things are
- [Guarantees and their tests](docs/guarantees.md)
- [What is built next](docs/product-direction.md)
- [Contributing](CONTRIBUTING.md) and [security](SECURITY.md)
- [AGENTS.md](AGENTS.md): what the assistant is told to do
