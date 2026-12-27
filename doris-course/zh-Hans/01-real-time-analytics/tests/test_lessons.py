"""Offline checks of the lessons (course.md) and of their links to the Labs and quizzes."""

import json
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
LESSONS = sorted(ROOT.glob("level*/module*/course.md"))


def objectives(lesson):
    """The numbered items of a lesson's Learning objectives section."""
    section = lesson.split("## 学习目标", 1)[1].split("\n## ", 1)[0]
    return re.findall(r"^\d+\. (.+)$", section, re.M)


def section(lesson, heading):
    """The text of one `## ` section, without its heading."""
    return lesson.split(f"\n## {heading}", 1)[1].split("\n## ", 1)[0]


def cover(notebook):
    return "".join(json.loads(notebook.read_text())["cells"][0]["source"])


class LessonTests(unittest.TestCase):
    def test_every_module_has_a_lesson(self):
        self.assertEqual([lesson.parent for lesson in LESSONS], sorted(ROOT.glob("level*/module*")))
        self.assertEqual(len(LESSONS), 10)

    def test_a_lesson_names_its_module_as_its_lab_and_quiz_do(self):
        for path in LESSONS:
            lesson = path.read_text()
            title = re.search(r"^# (模块 (\d+)　(.+))\n", lesson, re.M)
            with self.subTest(lesson=path.parent.name):
                self.assertIsNotNone(title)
                heading, number, name = title.groups()
                quiz_yaml = next(path.parent.glob("quiz*.yaml"))
                quiz = quiz_yaml.with_suffix(".ipynb")
                lab = next(path.parent.glob("lab*.ipynb"))
                self.assertEqual(yaml.safe_load(quiz_yaml.read_text())["title"], f"测验 {number}　{name}")
                self.assertIn(f"]({lab.name})", lesson)
                self.assertIn(f"]({quiz.name})", lesson)
                # The Lab's cover shows the module, the title, and the minutes that the lesson gives it.
                header = cover(lab)
                self.assertIn(f"**{heading}** · [讲义](course.md) · [测验]({quiz.name})", header)
                lab_title = re.search(rf"^## 实验 {number}　(.+)$", lesson, re.M)[1]
                lab_minutes = re.search(r"预计用时 \| 约 \d+ 分钟，阅读 \d+ 分钟，实验 (\d+) 分钟", lesson)[1]
                self.assertIn(f">实验 {int(number):02d} · Apache Doris 实时分析</div>", header)
                self.assertIn(f'font-weight:750;margin:0 0 10px">{lab_title}</div>', header)
                self.assertRegex(header, rf"约需? {lab_minutes} 分钟")
                self.assertEqual(header.count("<div"), header.count("</div>"))
                # The quiz's cover shows the module's name and leads back to the lesson and the Lab.
                quiz_header = cover(quiz)
                self.assertIn(f">测验 {int(number):02d} · Apache Doris 实时分析</div>", quiz_header)
                self.assertIn(f'font-weight:750;margin:0 0 10px">{name}</div>', quiz_header)
                self.assertIn(f"[讲义](course.md) · [实验]({lab.name})", quiz_header)
                self.assertIn("6 道单选题 · 每题附解析", quiz_header)
                self.assertEqual(quiz_header.count("<div"), quiz_header.count("</div>"))

    def test_a_lesson_has_the_sections_of_the_course_template(self):
        for path in LESSONS:
            lesson = path.read_text()
            with self.subTest(lesson=path.parent.name):
                headings = re.findall(r"^## (.+)$", lesson, re.M)
                for required in ("模块目标", "学习目标", "模块安排", "小结", "参考资料"):
                    self.assertIn(required, headings)
                self.assertTrue(any(heading.startswith("实验 ") for heading in headings))
                self.assertTrue(any(heading.startswith("测验 ") for heading in headings))
                self.assertLessEqual(3, len(objectives(lesson)))
                self.assertLessEqual(len(objectives(lesson)), 6)
                info = re.search(r"预计用时 \| 约 (\d+) 分钟，阅读 (\d+) 分钟，实验 (\d+) 分钟，测验 (\d+) 分钟", lesson)
                self.assertIsNotNone(info)
                total, *parts = (int(value) for value in info.groups())
                self.assertEqual(total, sum(parts))
                # The structure table lists every numbered section, in order, with its minutes.
                structure = section(lesson, "模块安排")
                listed = re.findall(r"^\| (\d+\.\d+ [^|]+?) \|", structure, re.M)
                self.assertEqual(listed, re.findall(r"^## (\d+\.\d+ .+)$", lesson, re.M))
                minutes = [int(value) for value in re.findall(r"^\| \d+\.\d+ [^|]+\| (\d+) 分钟 \|", structure, re.M)]
                self.assertEqual(sum(minutes), int(info.group(2)))
                self.assertRegex(structure, rf"(?m)^\| 实验 \d+ \| {info.group(3)} 分钟 \|")
                self.assertRegex(structure, rf"(?m)^\| 测验 \d+ \| {info.group(4)} 分钟 \|")
                # The summary returns to each objective, and the quiz section leads on.
                summary = section(lesson, "小结")
                self.assertEqual(len(re.findall(r"^- ", summary, re.M)), len(objectives(lesson)))
                quiz_section = lesson.split("\n## 测验 ", 1)[1].split("\n## ", 1)[0]
                self.assertIn("六道单选题", quiz_section)
                self.assertRegex(quiz_section, r"接下来学习|回到")

    def test_each_quiz_question_tests_an_objective_of_its_lesson(self):
        for path in LESSONS:
            quiz = yaml.safe_load(next(path.parent.glob("quiz*.yaml")).read_text())
            with self.subTest(lesson=path.parent.name):
                # One question per objective, in the lesson's own words.
                self.assertEqual(sorted(question["objective"] for question in quiz["questions"]),
                                 sorted(objectives(path.read_text())))

    def test_a_quiz_notebook_lists_the_objectives_it_assesses(self):
        for path in LESSONS:
            quiz = next(path.parent.glob("quiz*.ipynb"))
            cells = json.loads(quiz.read_text())["cells"]
            purpose = next("".join(cell["source"]) for cell in cells if cell.get("id") == "quiz-purpose")
            with self.subTest(quiz=quiz.name):
                self.assertEqual(re.findall(r"^\d+\. (.+)$", purpose, re.M), objectives(path.read_text()))

    def test_every_lab_ends_with_a_practice_and_a_collapsed_reference_solution(self):
        for path in LESSONS:
            lab = next(path.parent.glob("lab*.ipynb"))
            cells = json.loads(lab.read_text())["cells"]
            ids = [cell.get("id") for cell in cells]
            with self.subTest(lab=lab.name):
                start = ids.index("practice-task")
                self.assertEqual(ids[start:start + 5], ["practice-task", "practice-work", "practice-solution-md",
                                                        "practice-solution", "practice-expected"])
                task, work, _, solution, expected = cells[start:start + 5]
                self.assertRegex("".join(task["source"]), r"^## \d+\. 练习　")
                self.assertRegex("".join(task["source"]), r"预测|先猜")
                self.assertEqual("".join(work["source"]), "# Your code here")
                self.assertTrue(solution["metadata"]["jupyter"]["source_hidden"])
                self.assertIn("reference-solution", solution["metadata"]["tags"])
                self.assertTrue("".join(expected["source"]).startswith("**预期结果**"))
                # The practice comes before the optional stop and restart cells.
                stop = next(index for index, cell in enumerate(cells)
                            if re.match(r"### 停止(?:模块 9 集群| Doris| Kafka)",
                                        "".join(cell["source"])))
                self.assertLess(start, stop)

    def test_external_links_point_at_versioned_doris_documentation(self):
        for path in LESSONS:
            for url in re.findall(r"\((https://doris\.apache\.org/[^)]+)\)", path.read_text()):
                with self.subTest(lesson=path.parent.name, url=url):
                    self.assertRegex(url, r"^https://doris\.apache\.org/(docs/4\.x|community|use-cases)/")
            for url in re.findall(r"\((https://github\.com/apache/doris/blob/[^)]+)\)", path.read_text()):
                with self.subTest(lesson=path.parent.name, url=url):
                    self.assertIn("/blob/4.1.3/", url)


class ReadmeTests(unittest.TestCase):
    README = (ROOT / "README.md").read_text()

    def test_readme_has_the_sections_of_the_course_template(self):
        self.assertEqual(re.findall(r"^## (.+)$", self.README, re.M), [
            "适合谁", "学习目标", "课程大纲", "环境要求", "快速开始",
            "数据集", "清理环境", "常见问题",
        ])

    def test_readme_outline_leads_to_every_lesson_with_its_time(self):
        outline = self.README.split("## 课程大纲", 1)[1].split("\n## ", 1)[0]
        rows = re.findall(r"^\| (\d) \| \[(模块 \d+　[^\]]+)\]\(([^)]+)\) \| [^|]+ \| (\d+) 分钟 \|$", outline, re.M)
        self.assertEqual([row[2] for row in rows], [lesson.relative_to(ROOT).as_posix() for lesson in LESSONS])
        for level, name, path, minutes in rows:
            with self.subTest(module=name):
                # The outline uses the lesson's own name, level, and total time.
                lesson = (ROOT / path).read_text()
                self.assertTrue(f"# {name}\n" in lesson)
                self.assertEqual(path.split("/")[0], f"level{level}")
                self.assertIn(f"预计用时 | 约 {minutes} 分钟", lesson)

    def test_readme_lists_every_port_variable(self):
        variables = set(re.findall(r'env_port\("(DORIS_RTA_\w+)"', (ROOT / "doris_course/environment.py").read_text()))
        self.assertTrue(variables)
        for variable in sorted(variables):
            with self.subTest(variable=variable):
                self.assertIn(f"`{variable}`", self.README)


if __name__ == "__main__":
    unittest.main()
