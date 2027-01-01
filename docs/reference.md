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

- Each fact becomes an ordinary note that says where it came from, and so does each answer that
  quotes it. The same file twice adds nothing.
- A paragraph of a single word is left out. A list entry of a single word is kept.
- A line that is a rule at its start ("Always …", "Never …", "I prefer …") goes into **one
  profile draft** for you to decide. A rule you rejected is not drafted again.
- An item is kept whole, however long it is. A rule goes into the draft as you wrote it. When the
  profile cannot take it so (a type such as `List<String>` looks like HTML), it stands there as
  code. A rule of one word, one of more than 600 signs and one with a block of code stay notes. The
  report counts the long ones.
- [A clear password or key](#passwords-and-keys) is left out. A file that marks itself
  private is left out whole. The report names each file that was skipped.
- One run writes at most 500 notes and drafts at most 12 rules. The same command goes on from
  there. A folder with more than 200 text files needs `--many-files`.
- `--dry-run` counts and writes nothing.

## What an answer holds

The assistant that saves a fact adds a few questions that the fact answers, and the one that
looks for it adds other words for the same thing. So "Which foods are dangerous for me?" finds "I
am allergic to peanuts". The toolkit has no language model of its own and needs none.

- **Today's value.** When you tell something that has changed, the assistant sees the older note
  and connects the two. From then on the new value answers, and the old one stands beside it only
  as what was true until that day. No file is deleted or changed. You can move, rename or copy both
  notes, or give them a tag: the old value stays old. A note that you wrote by hand is known again
  by its words, or by its name with half of its sentences. When all of that changes at once, it
  counts as a new note.
- **Whose words they are.** What came from a web page, a mail or a document is marked with where
  it came from, so it is not taken for something you said. A summary of a chat is marked as one: your
  assistant wrote it, and what changed later is not in it.
- **Few words.** An answer holds the notes that match best, and of a long note the passage that
  matches.

The added questions stand in the metadata of the note, under `questions`. You can read, change and
delete them there. They help to find the note and are never shown as a fact.

Two limits. Whether a new fact makes an older one untrue is the judgment of your assistant. When
it does not connect them, both are given, each with its date. And a note with many facts, such as
the minutes of a meeting, is given as it is when only one of them changed.

[The comparison](../tests/compare/README.md) with a folder of Markdown files and with a page
search has the numbers, and the command that makes them.

## Forgetting

Ask your assistant to forget a note. The file stays where it is, and no assistant gets it any
more, not by its name and not by a question. This is what happens to your other notes:

- **A copy goes too.** A note with the same text is forgotten with it, whatever its file name and its
  tags are, and whenever it was saved. Your assistant hears which ones these are. Another title, or a
  line of your own in the metadata (`date: 2026-12-30`, `place: Pune`), makes another note. Lines that
  TwinAatma writes too (`project`, `status`, `created`, `description`), the target of a link and a `#tag` do not. So
  two daily notes that say only "Ran 5 km." are copies.
- **The note stays forgotten when you tidy**: in another folder, under another name, with another
  tag. Two cases are a new note: you wrote the file yourself, and both renamed it and changed its
  text; or you gave a copy another title or wrote something new into it, and the forgotten file is still there.
  When that file is gone, a file with its name that holds half of its sentences counts as the forgotten note.
- **Every other note stays whole**, also when it holds a sentence of the forgotten one: the minutes
  of two meetings name the same people. Your assistant hears which notes say such a sentence,
  the rarest sentence first, and asks you whether to forget them too. `twinaatma doctor` names them later,
  when at most three notes say the sentence.
- **Your profile stays as it is.** When it tells the fact too, your assistant drafts the change, and
  [you decide](#how-a-change-to-your-profile-is-decided).
- **What the forgotten note had replaced is not true again.** When "the rent is 950" had replaced "the rent is 900",
  nobody gets either of them. Your assistant hears it. Tell it what is true now.
- **An assistant does not save a forgotten sentence again**, as long as no other note says it. It
  hears which sentence of the new text that is, and can save the rest. What you write into another file
  yourself is in memory again. The forgotten file stays forgotten, whatever you write into it, and `doctor` says so.

In a text that an assistant wants to save, a sentence of the forgotten note is known again:

- in other capitals and with other signs around it, in bold or as a link
- behind a date, a tick box, a bullet or a name, as a quotation, in a table, in a comment, in the metadata and as the title
- broken over two lines
- by eight words in a row, also inside another sentence

It is not known again:

- in other words ("My home is in Pune" for "I live in Pune")
- inside a longer sentence, when it has fewer than five words ("We had dinner") or stood beside other words on its line ("Mira: Maya lives upstairs")
- three words behind a name ("Mira: Lena is pregnant" for "Lena is pregnant")
- two words ("Next steps"), a title or a heading of fewer than five words and a table cell of fewer than four, when the note holds something longer
- a line of a template, and a sentence that another of your notes says
- the name of a client or a person on a page of their own or in a list ("Client: IBM India Ltd")

A summary of a chat can tell the same fact in other words. So your assistant also hears which notes
are nearest to the forgotten one.

Forgetting has no undo. To bring a fact back, say it in other words.

Until version 0.6.3 a note was also kept back when it only held one sentence of a forgotten one. After the update it is whole
again, and that sentence with it. Run `twinaatma doctor` once: it names such notes.

## Private notes

The memory never gives an assistant a note with a line such as `privacy: private` in its
metadata. These marks work too:

- `private: true`, `confidential: true`, `secret: yes`, `personal: true`
- `visibility: private`, `sensitivity: high`, `access: private`, `status: private`
- `tags: [private]`. The tag `personal` is no mark, because people file ordinary notes under it.
- `public: false`, `share: no`

[Private marks in twelve languages](private-marks.md) has the same marks in German, French, Spanish, Portuguese,
Italian, Russian, Arabic, Hindi, Thai, Chinese, Japanese and Korean, each one written out. Count on no other
word of these languages, and use the English mark when yours is missing there.

After a key about privacy, only these words open a note: `ordinary`, `public`, `shared`, `open`,
`normal`, `none`, `low` and the like, or a plain no (`false`, `no`, `off`, `0`, `null`, `~`, empty).
`visibility` and `sharing` ask who sees the note, so there a no or `none` keeps it private.
A word that the toolkit does not know keeps the note private, and `twinaatma doctor` names it.

A note also stays private when its metadata has a form that the toolkit does not read (a
`{...}` mapping that is not JSON, a tag, an anchor). Write plain `key: value` lines to share it.
`doctor` tells you about these notes.

Two rule lines with nothing or only words between them are no metadata. When a mark such as
`privacy: private` stands beside those words or in the first lines below them, written as in a metadata
block, the note is private too. There only a word that the toolkit knows counts, so `Private: call mom` is
ordinary writing, and a mark with Markdown around it (`**privacy:** private`) is none.

Only the metadata counts. A folder with the name `Private`, a `#private` in the text and a line
`privacy:: private` below the metadata are no marks, and such a note is given.

The vault is an ordinary folder. An assistant that you let read files there can open a private
note itself, like any other file of yours.

## Passwords and keys

The toolkit does two things with them.

**A clear one is refused.** A text that holds one is not saved, and a note that holds one is not
given to an assistant. These are clear:

- the keys of about 40 services (OpenAI, GitHub, AWS, Slack, Stripe, Google and others), private
  key blocks, and an address with a password in it
- a password, a key or a token of eight signs or more that mixes letters and numbers and stands directly
  beside its word: "password: Kaffee2024!", "the password is Kaffee2024!"
- a PIN directly beside its word, a card number, recovery codes and the seed words of a wallet

**A value that only looks like one is hidden, and the note stays.** People also write "I changed the
password for the photo site, it is now HERON2024". Such a value can as well be the name of a server, so
the note is saved and found, and an assistant reads `(hidden, it looks like a password)` in the place of
that one word. The file keeps the value. Only the title and the file name of a new note are made without it. A new text is
refused when such a value can be nothing else, as "Kaffee2024! (tax site password)".

The value is looked for in these places. Count on no other. The words for a password are known in about 15 languages.

- in the sentence with the word for a password
- in the line just below that sentence, when the line holds only the value. It can stand behind a bullet when the sentence ends with a colon
- in a table, in the column that is called "Password"
- in a list below a heading or a line that only says so ("# Passwords", "**Passwords**", "Here are my passwords:"), when each entry
  has a bullet, a number or a colon
- in an entry that an import took out of such a list, when the heading stands in the imported file
- in a note with a name of at most three words that says so ("Passwords", "My passwords", "Family passwords 2026")
- a door code or a PIN of four to eight numbers, in a sentence that names a code and what it opens

A hidden value stands in no answer (one that repeats the question says what the question said), not in the search index and
not in what the toolkit keeps about a chat. One other place keeps it: when your own profile holds one, so does the signed copy of the profile that you approved, which lies outside the vault.

**No guess takes a note away.** Only a clear one, a [privacy mark](#private-notes) and a forgotten text do. What was
saved with "ok" can be read back. A clear one is known by its form. So a long number that stands directly below the word "password"
can rarely be taken for one. Then the save says so, and `doctor` names the note.

**The name of a file is always said**, because every answer names its note. So give a file such as "Wifi password
Otter2031.md" another name. A clear one in the name, as in "Wifi password Kaffee2024!.md", keeps the whole note back.

`twinaatma doctor` names the notes with a hidden word and the line, and the files whose name looks like it says a password. It can
hide the wrong word: a name with a number, on a line that speaks of a password. Then take the word "password" out of that line.

This is a help and no lock. Models that had not seen the program wrote sentences and notes with 13 kinds
of passwords, in 15 languages. Each number is the lowest of several such sets, rounded down:

| Text | Kept back |
|---|---|
| A sentence with a word for a password | 9 of 10 |
| A whole note with a login, one in five without such a word | 8 of 10 |
| A sentence with a door code or a PIN | 4 of 10 |
| 1,000 ordinary notes | none withheld; one refused at the save; one word hidden in 13 of them |

So a login that no assistant may see belongs in a password manager, or its note gets the mark
`privacy: private`.

A number about such a thing (`token_count=4200`, `password_length=12`) and a name made of words
(`token_model=gpt-4o-mini`, `password_hash=argon2id`) are ordinary text. So is a word that stands
for a key (`your-api-key`, `xxxxxxxx`). A random key that only happens to hold such a word is a key.

These are not recognised, and an assistant gets them:

- a password of ordinary words ("my password is sunshine"), and one with fewer than six signs
- most passwords in a text without a word for one ("Netflix: hunter22", "login: hunter22"), also below "Logins" or "PINs"
- a list of another form: below a line that is no heading, entries without a bullet, a number or a colon ("Wifi - Otter2031")
- a list in a note with a longer name ("Online accounts and passwords") or with a number that is no year ("Passwords v2")
- a list in an imported file that says only in its file name what it holds. Write "# Passwords" above the list first
- the key of a program that you bought ("Key: 7H2K-99PL-QQ31"), and a door code with a letter in it
- a bank account number, and the number of a passport

## A note that is not in memory

A note is a file in the vault that ends in `.md`, in any folder but three kinds: `Templates/`, which holds
patterns for new notes, folders of programs (`node_modules`, `venv`), and hidden folders of tools such as
`.git`, `.obsidian` and `.trash`. `AGENTS.md` and `CLAUDE.md` are instructions for assistants and no notes,
in any folder. In the main folder that holds for every spelling of the two names. In another folder a file with another
spelling, such as `Tools/Claude.md`, is a note.

One file that cannot be read takes nothing else away. `twinaatma doctor` names the Markdown files that are
not in memory although you did not ask for that, up to 20 for each reason and then the number of the others, with the reason and what brings it back: an old
encoding, a missing right, a link, a file with two names, a file in one of the places above (without the hidden
folders), a note whose newer one was deleted. An answer to an assistant says how many
files could not be read. When the name of a file is what keeps it back, `doctor` says its folder and the day it was
changed. In a vault that cannot be written, or on a full disk, a chat starts with your profile
and your notes, questions are answered, and the assistant hears that nothing is kept. The search
index on the disk stays as it is until it can be written again. Until then each question is
answered from the notes themselves, which takes longer.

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

In any other case `People/Self.md` stays as it is. When you approve a draft that replaces a
section, other drafts that would replace the same old text are closed, and the screen says so.
Drafts that add something stay open.

**When the file was changed in another way.** You may edit `People/Self.md` yourself. An assistant
that writes files could do it too. The toolkit cannot tell the two apart, so it tells you: every
place that gives the profile says that it was changed outside approval and names the lines, and
`twinaatma self review` shows the change. There `y` makes it your approved profile, `r` puts the
approved text back, and anything else leaves it. You are asked once for each change. Nothing is
blocked and nothing is put back by itself.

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
`%LOCALAPPDATA%\TwinAatma` on Windows. It also holds a copy of the profile as you last approved
it. A backup, or a move to another computer, takes the vault
**and this folder**. Without it your notes and your profile are still complete, but drafts that
wait have to be drafted again. What you asked to forget stays forgotten: the vault holds a copy
of that list. The copy can only withhold more, never less. It is the only one after such a move, so
whoever deletes or overwrites it then brings the forgotten notes back. An older backup of the vault that you put back then does
that too: what you forgot after that backup has to be forgotten again.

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

## What a tool accepts

For those who write a host or a script. The arguments of a tool are read by its own schema. A
value with one clear meaning is used in it: `"health, sport"` is two tags, `"false"` is no, and a
number is a text where a text belongs. A count that is no count means the usual one. Any other
value is refused with the name of the argument, and a tool that saves refuses a name it does not
know. In each of these cases nothing was done.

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
