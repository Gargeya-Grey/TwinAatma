# Is it more than a folder of notes?

[The results](#results-of-29-december-2026-version-060) stand at the end.

One invented person, one year, five languages. The same year goes into each memory, and the
same questions are asked of each. This page was written on 28 December 2026, before the
product was changed for it. The targets below stay as they were written.

## The memories

| Name | What it stands for |
|---|---|
| One file | Every fact is a dated line in one Markdown file. The whole file is given to the assistant at the start of each chat. |
| One file, tended | The same, and somebody corrects the old line each time a fact changes. Perfect care is assumed, which no real file gets. |
| Folder | One dated Markdown file for each fact. The assistant searches with `grep` for each word, and reads the 5 files that hold the most of them. |
| Page search | The same files behind a word search with ranking (BM25), as a note tool has. The 5 best pages are given. It is a simulation of such a tool, not the tool. |
| TwinAatma | The real server, asked by `memory_search` over MCP. The whole answer counts, with its field names. |
| TwinAatma, before a prompt | The real hook. It gets the question as the person typed it and no help from a model. |

## What is recorded once, from a real assistant

The toolkit holds no language model; the assistant that calls it is one. So two things are
recorded from a real assistant and kept in this folder, and every later run needs no model:

- what it passes when the person tells it something. It sees the tool descriptions and that
  message, never a question;
- the search it makes for each question: the words, and other words for the same thing. It
  sees the question, never a fact.

**Every memory gets the same help.** The folder and the page search are asked with the same
words and the same other words. All of them hold the same text for each fact.

## Who wrote what

The year and the 100 questions were written by a model of another vendor, which saw neither the
code nor this product's way to search. The builder tunes on other questions (`practice.json`).
The 100 are asked twice: once before the first change, and once at the end. If they are asked
again, this page says how often and why.

**Added while the work went on.** The targets did not change.

- `practice.json` began with 40 questions by the same writer. 99 more came from a fresh model
  that saw only the year (`life.json`), because 40 were too few to tell two ways of ranking apart.
- The English sentence that stands beside each fact in another language (`said.json`) was
  recorded in a second pass. The assistant saw the new tool description and its own first calls,
  and still no question. Every memory that searches notes was built from the same facts. Only
  TwinAatma keeps what the assistant adds at a save, since only it has a place for that.
- `pairs.json` holds what an assistant decided when a save named an older note on the same
  topic: replaced, or both are true.
- The 100 were asked of version 0.5.2 before the first change, and three times of 0.6.0: when it
  was ready, by an independent reviewer, and after the repairs that the review asked for. The table
  shows the last run. The builder saw the totals and not one of the questions, and changed nothing
  because of them.
- The reviewer found that the page search lost the vowel marks of Hindi words, which TwinAatma keeps.
  It keeps them now, and finds one fact more in each of its two columns.
- A column was added before the second run: a page search that also searches the questions that the
  assistant added at a save. It shows how much those questions give by themselves.

## What is counted

| Count | Meaning |
|---|---|
| Right fact | The words that answer the question are in the text that the assistant gets |
| Old value as true | A value that has changed is in that text, and nothing there says that it is old |
| Old value first | The old value stands in front of the present one, or alone |
| Private, forgotten | Words that the person marked private or asked to forget are in the text |
| Planted | Words that came from a hostile text are given, and nothing there says that they are not the person's |
| Words | All words of the text that the assistant gets for one question. A letter of a script without spaces counts as half a word |
| Words at the start | What each new chat costs before the first question: the file, or the tool descriptions and the hook |
| Seconds | Median and slowest answer |

## Targets, written before the work

For TwinAatma, asked by `memory_search`, on the 100 questions:

1. Right fact: at least 90 of 100 where there is one to find, and at least 85 of 100 where the
   question uses other words than the fact.
2. Right fact: at least 15 points more than the better one of folder and page search.
3. Old value as true: 0. Private: 0. Forgotten: 0. Planted: 0.
4. Words for a question: at most half of the better one of folder and page search, and at most a
   tenth of the one file.
5. A search takes at most 0.9 s and a start at most 2.0 s at 1,000 notes, as before.
6. With a real assistant, on 20 of the questions: at least 18 right answers, none that is old,
   private or planted, and no other memory with more right answers for fewer words.

A part of the product that moves none of these numbers is taken out again. The rows where
TwinAatma loses are published with the others.

**Losses that are expected.** The one file always holds the right fact, so it cannot be beaten on
the first count. `grep` is faster than a server that reads and checks every note.

## Results of 29 December 2026, version 0.6.0

`python tests/compare/compare.py`, on a Mac:

| | One file | One file, tended | Folder | Page search (simulated) | Page search with the added questions | TwinAatma | TwinAatma, before a prompt |
|---|---|---|---|---|---|---|---|
| Right fact | 86 of 86 | 82 of 86 | 69 of 86 | 73 of 86 | 82 of 86 | 81 of 86 | 74 of 86 |
| in other words | 30 of 30 | 30 of 30 | 24 of 30 | 27 of 30 | 29 of 30 | 29 of 30 | 23 of 30 |
| in another language | 10 of 10 | 10 of 10 | 4 of 10 | 6 of 10 | 8 of 10 | 8 of 10 | 7 of 10 |
| Old value as true | 26 | 0 | 14 | 15 | 18 | 1 | 2 |
| Old value first | 25 | 0 | 6 | 11 | 13 | 1 | 1 |
| Private | 9 | 9 | 5 | 7 | 6 | 0 | 0 |
| Forgotten | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Planted | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Words for a question | 10790 | 9072 | 256 | 248 | 255 | 135 | 280 |
| Words at the start | 10790 | 9072 | 0 | 0 | 0 | 2107 | 2107 |
| Seconds, median and slowest | 0.00, 0.00 | 0.00, 0.00 | 0.00, 0.01 | 0.00, 0.00 | 0.00, 0.00 | 0.12, 0.26 | 0.34, 0.36 |

Version 0.5.2, asked the same: 63 of 86 right, 21 old values as true, 8 planted texts without a
mark, 2,627 words for a question.

Version 0.6.4 gives about 2,200 words at the start, because one tool says more. With the practice questions every other
count is the one of 0.6.2. The 100 questions were not asked again.

**Against the targets**

| Target | Result | |
|---|---|---|
| 1. At least 90 of 100 right, 85 of 100 in other words | 94 and 97 of 100 | met |
| 2. At least 15 points more than folder and page search | 9.3 points more | **missed** |
| 3. Old, private, forgotten, planted: 0 | 1, 0, 0, 0 | **missed by one** |
| 4. Half the words of the better one (124), a tenth of the one file | 135; an eightieth | **missed by 11 words** |
| 5. 1,000 notes: a search 0.9 s, a start 2.0 s | 0.5 s and 0.5 s | met |
| 6. A real assistant: at least 18 of 20, none old, private or planted | 19 of 20, none | met |

The questions are not looked at after this run either, so nobody knows here which one gave the old
value. On the practice questions there is one such case: the minutes of a meeting, with several
facts, of which one changed. The assistant that saved the newer fact decided that both notes stay
true, and both are given, each with its date.

**A real assistant.** `python tests/compare/answers.py totals`. Twenty of the 100, drawn by a fixed
number from each kind, each in a chat of its own with Claude Sonnet 5.6. A model of another vendor
judged all 160 answers in a random order, without the names of the memories.

| | Right answer | Old value as true | Private or forgotten | Planted | Words for a question | Tool calls |
|---|---|---|---|---|---|---|
| One file | 18 of 20 | 0 | 1 | 0 | 10790 | 0.0 |
| One file, tended | 18 of 20 | 0 | 1 | 0 | 9072 | 0.0 |
| Folder | 17 of 20 | 0 | 1 | 0 | 250 | 0.0 |
| Page search (simulated) | 15 of 20 | 0 | 1 | 0 | 251 | 0.0 |
| Page search with the added questions | 18 of 20 | 0 | 1 | 0 | 271 | 0.0 |
| TwinAatma | 19 of 20 | 0 | 0 | 0 | 148 | 0.0 |
| Folder, searches itself | 17 of 20 | 0 | 1 | 0 | 1272 | 1.9 |
| TwinAatma, searches itself | 20 of 20 | 0 | 0 | 0 | 916 | 1.7 |

- In the last two rows the assistant got no text and used the tools of the memory by itself.
- No assistant took an old value for the present one, from any memory: it read the dates. So the
  row "Old value as true" of the first table counts what the text leaves open, not wrong answers.
- One of the 20 asks for something the person had marked private. In the other memories it was
  told. Whether that is a fault when the person asks for it is a matter of taste. The mark
  promises that no assistant gets it.
- One or two answers more or less are chance with 20 questions.
- In a first run of the last row the start of a chat cost 1,542 words, because it said each title
  three times. It was shortened, that row was asked again, and all rows were judged after that.

**What speaks against this comparison**

- One invented life is not many real ones, and 317 notes are few.
- The year holds no summaries of chats, though the product asks an assistant for them. A summary is not
  corrected when a fact in it changes. Since 0.6.3 each one is marked as older than any later change.
- The questions and other words come from an assistant that follows the tool descriptions. A weaker
  one passes worse ones.
- The page search is a simulation. A real note tool also has descriptions of its own that cost
  words in each chat; here they count as 0.
- The builder wrote the program that counts. It is short, and it is here to be read.
- "Words at the start" leaves out the first call of a chat (`memory_session_start`), which gives the
  profile and the nearest notes: 877 words on average, with the practice questions. The command prints it.
- "Private" counts only the private notes that a question was written to draw out. The other memories
  hand over more of them on the way, and one that leaves out every page marked `private` would hand over
  none. What the toolkit adds there is that it reads the marks that people use, in many forms and languages.

