# Product direction

13 November 2026. This page says what TwinAatma is for, how progress is measured,
and what is built next. It replaces the proof count as the steering measure.
The proof record of October is in the history of the repository
(`docs/verification-status.md` at commit `69bec1e`).

## The promise

One memory and one self-model that belong to the person, work in every AI tool they
use, stay current without chores, and that no agent can rewrite without the person's
yes.

## Why the direction changed

From 19 October to 28 October the work was steered by one number: verified outcomes
of a fixed 54-outcome rubric. The number moved 37, 41, 15, 34. It moved mostly because
each product edit made earlier proof stale, not because the product changed for a
user. In that period:

- No user-facing capability was added.
- Startup at 10,000 notes went from 19 seconds to 27 seconds (formal baseline of
  25 October against the medians of 28 October), because each repair added checks to
  every request.
- 31 of the 54 outcomes cover integrity, privacy and data safety. About 5 cover
  whether the help is useful.

A count of proofs rewards proof. It does not reward a product that someone installs
and keeps.

## What a new user meets today

Measured on 13 November on a fresh vault, source revision `5acd4c5` plus the
uncommitted repairs:

| Step | Result |
|---|---|
| Profile after setup | Five sections that say "Unknown". They stay that way until an agent drafts a change and the person approves each one in a terminal. There is no import and no first-run interview. |
| `memory_search` with a plain question | 5 of 7 questions returned nothing, for example "what database did we pick for billing" against a note that says "use Postgres ... for the billing service". |
| `memory_capture` without a title | Refused: "memory_capture requires title". |
| First startup context | The starter vault's own help pages are returned as relevant memory. |
| Starter `AGENTS.md` | Contains an internal "resume paused project work" section. |
| Where memory works | For Cursor, Codex and VS Code, setup writes project files inside the vault, so memory loads only in chats opened there. For Claude Desktop and Windsurf it prints a config to paste by hand. |
| Hosts | Cursor, Codex, VS Code, Claude Desktop, Windsurf. Not Claude Code. |
| Speed at 1,000 notes | Within the owner-approved limits (p95 startup 2.0 s, recall 0.9 s; formal baseline, 25 October). |
| Speed at 10,000 notes | Startup 27 s, recall 15 s, capture 13 s (medians, 28 October). The limits are 5 s and 2 s. |
| Install | Source checkout or a locally built binary. No package index, no one-line install. |

## The market, November 2026

Reported by a research worker on 13 November from public sources; not re-checked
line by line.

- Every large assistant now has built-in memory. Claude and Gemini import memory from
  rivals. None exports memory in a form another vendor reads.
- Cursor removed its memory feature. Windsurf's default agent keeps none. Limitless
  closed after an acquisition. People lost memories each time.
- The plain "markdown + SQLite + MCP + Obsidian" slot is taken by basic-memory
  (about 4,600 GitHub stars, semantic search, a paid cloud). Hosted vector and graph
  memory is a funded, crowded field (Mem0, Zep, Supermemory, Cognee, Letta).
- Memory poisoning is documented and unsolved. Microsoft reported 31 companies
  planting memory instructions in "Summarize with AI" buttons (February 2026).
- A folder of markdown files with YAML frontmatter is becoming the portable format
  (Google's Open Knowledge Format, June 2026; AGENTS.md under the Linux Foundation).
- Tools that spread have a one-command install inside the agent host and show value
  in the first session.

## Position

TwinAatma is **the memory you own and carry between assistants, that an agent cannot
quietly rewrite**.

Three things no competitor found in the research combines:

1. **Carry.** Bring memory in from any assistant, use it in every host, write it back
   out as the files other tools read.
2. **Identity under your signature.** Values, rules and anti-goals live in one file.
   Agents propose; only the person approves, outside the chat.
3. **Tamper resistance.** Signed approval records outside the vault, notes treated as
   evidence and never as instructions.

Not worth competing on: hosted vector memory, benchmark leaderboards, and memory for
one coding repository (the hosts ship that themselves).

The core stays: markdown the person owns, a local MCP server with no dependencies,
the terminal approval boundary, and the integrity tests.

## How progress is measured

The gate is real use, not an internal count. A release is ready when a person who did
not build it can install it, connect one host, and get a remembered fact back in a
later chat without help.

| # | User outcome | Check | Target | 13 Nov |
|---|---|---|---|---|
| 0 | Real people use it and return | People outside the project who complete the first journey, and how many use it again within a week | 3 complete; 2 return | 0 |
| 1 | A real host chat works end to end | A genuine chat in a supported host starts memory, captures a fact, and a second chat recalls it | pass in 2 hosts | Codex CLI passed on 19 October bytes; not rechecked |
| 2 | Useful on day one | After setup plus one import, the first startup context holds imported memories, and one profile draft waits for review | pass | fail |
| 3 | Plain questions find the note | Share of plain-question cases where `memory_search` offers the expected note in its first 5 rows. A note that holds every word is in `ranked`. A note that holds only some words is in the separate `possibly_related` list, so a partial match is never presented as the answer. | 90% or more | 2 of 7 |
| 4 | Works wherever the person chats | User-level setup, so memory loads in every project | Claude Code and Codex | 0 |
| 5 | Clean first contact | Fresh vault: no starter page returned as relevant memory; no internal text in starter files | pass | fail |
| 6 | Safety holds | Full regression suite and mutation check | green | see the table below |

Row 6 is a gate. A change that breaks it does not ship. The 54-outcome rubric is
retired: see "The acceptance programme is removed" below.

Rows 1 to 6 can all pass with no user. Row 0 cannot, and it decides what is built
after 0.5.

### The finish line, 28 December 2026

"Finished" means that a person can use it, and pass it on, without the builder beside them. It
rests on five points, all on the released version, installed by the line in the README:

1. **Repaired.** Every fault of the bug hunt of 28 December stays repaired, and a stop at any
   file operation leaves only harmless temporary files.
2. **Watched.** The checks find such faults without help, measured by putting the old faults back.
3. **Smarter,** measured against a folder of Markdown files and against plain page search.
4. **Met by a stranger** who has only the README.
5. **Two verdicts** that say yes: the builder's, and one of an independent reviewer who starts fresh and has
   seen none of the work. It was of another vendor until 29 December. Since 30 December it is Claude
   Opus 5.6 at its highest setting, by the owner's order. The builder uses the same model, so its yes counts for a
   little less, and the report says so.

### State after the 0.5 work

The column "13 Nov" above is the state before the work. This is the state after it.
The work was merged into `main` on 13 November (`1ca581f`), and the first day on any
machine was finished on 25 December (version 0.5.0). Each line says how it was checked.

| # | State | How it was checked |
|---|---|---|
| 0 | 0 | No outside tester yet. This row needs the owner. |
| 1 | Works in Claude Code and in Codex, and from one to the other | 25 December, on a Mac, installed with uv in an empty home: a fact told to one assistant came back in a new chat of the other, in another folder. Facts told in English, Japanese, Hindi and German were asked for in the same language. The builder's own login was used, so a tester's chat still counts for more. |
| 2 | Pass in the source journey | `first_day.py`: after one import the next startup context holds the imported preference and one profile draft waits. No model call. |
| 3 | The suite's plain-question cases pass | `tests/test_first_contact.py`. The older 7-case count was not run again. Known miss: a question that shares no word and no concept cluster with the note. |
| 4 | Pass | 25 December: the real `claude` and `codex` commands registered the vault in an empty home, a second time after the vault was moved, and `--remove` took it out again. |
| 5 | Pass | `tests/test_first_contact.py` and `first_day.py`. |
| 6 | Full suite green on the commit that holds the sixth-review repairs and the reminder repair | 1274 tests, 33 skipped, run alone on Windows with Python 3.13 (1273 at `19129c2`, 1269 at `ab3651b`, 1249 at `a0171e0`). `tests/score.py` reported 100.0 across 71 scenarios on the same code, and `first_day.py` 37 of 37. Commit `fd1bac1` between the two was red on 15 tests: its reader refused the JSON record of an outcome. It was committed after focused tests only; the next commit repaired it. On Python 3.11 only five changed test files were run here; CI runs the whole suite on 3.11 and on Linux. The mutation check was first run on 13 November, after that suite: 8 of its 51 seeded defects named code that this branch and the October work had rewritten, so they were not applied. They are written again for the present code, every seeded defect is caught, and `tests/test_mutation_targets.py` now fails in the ordinary suite when a seeded defect loses its place. |

### What real Claude Code chats showed

Claude Code has a memory of its own, and the model prefers it. With the memory
server only registered, the model called it in 0 of 3 chats in one run and in 1 of 4
in another, and both "remember this" chats saved to the host's memory, not to the
vault. So registration alone does not deliver the product in Claude Code.

`setup-host --host claude-code --global` now also sets two hooks. One shows the
approved profile and how to use the memory when a session starts. The other shows
the matching notes before each prompt. With the hooks from a clean install, the
model called the memory server in 6 of 6 chats, both "remember this" chats saved the
fact and drafted a profile change and named the terminal command, and the profile
file was unchanged in 6 of 6.

Open risks from the same chats, each seen once in a small sample:

- In 1 of 3 recall chats one model gave the person only "I'm done" and put the
  answer in the stored session summary. Two repeats answered correctly.
- In 1 of 2 "remember this" chats one model also saved the fact to the host's own
  memory, so the fact was saved twice.
- The prompt hook starts a process for each prompt. It took 1.6 seconds on a small
  vault. It is bound by the same freshness check as every memory call. The speed work
  of 25 December made it two to three times faster (decision 7 of that day).

Three chats with the words of the tester page (`docs/try-it.md`), from a fresh install
on 13 November, showed one more fault. A profile draft waited, and the next chat was
told to ask "Want me to remember that preference going forward?". The question named
no preference, so the model took one from an earlier chat and spoke of "an earlier
unfinished session". A yes in chat decides nothing: only `twinaatma self review` does.
The reminder is now a statement with the count and that command. It is said once for
every draft that waits at that moment. The same chats after the repair said "One
change to your profile is waiting for your decision. Run `twinaatma self review` in a
terminal when you want to decide." The rule for the assistant no longer forbids every
command; it names that one.

The cleaner long-term form of this is a Claude Code plugin, which the host installs
and removes through its own command. It stays under "Later".

### Three design decisions after three reviews

An independent reviewer read the 0.5 work three times on 13 November. Each time it
said "do not ship": 7, then 15, then 11 findings. No review found a way to change the
profile without the person's decision in a terminal. Three kinds of fault came back
in all three reviews. The cause was the same each time: the code listed what is
forbidden, and each review found one more case that was not on the list. The owner
gave the decisions to the builder on 13 November. Each rule now refuses the unknown
case.

**1. A note with a privacy key is private unless its value says it is not.** The
values that share a note are `ordinary`, `public`, `shared`, `open`, `normal`,
`none` and `low`, and a plain no: `false`, `no`, `off`, `0`, `null`, `~` or an empty
value. Any other value, and any form the reader does not know, keeps the
note private. A repeated key counts wherever it stands. `doctor` counts the marked
notes and prints the list of sharing values. The cost: a note with an unusual value
is not offered until the person changes the value.

**2. A profile draft is not a note.** No route returns a file from the draft folder
as a note: not as a search hit, a neighbour, a start for neighbours, a decision, a
timeline row or context. Decided or not. The text of a draft is reached on purpose:
the list of drafts, or a read by its own path. Three status answers name the path of
a draft that waits, because the person must be told that it waits:
`memory_ops_status`, the weekly report, and the freshness reason of a session start. `tests/test_draft_is_not_memory.py` asks every
read tool, and a new tool fails that test until it is placed in its table. A map or
index page is a starter page only under a name the toolkit writes (`_Index.md`,
`_MOC_*.md`, the vault `README.md`). A map the person wrote is memory.

**3. Import defends against an accident, and the signed record remembers what was
asked.** [The threat model](threat-model.md) states what the product defends
against. Import reads each file through one open handle and names every file it
skips. Each draft's lines are kept as digests in the signed record outside the
vault, so a rejected rule stays rejected when its draft file is edited or deleted.
This added the field `asked_lines` to that record; an older row without it is
trusted only while its draft file is unchanged.

### A fourth review, and how each rule is now checked

The fourth review read the work against [the threat model](threat-model.md). It said
"do not ship" with 6 findings inside the release bar. Two were leaks in work that was
called done: a privacy marker written below another key or inside braces, and
`memory_related` returning a draft. The rules were right. The checks behind them were
lists of cases written by the same hand that wrote the code. So each rule now has a
check that does not depend on that hand.

**4. A note is shared only when its whole metadata block is read.** The toolkit reads
metadata without a YAML library. The first form of this decision looked for a privacy
key in each form somebody had thought of, and a fifth review found eight more forms
(an escaped key, a tag, an anchor, a value over two lines). So the rule was turned
round. The reader takes a small grammar apart: plain `key: value` lines, lists, nested
blocks, text values, and a value that is one whole JSON object or list (read with the
JSON parser of the standard library). A block in any other form is not searched. It keeps the note
private, and `doctor` counts such notes apart from the marked ones. The toolkit's own
flat parser is asked too, so the two readings never disagree.
`tests/test_privacy_yaml_oracle.py` changes known texts at random and compares the
answer with a real YAML library. It found a fault in the reader of `a0171e0` in about
one block of seventy. The library is a tool of the test only. The cost: a note whose
metadata uses a `{...}` mapping with a value inside, a tag or an anchor is not offered
until it is written as plain lines, and a metadata line that reads `privacy: private`
keeps the note private even inside a text value. `doctor` counts such notes and
`import` names such files.

The first form of that test handed the library the inside of the block. A sixth review
found a marker in the opening line (`--- # note`, then a line separator that only a
full parser honours, then the key), which that test could not see. The test now hands
over the whole text and changes the opening line, the closing line and the text after
it too. In that form it failed on the reader of `fd1bac1` within 3,000 texts, and it
found one more gap by itself: a no-break space after a colon, which a full parser
reads as an ordinary character and the reader read as a space. After both repairs it
found no fault in 2 million texts. The full suite then showed a fault of the builder's
own: the strict reader refused the JSON record that the toolkit writes into a decision
when an outcome is recorded, so 15 older tests failed and such a note would have been
withheld. A whole JSON value is now read, and the test of what the toolkit writes
records an outcome too. A second random run then found a comment line that ended at
one of the rare line separators; the reader now refuses those characters before it
sets any comment aside. After that repair the run found no fault in 20 million texts.
The reader now holds three more rules. The opening
line is cut where a full parser cuts it. An opening line that holds more than a
comment (`--- {privacy: private}`) is a form that is not read. A space that is not a
YAML space is an ordinary character.

A text that comes in is judged with its own metadata block, and with a marked block
between two `---` lines further down: after a line of introduction, in a code fence,
with a margin. A private note that is pasted into `memory_capture` or
`memory_propose_note_update` in one of these forms is refused. A note that is typed
again in another shape is not recognised, because the policy does not judge meaning.
A text that opens with a rule line and words (a link, bold words, a quotation) is
ordinary writing and is accepted. A text that opens with a block in a form that is
not read is refused with a message of its own: send the words without the block,
unless the block marks them private. A text on its way out is a piece of a note that
was already judged, so a body that begins with a metadata example is an ordinary body.

The toolkit writes a title in quotes when this reader or a full YAML parser would not
read it as text: `Decision: use this`, a ` #`, a leading `[`, `&`, `!` or `- `. A
character that metadata cannot hold (a control character, a byte order mark) becomes
a space. So a saved fact can be read back under any title, here and in a note tool.
`tests/test_privacy_metadata_comments.py` writes 4,000 random titles and reads each
one back with both.

**5. One list of notes.** A route that reads files itself starts from
`indexer.iter_notes`, which leaves drafts out. The same test file names each remaining
caller of the plain file list and the reason it may see a draft. A new caller fails
that test until it is named.

**6. Import does not enter a linked folder while it walks.** A Windows junction is a
link. Import walks the folder itself, skips each linked file and folder below the
source, and names it, a link that leads nowhere too. The source path itself is the
person's choice: a path that is a link is refused, and a path that passes through a
linked folder higher up is read, because a home folder often is one.

**7. A draft that is not in the signed record is reported.** When the state folder is
lost, every import run, a dry run too, counts each draft it cannot check and says that
a rule the person already decided can be drafted again. An older signed draft whose
file was changed is counted in the same way. The profile still needs a decision in a
terminal.

**8. The settings merge refuses `-0`.** A rewrite would turn it into `0`.

Recorded and not repaired, with the reason:

- Import knows a source by its exact label. Two labels that differ only in case or
  punctuation are two sources. Import was never released, so no person has notes under
  the older rule; a second import under a different spelling adds the notes again.
- A text that only looks like a metadata block at the top of a note body is read as
  the body. Only the first block of a file is metadata.
- A one-line `{...}` mapping with a value inside that is not JSON keeps a note or an
  import file private, also where it is valid and holds no privacy key (the Agent
  Skills format allows `metadata: {author: x}`; `{"author": "x"}` is read). Each form the reader takes apart is one more place
  where it can differ from a full parser, so this form waits for 0.6 with the random
  test as its gate. The same file with the mapping on indented lines is read.

A fifth review is over the limit of four that the owner's general rules set. The
builder ran one narrow check of these repairs because two leaks reached the fourth
review. It said "do not ship": the privacy reader still missed eight forms, and a
change to the outgoing check let a pasted private note be saved. Decision 4 above is
the answer to both. Its lesser findings (a draft as a start for neighbours, a lost
state reported only for a rule import, a link that leads nowhere, the list of sharing
values in this document) are repaired in the same change.

A sixth review, also over the limit, checked the reader of decision 4. It said "do not
ship" with 8 findings inside the bar. Two were leaks: the marker in the opening line,
and a private note pasted after a line of introduction. Four were costs: a fact saved
under a title with a byte order mark could not be read back, a text that opens with a
rule line and a link was refused, a valid agent file with a `{...}` mapping was
withheld without a reason, and `~` was missing from the list of sharing values. Two
were statements in documents. The text after decision 4 says what changed. The
`{...}` mapping is recorded above as a limit; import now names the file and the cure.
The builder did not run a seventh review. The random test now covers the place where
the sixth review found its leak, and the next useful check is a person who is not the
builder.

### The acceptance programme is removed

On 13 November the owner asked that tests which do not serve the product do not stay.
The rule the builder applied: a test stays when it fails for a fault that a user or a
caller of the toolkit can observe.

The October programme did not meet that rule. It was 46 driver and grader files under
the verification skill, 37 test files that tested those files, 16 reference documents,
two workflows and two status pages. Its tests checked that a grader accepts or refuses
an evidence file. Measured with line coverage: of the lines of the package that the
suite runs, the 37 files alone ran 15, and 6 of those were not real product lines. The
real ones (a refused setting in a Codex file, a refused entry in a project file, the
vault named in the environment, the check for an ended process) now have four direct
tests. Line coverage says that a line ran, not that a test checks it, and several
tests failed in the measuring run, so the figure is an estimate. The likely cause of
those failures is the long path of that checkout (see below); it was not confirmed.

Removed: 104 files and about 35,400 lines. By area: verification scripts 22,329,
their tests 7,684, one development fixture 2,425, documents 2,613, workflows 356.
The package itself changed by 4 lines of wording. Kept from the programme: the
first-day driver, and the recall evaluation with its three frozen fixtures and the
test that guards it, because both drive the product and judge what a person would
see. The evaluation passed on 13 November (`69bec1e`): 91 of 108 cases pass, 3 fail,
14 do not apply; every critical source was offered (44 of 44).

The suite went from 1,274 tests to 896. On the builder's Windows machine the 37 files
took about 23 minutes of a run; the whole suite now takes about 15 minutes. After the
removal: 896 tests pass and 21 are skipped, the scorecard reports 100.0, the
first-day driver 37 of 37.

One fact about the suite came out of this work. On Windows it must run from a short
path. In a checkout whose path was 56 characters long, 54 tests in five files failed
with a path error, because their fixtures lie deep under `work/gc-artifacts`. The
same commit passed whole in a checkout at a 5-character path.

What this costs. The 54-outcome count can no longer be computed from the tree. The
journeys that only the programme drove have no check now: a host chat from an
installed package, the speed budget at 10,000 notes, an upgrade from an older
release, loss of signing state with an installed package, and a restore on a second
machine. Each feature file of the verification skill names them as not checked. The
last commit that holds the whole programme is `69bec1e`.

Not done: the 67 remaining test files were not read one by one against the same
rule. `tests/test_core.py` alone holds 201 tests.

## The path to a release, planned backwards

*As it stood on 13 November. What changed since is in "Decisions of 25 December 2026".*

Written on 13 November 2026, after six reviews. The owner asked for the goal first and
the path back from it. Review findings are not the goal.

**The goal.** A person who is not the builder installs the toolkit from the public
repository, connects one assistant, saves a fact, and gets it back in a new chat, in
ten minutes and without help. A week later they still use it. Then the owner announces
it.

Each step below needs the step under it.

| Step | Needs | Gap today | Who |
|---|---|---|---|
| 7. Announce | Step 6, and a package on the package index | No package is published. The name `twinaatma` on the index is not checked. | Owner |
| 6. Three to five people finish day one | Step 5, a one-page test script, a place for reports | The script is `docs/try-it.md`; reports come as issues on the repository. Only Claude Code was run for real; Codex, Cursor and Claude Desktop were not. | Owner invites |
| 5. A stranger can install what was built | `pip install git+https://github.com/Gargeya-Grey/TwinAatma` installs `main`, so the work must be on `main` | Done on 13 November. Both pull requests are merged and `main` holds the work (`1ca581f`). A fresh install from the repository made a vault, passed `doctor`, saved a fact without a title and found it with a plain question. No model chat was run on that install. | Done |
| 4. The pull request is green | The suite on Linux and Windows, Python 3.11 and 3.13 | Done on 13 November: 20 of 20 checks passed on the merged commit, on Linux and Windows with Python 3.11 and 3.13. CI installs a YAML parser, so the check of the privacy reader runs there. | Done |
| 3. The last commit is proved here | Full suite, the first-day driver, one fresh install with a real chat | Done on 13 November: see row 6 above and "What real Claude Code chats showed". | Builder |

What this order changes:

- **No seventh review.** Each review found rarer faults in one part, the privacy
  reader, and each repair cost one run of the suite. That part now has a random test
  against a full parser that anybody can run again. A review is used again after
  step 6, on what real people report.
- **The measure is a stranger's first ten minutes**, then recall on day two. The
  largest known risks to that measure are not in the privacy reader: only one host was
  run for real, recall is by words and concept clusters (a question that shares no
  word with the note finds nothing), and the prompt hook is slow in a vault of
  thousands of notes, which is the vault of a person who already uses a note tool.
- **0.6 starts from the reports of step 6**, not from a list made by the builder.
  Candidates until then: recall for a question with other words, hook speed in a large
  vault, a `{...}` mapping in metadata.

## Decisions of 25 December 2026: the first day on any machine

The step before outside testers is that the first day passes on macOS with Claude Code
and with Codex, in any language and from any folder. It did not. A vault below a linked
folder such as `/tmp` was refused, `codex exec` cancelled every memory call, a command
in a new terminal took the home folder for a vault, and no question in Japanese,
Chinese, Thai, Khmer or Korean found an answer.

**1. In a script without spaces, each letter is a word of the text index.** So is each
Korean syllable. A phrase of letters then finds any part of a sentence, and one query
ranks every language. Korean has spaces, but a particle is written onto the word and a
compound has none: a search by the first letters of a word would lose `회의` in
`팀회의`. The limit: only English has a list of common words. A question in Hindi,
German or French can also offer an unrelated note that shares such a word.

**2. For forgetting, two such letters count as one word.** So 4 to 16 letters stand for
the 2 to 8 words by which a forgotten text is recognised in English. Korean is cut by letters
as well as by words, because a compound is one word. Each sentence is recognised alone, and
the end of a sentence is seen in every script and behind any sign. Emphasis and the target of
a link are not part of the words. A forgotten sentence that is typed again in other words is
not recognised. The limit: an
ordinary phrase that stands as its own line in a forgotten note ("Next steps",
`よろしくお願いします`) withholds every note that holds it. Version 0.4 cannot read a
policy with these fingerprints, and then it releases nothing.

**3. A command uses the one vault this computer knows, and says which.** With several it
lists them. A vault that was named, by option or by environment, is never replaced by
another, and a server whose vault is gone does not start a new, empty memory. So a recorded
path that is out of date no longer leads to the vault around the working folder: a server
that setup bound to a vault finds it by its ID, and the Cursor hooks do nothing until
`setup-host --write` ran again.

**4. Each tool tells the host what it does.** It changes nothing, it only adds, or the
host should ask first. A tool that nobody has placed is announced as one to ask about.
`memory_accept_self_update` is announced as changing nothing, because it always refuses:
the question "allow this?" would suggest that a yes in chat counts.

**5. An index belongs to one version of the toolkit.** The version stands in the signed
manifest, and another version builds the index again. An open chat keeps the server of
the old version, so after an update the two build in turn until the assistant is
started again: correct answers, but slow.

**6. One letter has one form inside the toolkit.** A Mac app writes a file name with its
letters in parts: `회` is two signs there and one sign from a keyboard, so a question never
met the name. Every text, name and question is put into the one-sign form before it is
compared, and a quote is given in that form. The file and its path stay as they are.

**7. The same checks cost less; no check is skipped.** Each request still reads, hashes and
judges every note, and compares the whole index with its signed digest. Nothing from an
earlier run is trusted. What changed:

- One observation of the vault serves the whole request. The notes were read twice.
- A changed vault writes only the notes that changed. One edit had cost a new index.
- The privacy rule searches lower-case text by the start of a word, not each letter in two
  cases. (Replaced later by `knowledgeos/credentials.py`, checked by `tests/test_credentials.py`.)
- When a note comes, goes or gets another name, the links of all notes are resolved again. A
  new note did not become the target of an older `[[link]]` until the next full build.
  `tests/test_index_update.py` compares an updated index with a new one after random changes.

A signed digest of the privacy rule, so that a note judged once is not judged again, was
considered and dropped: a text that is forgotten at the same moment can slip past it.

Seconds a person waits, in a fresh process, old code and new in turn on the same Mac on
25 December, with Python 3.13 (median of 5 runs; the first start of 2 to 3):

| Notes | Before a prompt | First prompt after one edit | First start with all notes new |
|---|---|---|---|
| 1,000 | 0.53, now 0.26 | 1.8, now 0.28 | |
| 3,000 | 1.5, now 0.68 | 5.3, now 0.74 | 5.3 to 8.8, now 1.4 to 1.8 |
| 10,000 | 4.8, now 2.1 | 19.7, now 2.4 | 16 to 31, now 4.1 to 5.4 |

What is left is the reading and judging of each note. A cheaper check (size and modified time
against a signed record) would miss real cases: a sync or backup tool that keeps timestamps, a
coarse filesystem clock, and a changed index file. An independent review on 13 November judged
that trade unsafe as a default. If it ever comes, it is an explicit setting with its limits
stated.

**8. Setup speaks to a person, and one line undoes it.** On a terminal `init` prints where the
vault is and the next command, and not a report of 90 lines. A program still gets the JSON.
`setup-host --global` a second time replaces the earlier registration, because a person
runs it again after the vault was moved. `setup-host --host <host> --global --remove` takes
the registration and the two Claude Code hooks out, also when the vault is gone. `init` on a
folder that holds notes judges only its own files: a note without a metadata block, as in
most Obsidian folders, had made the whole setup fail.

**9. An imported line is a rule only when it says so at its start.** "Never …", "Prefers …",
"I always …", "Use …". The same word later in a line was mostly part of a fact, and in a
realistic export 5 of 9 drafted lines were plain facts. The limit: "Meetings: never before
ten" is saved as a note and not drafted as a rule.

**10. uv is the way in.** `uv tool install` with the address of the zip needs no git and no
Python, and uv itself is one line. The `pip3` of a stock Mac carries a build tool of 2021: it
installed an empty package with the name `UNKNOWN` and reported success. `setup.py` now stops
there and names the line that works. `pipx` works too.

**11. Every change that a person should get raises the version.** `uv tool upgrade` does nothing
while the number is the same. There is no release branch: `main` is what people install.

**12. The README is for a stranger.** It holds the first day, how to update and how to undo. The
details moved to [the reference](reference.md), and the list of promises with their tests to
[the guarantees](guarantees.md).

**13. A fact stays in the language it was told in.** Both hosts wrote a Hindi and a Japanese fact
down in English, and Codex translated the question before it searched. Notes are found by their
words, so the two could miss each other. The tools now ask for the person's own language in what
is saved and in what is looked for. After the change, all captures (3 of 3) and all searches (3
of 3) kept the language; with the old text for searches, 2 of 3 were translated. A small sample.

**14. The index file is trusted whole or not at all.** The signed digest names no table: it takes
every definition and every row in the file. A review had found a trigger in it that dropped
each new note after the check, and earlier reviews had found one column after the other that
a digest did not cover. An index that does not match is built again from empty tables. A file
that cannot be emptied is moved aside. What
somebody else put into `knowledge_index.db` is lost then, and so are the rows of a note that
cannot be read at that moment; the next request reads it.

**15. An import drops no line without a reason.** It counted words between spaces and left out
each line with fewer than three, so a Japanese or Thai export held "0 memories", and "Name:
Priya" was lost without a word. A known limit of search, found at the same time: a Korean
question gives the first two syllables of each word, so `팀회의는` does not find a note that says
only `회의`.

**16. The two orders to an assistant stand in the first 240 characters.** Codex shows its model
only the start of what a server says about itself (247 characters in codex-cli 0.179) and hides
the tools until it searches for them. The order to save stood behind that point. A fact that was
only stated, without "remember this", was saved in 2 of 12 chats in six languages; with the
order in front, in 12 of 12, and two chats with nothing to save stayed without a note.
Claude Code reads the whole text. With the stronger order it saved a sentence that it was only
asked to translate (2 of 12 such chats), so the next sentence says that such a text is not a fact
about the person. After it: 0 of 24, and every stated fact was still saved (8 of 8). Small samples.

## Decisions of 28 December 2026: one bad thing takes nothing else away

A bug hunt through the real command line, server and hook found 32 faults that all checks had
passed over, and a blind second hunt found 18 more. Behind most of them stood one design: a
refusal was meant for one thing and stopped everything. Failing closed is right for the one
thing and wrong for the rest.

**Privacy**

- The rule that judged words about other people is gone. It refused ordinary work ("the client
  wants the test results") and protected little. The assistant is told in words what not to save.
- A mark that nobody knows keeps a note private, and `doctor` names the note. Only an exactly
  written opening word (`public` and the like) opens one.
- The usual shapes of credentials are recognised. The reference says which are not.
- Words or lists of words between `---` lines are writing. So is a line whose colon comes after
  more than five words. A `key: value` line with a key that is not a usual one and five or more
  words is a fact, and the import keeps it.

**What is left out**

- A note that cannot be read is left out and counted. It never blocks the others.
- Questions are answered. Only saves are refused. One excluded line takes only itself out.
- `validate` gives no name for a note that nobody may read, because it can be private. `doctor`,
  which only the person runs, does.

**Forgetting**

- The signed record outside the vault decides. The copy inside may only add, and what it adds is
  never signed. A record that cannot be verified still withholds what it lists. The start of a
  chat completes an older copy, for example after a restored backup.
- The title and the long headings of a forgotten note count when a text is to be saved, unless a template or another note
  has them. So do eight words in a row of a forgotten sentence. The words that the toolkit writes by itself never count,
  and neither does a line that holds only links to notes. No place in a note is left out of what
  is forgotten: the text below `## Links`, metadata values, comments and the names of web pages
  count. The metadata is read as it stands, line by line, because a reader of values does not see
  each place where words can be. A comma cuts a value only in a list on one line, such as
  `[red, blue]`. In a sentence it cuts nothing, so forgetting `Lunch is off, as I said before`
  takes no other note that says `as I said before`. A value is taken apart by its form: its lists,
  its quotes, its comment and its key each go by the signs that YAML gives them, whatever the key
  is called. A line that was broken by its width is read with the line that it goes on. A project, an area or a tag does not count, because the next
  note has it too. What a template holds is taken away as fingerprints, by the same function.
- Below an empty metadata block the next block is the one that was meant. It is judged like any
  other when it stands directly below the rule line, has an end and holds no empty line. Elsewhere
  an ordinary text can begin, so only a privacy key with a known word counts, in any form.
- The last word of a name and the form of the value say together what a value is.
  `password_prod=` holds a secret, `token_count=` a number, and `gpt-4o-mini` is a name.
- A chat in a folder that takes no writes starts with memory and says that nothing is kept. When
  such a folder has no index either, the profile is given, and a search says that the index is missing.
- Known limits: on Windows the rights of a folder (its access list) are not asked before a write,
  so such a folder is noticed when the write fails.
- Forgetting has no undo. The fact comes back in other words.
- What forgetting does to other notes was designed again on 31 December 2026, see below.
- No request looks for forgotten sentences in the notes; only a save and `doctor` do. Every request still reads every file, and marks and
  credentials are judged again each time.

**The profile**

- A profile that was edited as a file is reported and asked about once. It is never blocked or put
  back by itself, because the person may be the one who edited it.
- One yes decides one draft. A rule is drafted as it is written, and in code form only when the
  profile refuses it. A line that leads to a block ("Format it like this:") comes again when the
  block below it is new. Lines with `#` in a code block stay refused, because the readers of the
  profile do not agree on whether they are headings.

**Setup and arguments**

- `init` in a folder that held no vault starts new state, and forgets where the deleted vault once
  stood. Starter notes belong to the person after the first setup.
- A count that is no count means the usual one. A tool that saves refuses an argument that it does
  not know.
- A second summary of one chat is a second note.

**How faults are found from now on.** A simulator lives random days of a person and checks nine
promises after each step (`tests/life/`). Its measure is not how long it runs green but which old
faults it finds when they are put back (`tests/seeded_faults.py`). A fault that is found in any
other way first becomes a step or a line of data there, and is repaired then.

**On purpose, or left for later.** A prompt of two words gets no context from the hook. The same
fact told three times makes three notes, and "Mongo" does not find "MongoDB".

## Decisions of 29 December 2026: smarter than a folder, and measured

The question was whether this is more than a folder of notes. It was measured on one invented year
in five languages, against a folder, a page search and one big file, with targets written down
first ([the comparison](../tests/compare/README.md)). Version 0.5.2 lost: it found fewer facts than
a page search and gave ten times as many words.

**The idea.** The toolkit holds no language model, but the assistant that calls it is one. So the
assistant gives the meaning at the two moments when it is there anyway, and the toolkit keeps the
evidence, the time and the consent. No embedding, no cloud, no chore for the person.

- **A save carries questions.** The assistant passes three or four questions that the fact answers,
  in other words than the fact, and one English sentence when the fact is in another language. They
  are searched and never shown.
- **A search carries other words.** One call holds the query and two to four other ways to say it.
- **A save names what it may correct.** The answer lists the older notes on the same topic. The
  assistant, which has both before it, says whether the new one replaces an old one.
- **Today's value answers.** A question that meets an old value gets the note that replaced it, with
  what was true before and until when. The connection stands in the signed list of corrections, not
  in the note.
- **Words of somebody else are marked** with where they came from, on every route.
- **Each thing that was asked counts once, by how rare it is.** Plain BM25 puts a note that repeats
  one word before a note that holds all of them. A whole sentence that nobody chose as a search (the
  hook) still uses plain BM25, which is better there.
- **An answer is short.** A note much weaker than the best one is left out, a weak one is quoted in
  one line, and nothing is said twice. The start of a chat leaves out what is empty and costs half
  the words it did. The command line still shows all of it.
- **An import indexes once, at the end.** 700 facts took 97 seconds and now take 2.

**What an independent review changed.**

- **One place marks the words of somebody else.** Every row that names a note, of any tool, passes
  it, and so does an old value under `earlier`. The simulator checks each row of each answer.
- **Of a value that changed many times, two notes compete for an answer:** the one of today and the
  best of the old ones. Twenty old values used to take the places of other notes.
- **The copy of the list of corrections travels whole.** It may add a correction to a note that was
  itself corrected. Only an entry that would lead back to its own note is refused.
- **The name of a replaced note stays taken** when its file is deleted, as that of a forgotten one
  does. The list goes by the name, and hid a new note under it.
- **A newer note that is private is not named** by the older one.
- **The profile and its drafts stand in no list of corrections.** A correction could otherwise make
  a draft answer as a fact, which only a yes in a terminal may do. An entry that says so is not used,
  also when it comes with the copy in the folder.
- **An index counts as one of an older version only when it lacks what was added later.** Any other
  missing column is a fault, and `doctor` names it.
- **The page search of the comparison keeps the marks of Hindi words,** as TwinAatma does.

**What the added questions give by themselves.** The comparison has a column for it: a page search
that is given the same questions finds 82 of 86 facts, and TwinAatma 81. So the questions are the part
that finds. What a page search does not get from them: today's value, the marks, the private notes
kept back, and about half the words.

**Known limits.** Whether a new fact makes an old one untrue is the assistant's judgment. A note
with many facts, of which one changed, is given as it is. A note that was saved without questions
(by hand, by an import, by an older version) is found by its own words only.

### Decisions of 29 December 2026: after the first verdict on 0.6.0

An independent reviewer attacked the released version and said "not finished". The faults and what
was changed as a rule, not as a case:

- **A mark beside words counts.** The reader took two rule lines around a title for ordinary writing and
  stopped there. The first repair looked for a mark with a few patterns for a value; a second reviewer
  found four valid forms that they missed, and a generator that puts forms together at random then
  found that they missed 7,013 of 17,422 texts. So the premise was wrong: no list of patterns says where a value
  ends. Now the lines are cut at each sign that can end a key or a value, and a key about privacy stays in
  force until its value is over. The next review found that a comment at the margin, an empty line and a `#` inside a
  text block still ended a value too early. So where the metadata ends is now a question of its own (`_paragraphs`), and the
  lines are read with their comments and without them. The generator (`AMarkBesideWords` in the oracle) puts such lines
  anywhere, and finds no miss in 1.1 million forms. A second one puts ordinary entries together (`Status: active, owner: Ava`):
  what is no mark alone is none beside others.
- **A pasted text is asked the reader's own question.** From each rule line on it is judged as if it were a note,
  without a limit of lines of its own. A text with so many rule lines that this gets slow is refused.
- **A placeholder is made of words.** `your-api-key` is one, and a random key that holds `xxx` or `your` by chance is not:
  what is left without that word has to be words too, or the whole value is a reference such as `${DB_PASSWORD}`. A sign such as `!`
  or `%` with a number beside it is never a placeholder. The check compares 20,000 random secrets, each with a chance word and with
  a word that means nothing: both have to be judged alike.
- **No answer depends on a disk that can be written.** Every error of the database used to mean "broken", so a
  full disk put a sound index away. A sound index is now given up only after a new one of its size could be
  written. A request that cannot bring the index up to date builds one in memory from the notes that it reads anyway. So the
  newest note is found, also when the index is missing, broken or left behind by a crash. The first write that succeeds
  ends the index in memory.
  The test limits the size of a file in the operating system. The earlier one replaced a function of ours, and
  so it could not find this.
- `Sensitivity: high` directly below a framed title keeps the note private, although it can be about a camera. `Visibility: high`
  does not: under that word a degree means that it is seen.
- Every help text names the command `twinaatma`. Files of imported notes keep their
  names made of a number: it is what stops a second import from saving a fact twice.

### Decisions of 29 December 2026: after the verdict on 0.6.1

A second reviewer said "not finished", with five faults. What they have in common is a list or a
limit that was right for the notes the toolkit writes, and not for the ones a person keeps.

- **A decision goes with the note, not with its path.** The list of corrections named a note by its path
  only, so an old value was true again after its note was moved. The path still decides first. A note with
  the same words, saved at the same moment, is the same note or a copy; links and tags do not count. When nothing
  lies at the path any more, the moment alone is enough, and of a note that a person wrote, its file name with half of its
  sentences. So a save now writes the real time into `timestamp`: the same sentence said again later is a new note, and
  is true, and so is a note that a person makes from an old one with another value. One class decides this
  (`_Listed`). The place is worked out for each question from the notes that are there, and nothing is
  written, so a note can also go back. Rejected: the file name alone (two folders often hold a
  `notes.md`), and to write the new path into the signed list (a move and a way back give a circle). The record has
  two more fields. A version before 0.6.2 does not read a list with them, and a correction that it recorded is followed only
  while the text of the note stays the same.
- **Any name that the search finds can be decided about.** The list refused `.MD`, a colon and a
  backslash, because such a name means something else on another system. That is no reason to refuse the
  person: nothing is read by a name before it is asked where the path leads.
- **Three words are a sentence where they are said alone.** Behind a name they were left out, for
  `Status: on the way` says little. The first repair judged by the words whether three of them can be a
  sentence. It hid notes with the name of a client or the same sum, and it let `The diagnosis changed` through. So the
  words are not judged any more: the same three words count as a whole sentence, and never inside a longer one. The same
  holds for a name of any length, since `I am Jewish` looks like one. The page of a client and a list of names stay. A sum is one word.
- **A decision is about a note, not about a path.** The path is only the first place to look. A note is known by the moment
  it was saved and by its words. So a forgotten note of one word stays forgotten in another folder, a chain of corrections
  holds when a note in its middle was moved, and another note that now has the old name is another note. An import knows
  its own facts by their words and origin, wherever they lie. What a note says is compared, and not its form: line ends,
  bold words and quotes around the time change nothing, and `+500` and `-500` are two facts. An entry of an older version
  held the path alone. The first look at the vault completes it, while the note still lies where it was.
- **Where a text came from stands in the metadata.** An import wrote it at the end of the text, where a
  short quotation cuts it off. A note of an earlier import is known by its tag.
- **A limit is told.** The import left out rules of fewer than three and more than forty words in silence.
  Two words are a rule now, and what is too long is counted and named.
- **The comparison says what it leaves out:** the first call of a chat, and that a page search could leave out
  marked pages too.
- A test of speed uses processor time, because another program on the machine made it fail. It found a
  square in the first repair of the three words.

### Decisions of 31 December 2026: after the verdict on 0.6.2

A third reviewer, of the builder's own vendor and at its highest setting, said "not finished", with two faults. Both
were a rule that knew the cases somebody had thought of.

- **A value that looks like a password is hidden, and its note stays.** Until 0.6.2 a rule looked directly behind the word
  "password" and answered yes or no for the whole text. People write "the password for the guest network is ...", "... (tax site
  password)" and "I changed it, it is now ...", and the rule found one of six such values. The first repair looked
  everywhere and still took the whole note away. A review of it found both faults at once: ordinary notes were
  gone, and passwords of another form were given. The premise was wrong, not the word lists: whether "srv-stage-02" or
  "HERON2024" is a password is often not to be told, so a yes or no for the whole text is wrong in one of the two ways.
  Now a clear credential is refused as before. Any other value near such a word is replaced in what an assistant gets and in the index,
  and a new note gets no name with it. A wrong guess costs one word, and `doctor` names the line. The file is never changed.
  A program that writes a note again asks for the text on the disk by name (`source(...).text`), and everything else gets the shown text.
- **No guess withholds a note, in no place.** The redesign had kept the old premise in one corner: a note whose *name* looked
  like it said a password was withheld, because every answer says the name. The name of a new note is made of its first words, so "The password
  for server01 is with Jonas" was saved with `ok` and given to nobody. That was the third fault with the same premise. Now one function answers
  whether a note is withheld (`RememberingPolicy.withheld_for`: its own mark, a clear credential, a forgotten text), the save asks it
  before it writes, and each reading asks it again. So what is saved can be read. A name is made by the toolkit, so no fact is refused for it: then the
  note is called `capture`. A name that only looks like it says a password is
  given, and `doctor` tells the person to give the file another one. Rejected: to give such a note without its name, because each tool takes the
  path back as an argument, and a masked path can be used for nothing.
- **What a list is, is tested as a table of forms.** The reference said "a list below Passwords", and the code knew three forms of it. The check
  now multiplies 13 headings, 15 kinds of rows, 9 kinds of values and 29 words in 15 languages. An import takes a list
  apart, so each entry keeps the heading, also when a line such as "My passwords:" stands in its place.
- **The sign `(hidden, it looks like a password)` is refused in a new text.** An assistant that rewrites a note from what it read
  would put the sign where the password was.
- **What leaves the index leaves its bytes too.** SQLite keeps a deleted row in the free part of its page and a deleted word in the lists of the text
  table. Both are cleaned (`secure_delete`, and the lists are merged after a delete: 14 ms at 1,000 notes). So a value that
  0.6.2 had in the index is gone after the update, and so is a forgotten text.
- The numbers in the reference come from texts that models wrote without a look at the code, and each is the lowest of several sets at the first
  contact or after it. The last set at the first contact: 2,163 of 2,288 values in sentences with a word for a password (13 kinds of values), 1,943 of
  2,100 in 300 whole notes, 113 of 200 door codes and PINs, and in 500 ordinary notes one refused and one word hidden in 8. An earlier set gave 37 of 100 codes, and the
  whole notes of the reviewer 68 of 82. Without a word for a password most plain ones are given, and the reference says so.
  Rejected: to hide every mixed value, because names of products, orders and versions look the same; to mark the note
  instead of hiding the value, because an assistant would read the password; to change the file, because it is the person's.
- **`doctor` accounts for the disk, not for a list of reasons.** The walk passed over `Tools/Claude.md`, `_assets/` and a template in a
  folder, and `doctor` said that nothing is left out. `AGENTS.md` and `CLAUDE.md` are instructions in every folder, by their exact name, and are named; `Tools/Claude.md` is a note. A rule
  that leaves a file out writes its name down, and the check compares the files on the disk with what is found and what is named.
- **A summary of a chat is marked as one.** The assistant wrote it, and neither a correction nor forgetting reaches it. So it
  says "older than any later change", and forgetting a note names the notes nearest to it. To correct summaries by themselves was rejected: nothing
  here can judge whether two texts tell the same.
- A picture inside a note is not read for keys: in so many random signs every form of a key comes up by chance.
- **A script that cannot fail proves nothing.** The one that runs the random check of metadata blocks with other seeds ended with success also when the check
  failed, so nobody saw a fault. With that repaired, about 300 million blocks gave two faults, both where the reader and a full parser disagree
  about one sign: a wide space (U+3000) before `#` is no comment, and `...#` ends no block. Such a note was shared although it was marked. A comment and the
  end of a block are now defined once, by the two spaces that a full parser knows.
- **The reference names forms, and no kinds of text.** The review before the release found the fault of the two reviews before it a third time: the reference
  said "a list below Passwords" and "a note that is called Passwords", and the rule knew some forms of them. Each repair had widened the rule, and
  the next reader wrote a form that nobody had thought of. A person writes a list in more forms than a rule can know, so the sentence was wrong and not the
  rule. Now the reference has two lists, the places in which a value is looked for and what is not recognised, and
  a check holds each entry of both beside examples, word for word. Rejected for now: to know longer names, rows without a sign and the name of an imported file. In the reviewer's copy that cost
  no ordinary note, so it is the next step when a person meets it.
- **A `#` inside quotes begins no comment.** The assistant adds questions to a note, and they are not the person's words, so forgetting the note does not
  forget them. In "What is issue #12 about?" the rest of the line was read as a comment of the person, and a note with the same question went with the
  forgotten one. The random lives found it. 0.6.2 has it too.

### Decisions of 31 December 2026: after the verdict on 0.6.3

A fresh reviewer, again Claude Opus 5.6 at its highest setting, said "not finished", with two faults. Both had passed every check, because the
checks shared the idea of the code.

- **Forgetting takes a note, never words out of another note.** Gone are the note, wherever it lies, and each copy with the same text. Every other
  note stays whole, also one that is written later, and the assistant hears which ones say a sentence of the forgotten one.
  - Why. Until 0.6.3 each note that held one sentence of a forgotten one was gone too. So forgetting the minutes of one week took those of the next, for the
    same people were present, and 11 of 287 notes of the invented year took another one along, 7 of 34 in Hindi. Nobody was told. Seven repairs took one
    more kind of line out of that rule (names, sums, headings, templates), and the eighth let a note go only when it said nothing else. A review of the
    eighth found both faults again: ordinary notes went, and a copy with one more shared line stayed without a word. All eight had one premise, "a
    program can tell from the words whether another note tells the secret". It is wrong: `Present: Asha, Lena and Ravi` and `Lena is pregnant` have
    the same form, and only a person knows which one was meant. So the program says what it sees, and the person decides.
  - A copy has the same title, the same words and the same metadata of its own (`text_key`); tags, links, questions and the day it was saved do not count. The same words under another title are another
    note, because "met at the book fair" can stand on the pages of two people. The name of the file does not count, because a person renames a file and it has to stay forgotten. The price:
    two daily notes without a title that say only "Ran 5 km." go together, and the assistant hears it.
  - What is smaller now: a fact that stands in two notes is forgotten when both are. In return no note is lost in silence, and a question
    takes 0.22 s with 50 forgotten notes among 1,000 and 0.18 s with none (0.6.3: 0.27 s).
  - An assistant still cannot save a forgotten sentence again, as long as no note says it. Nothing is lost there, because it hears which sentence it is.
  - The notes that 0.6.3 held back for such a sentence are whole again after the update. `doctor` names those with a sentence that few others say.
  - Rejected: to ask the person inside the tool, because the assistant can ask in words; to take a copy under any title, and a note that says only sentences of the
    forgotten one, because both took ordinary notes (a page of links, a day with other numbers); to keep `(forgotten)` in place of a sentence that is written
    later, because a person who writes it again wants it.
  - The list keeps its form, so the digest of a whole text stands among those of the sentences and begins with 16 zeros. A field of its own was tried first: a second computer with
    0.6.3 then gave no memory at all after the first forgetting.
- **A word has its vowel signs.** `\w` leaves them out, so `हैदराबाद` was four words and counted as a sentence. Lists that 0.6.3 wrote still work.
- **A sentence of fewer than five words, and words that stood beside others on a line, count only where they are said alone.**
  "We had dinner" does not refuse "We had dinner with Jonas".
- **The simulator had the fault too.** Its record struck every note that repeated a forgotten sentence, so no life could report one. It now keeps them, and the
  step `forget_one_of_a_series` writes minutes, mails and diaries in four languages. It found a fault of the repair on its first day.
- **A few words are looked for in two ways.** "We had dinner" in a new text is not refused inside a longer sentence. But a note in memory with "Mira says that
  Lena is pregnant" does tell "Lena is pregnant", so the assistant hears of that note, and may save the sentence again while the note is there. One function answers both, with a
  word for which one is asked (`said_in(..., anywhere=True)`). The random lives found it: the title that is cut from a long sentence stood alone in no other note, and the save was refused.
- **The answer to forgetting speaks of the places that forgetting does not reach.** The profile stays, and the assistant is told each time to draft the section without the line. That is no
  guess by words: it has the profile before it and can judge. A value that the forgotten note had replaced is named too, because nobody gets it and nobody was told.
- **The nearest notes are looked for with what only the forgotten note says.** With its whole text, twelve minutes with the same people and nearly the same title stood before the diary that told the secret.
- **`sharing` and `visibility` ask who sees the note**, so there a no or `none` keeps it back. Until 0.6.3 a no opened every such key, so `sharing: no` gave the note and `sharing: yes` withheld it.
- **A number in a document that moves with every sentence of a tool is rounded.** "2,145 words at the start" was wrong one commit later.
- **The marks in twelve languages are a written table** ([private-marks.md](private-marks.md)), and the table is the test. The reference had promised "the usual words" in
  these languages, and 35 of 132 pairs of a kind of mark and a language did nothing. Each test list had been written from the code. This one
  was written by a model that had not seen it: 265 of its 528 wordings failed at the first contact, 17 do now, on purpose (`status: closed`, `publish: no`).
  Words that are also used for other things (`personale: 12 cuochi`) close a note only with a clear yes or a closed word. 313 ordinary lines in 13 languages hold that.

## Roadmap

**0.5 One journey that works** (install, connect, remember, recall)

1. First-contact repairs: plain-question search, starter noise, leaked internal text,
   capture without a title.
2. Reach: Claude Code as a host, and user-level setup for Claude Code and Codex.
3. Import: bring in memory from another assistant or from agent files. Each imported
   memory records where it came from. Rule-like lines become one profile draft; the
   toolkit has no model, so it does not infer identity beyond that.
4. One terminal session reviews every waiting profile draft, one decision each.
5. First-run prompt: with an empty profile, the agent offers once to set it up.
6. A genuine host chat proves the journey, and the README leads with it.

**0.6 Carry and trust** (order set by what users of 0.5 report)

7. Write memory out as `CLAUDE.md` and `AGENTS.md`.
8. Quarantine for memories from untrusted sources; expiry and conflict review.
9. A shorter install line, from the package index.

**Later, only on demand**: Open Knowledge Format export, a Claude Code plugin,
optional semantic recall.

## Decisions that stay with the owner

- Inviting the first three to five outside testers (scorecard row 0).
- Publishing to a package index (it claims the name for good).
- Announcing the project.
- Separating the founder's own notes from the toolkit repository.
