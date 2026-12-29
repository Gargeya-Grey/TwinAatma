"""A saved fact comes back in the script it was written in.

Japanese, Chinese, Thai, Khmer and Burmese put no space between words, and Korean writes a
particle onto the word. An index of words between spaces finds nothing there: a question
never repeats a whole sentence.

One letter can also be written in two ways. A keyboard gives it as one sign, and a Mac app
that names a file writes it in parts: "회" and "ガ" become two signs each.
"""
from __future__ import annotations

from contextlib import closing
import io
import json
import sqlite3
import unittest
from unicodedata import normalize

from support import TempVaultCase

from knowledgeos import claude_hook, indexer

# Language: a fact as a person says it, and a question about it in a later chat.
FACTS = {
    "English": ("The office wifi password reset happens every Monday with Priya", "when does the wifi reset happen"),
    "Hindi": ("मेरी पसंदीदा चाय अदरक वाली है", "मेरी पसंदीदा चाय कौन सी है"),
    "Tamil": ("எனக்கு இஞ்சி தேநீர் மிகவும் பிடிக்கும்", "எனக்கு எந்த தேநீர் பிடிக்கும்"),
    "Arabic": ("اجتماع الفريق كل يوم ثلاثاء في مكتب دبي", "متى اجتماع الفريق في دبي"),
    "Russian": ("Встреча команды проходит каждый вторник в московском офисе", "когда проходит встреча команды"),
    "German": ("Die Übergabe der Schlüssel läuft über Frau Müller", "wer macht die Übergabe der Schlüssel"),
    "French": ("La réunion d'équipe est chaque mardi à Lyon", "quand est la réunion d'équipe"),
    "Japanese": ("私は毎週火曜日に東京の事務所で会議をします", "東京の会議はいつですか"),
    "Chinese": ("我每周二在上海办公室开会", "上海的会议是什么时候"),
    "Thai": ("ฉันชอบดื่มชาขิงตอนเช้า", "ฉันชอบดื่มชาอะไร"),
    "Khmer": ("ខ្ញុំចូលចិត្តតែខ្ញី", "ខ្ញុំចូលចិត្តតែអ្វី"),
    "Burmese": ("ကျွန်တော် ချင်းလက်ဖက်ရည် ကြိုက်တယ်", "ကျွန်တော် ဘာလက်ဖက်ရည် ကြိုက်လဲ"),
    "Korean": ("저는 매주 화요일에 서울 사무실에서 회의를 합니다", "서울 회의는 언제 해요"),
}


class ScriptCase(TempVaultCase):
    def setUp(self) -> None:
        super().setUp()
        self.memory = self.api()

    def save(self, fact: str) -> str:
        saved = self.memory.capture(fact, fact)
        self.assertTrue(saved.get("indexed"), saved)
        return saved["path"]

    def note(self, name: str, body: str) -> str:
        return self.write(f"Concepts/{name}.md", f"---\ntype: concept\ntitle: {name}\n---\n\n{body}\n") \
            .relative_to(self.vault).as_posix()

    def page(self, name: str, text: str) -> str:
        """A note of the usual Obsidian shape: only the name of the file says its title."""
        return self.write(f"Concepts/{name}.md", f"{text}\n").relative_to(self.vault).as_posix()

    def hook(self, prompt: str) -> str:
        said = io.StringIO()
        event = json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": prompt})
        self.assertEqual(claude_hook.main(["--vault", str(self.vault)], io.StringIO(event), said), 0)
        return said.getvalue()

    def answer(self, query: str) -> list[str]:
        return [row["path"] for row in self.memory.search(query)["ranked"]]

    def assert_every_route_finds(self, path: str, fact: str, question: str) -> None:
        with self.subTest(question=question, route="search"):
            found = self.memory.search(question)
            self.assertIn(path, [row["path"] for row in found["ranked"] + found.get("possibly_related", [])])
        with self.subTest(question=question, route="before a prompt"):
            self.assertIn(fact, self.hook(question))
        with self.subTest(question=question, route="start of a chat"):
            started = self.memory.session_start(question)
            self.assertIn(path, [row["path"] for row in started["context"]["relevant"]["ranked"]])


class AQuestionInTheSameLanguage(ScriptCase):
    def test_every_route_finds_the_fact(self):
        paths = {language: self.save(fact) for language, (fact, _question) in FACTS.items()}
        for language, (fact, question) in FACTS.items():
            with self.subTest(language=language):
                self.assert_every_route_finds(paths[language], fact, question)


class ANoteWithoutATitle(ScriptCase):
    def test_every_route_finds_it_by_its_file_name(self):
        fact = "Run the previous release tag, then check the pods."
        path = self.page("Kubernetes rollback", fact)
        self.assert_every_route_finds(path, fact, "how do I do a kubernetes rollback")


class EveryFieldOfTheIndex(ScriptCase):
    def test_a_word_from_it_answers_together_with_a_word_of_the_text(self):
        # The index finds the note, and the file is asked again. Both must hold the same.
        text = "Run the previous release tag."
        for number, (field, name, head) in enumerate((
            ("the name of the file", "Kubernetes rollback", ""),
            ("the heading", "page 1", "# Kubernetes rollback\n\n"),
            ("the title", "page 2", "---\ntitle: Kubernetes rollback\n---\n\n"),
            ("the tags", "page 3", "---\ntags: [kubernetes, rollback]\n---\n\n"),
            ("the description", "page 4", "---\ndescription: Kubernetes rollback\n---\n\n"),
        )):
            with self.subTest(field=field):
                path = self.page(name, f"{head}{text} Step {number}.")
                self.assertEqual(self.answer(f"kubernetes release step {number}"), [path])
                self.assertEqual(self.answer(f"kubernetes cluster step {number}"), [])


class AWordInsideASentence(ScriptCase):
    def test_a_direct_search_finds_it(self):
        # The names say nothing, so that only the text can match.
        for number, (word, sentence) in enumerate({
            "東京": "私は毎週火曜日に東京の事務所で会議をします",
            "22日": "陶芸展は11月22日に港町で開催されます",
            "办公室": "我每周二在上海办公室开会",
            "Postgres": "我们用Postgres做账单",
            "ชาขิง": "ฉันชอบดื่มชาขิงตอนเช้า",
            "회의": "화요일에는 팀회의를 합니다",
        }.items()):
            with self.subTest(word=word):
                self.assertIn(self.note(f"page {number}", sentence), self.answer(word))

    def test_other_words_with_the_same_letters_do_not_match(self):
        self.note("place", "私は東京の事務所で会議をします")
        for query in ("京東", "東の京", "東京 大阪"):
            with self.subTest(query=query):
                self.assertEqual(self.answer(query), [])


class TheRightPassage(ScriptCase):
    def test_a_long_note_is_quoted_where_it_answers(self):
        fact = "会員番号は書斎の青い箱にあります。"
        path = self.note("record", "準備のメモ。" * 400 + "\n\n" + fact + "\n\n" + "片付けのメモ。" * 400)
        note = self.memory.get_note(path, max_chars=200, task_hint="会員番号はどこですか")
        self.assertEqual(note["body"].strip(), fact)
        whole = self.memory.get_note(path)["body"]
        self.assertEqual(note["body"], whole[note["body_start"]:note["body_end"]])

    def test_a_passage_starts_and_ends_with_a_sentence(self):
        fact = "会員番号は書斎の青い箱にあります。"
        path = self.note("record", "準備のメモ。" * 400 + fact + "片付けのメモ。" * 400)
        note = self.memory.get_note(path, max_chars=200, task_hint="会員番号はどこですか")
        self.assertRegex(note["body"], f"^(準備のメモ。)*{fact}(片付けのメモ。)*$")

    def test_a_result_shows_the_words_of_the_note_and_not_its_metadata(self):
        self.memory.capture("Office wifi", "The password reset happens every Monday with Priya")
        found = self.memory.search("when does the wifi reset happen")
        for row in found["ranked"] + found.get("possibly_related", []):
            self.assertIn("every Monday with Priya", row["snippet"])
            self.assertNotIn("schema:", row["snippet"])


class AnEmoji(ScriptCase):
    def test_it_does_not_hide_the_notes_that_match_the_words(self):
        fact = "Our dinner place on Fridays is the noodle bar near the station"
        path = self.save(fact)
        self.assertIn(fact, self.hook("where do we eat dinner on Fridays 🍜"))
        self.assertIn(path, self.answer("noodle bar 🍜"))

    def test_it_is_found_as_it_was_written(self):
        for number, (sign, text) in enumerate({"☕": "☕ is my signal for a break", "寿司🍣": "寿司🍣は金曜日"}.items()):
            path = self.note(f"page {number}", text)
            with self.subTest(sign=sign):
                self.assertIn(path, self.answer(sign))
        self.assertEqual(self.answer("🚀"), [])


class ALetterInParts(ScriptCase):
    def test_every_route_finds_a_file_that_a_mac_app_named(self):
        for number, (name, question) in enumerate({
            "서울 회의": "서울 회의는 언제 해요",
            "ガイドブック": "ガイドブックはどこですか",
            "Cuộc họp nhóm": "khi nào là cuộc họp nhóm",
        }.items()):
            fact = f"Page {number} of the binder"
            path = self.page(normalize("NFD", name), fact)
            self.assert_every_route_finds(path, fact, question)
            with self.subTest(name=name):
                self.assertEqual(self.answer(name), [path])
                self.assertEqual(self.memory.search(name)["ranked"][0]["title"], name)

    def test_every_route_finds_a_text_and_a_question(self):
        fact, question = FACTS["Korean"]
        in_parts = self.page("page 1", normalize("NFD", fact))
        self.assert_every_route_finds(in_parts, fact, question)
        whole = self.page("page 2", fact)
        self.assert_every_route_finds(whole, fact, normalize("NFD", question))

    def test_a_long_note_is_quoted_where_it_answers(self):
        fact = "ガイドブックは書斎の青い箱にあります。"
        path = self.page("page", normalize("NFD", "ベッドのメモ。" * 400 + "\n\n" + fact + "\n\n" + "ドアのメモ。" * 400))
        note = self.memory.get_note(path, max_chars=200, task_hint="ガイドブックはどこですか")
        self.assertEqual(note["body"].strip(), fact)
        self.assertEqual(note["body"], self.memory.get_note(path)["body"][note["body_start"]:note["body_end"]])

    def test_a_typed_link_leads_to_the_file(self):
        named = {self.page(normalize("NFD", name), "plain"): name for name in ("서울 회의", "ガイドブック")}
        source = self.page("page", "[[서울 회의]] and [the book](ガイドブック.md)")
        self.assertEqual({row["path"]: row["title"] for row in self.memory.related(source)["related"]}, named)
        for path in named:
            self.assertEqual([row["path"] for row in self.memory.related(path)["related"]], [source])
        if (self.vault / "Concepts/서울 회의.md").is_file():
            # A Mac opens the file under the typed name too.
            self.assertEqual([row["path"] for row in self.memory.related("Concepts/서울 회의.md")["related"]], [source])


class AnIndexOfAnEarlierVersion(ScriptCase):
    def test_it_is_built_again(self):
        path = self.note("place", "私は東京の事務所で会議をします")
        self.answer("東京")
        with closing(sqlite3.connect(self.vault / indexer.DB_NAME)) as conn, conn:
            conn.execute("UPDATE notes_fts SET body = '私は東京の事務所で会議をします' WHERE path = ?", (path,))
            digest = indexer.index_digest(conn)
        conn.close()
        indexer.save_manifest(self.vault, {**indexer.load_manifest(self.vault), "version": 1, "index": digest})
        self.assertIn(path, self.answer("東京"))


if __name__ == "__main__":
    unittest.main()
