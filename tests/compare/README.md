# Is it more than a folder of notes?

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
- So far the 100 were asked once, of version 0.5.2, before the first change.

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
