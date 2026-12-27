"""Check Simplified Chinese course 02 text and fragment links without inspecting learner outputs."""

import json
from pathlib import Path
import re
import unittest
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".runtime", ".venv", ".ipynb_checkpoints", "__pycache__"}


def authored_files():
    for path in ROOT.rglob("*"):
        if any(part in SKIP or part.startswith(".") for part in path.relative_to(ROOT).parts):
            continue
        if path.suffix not in {".md", ".py", ".yaml", ".yml", ".ipynb"}:
            continue
        if path.suffix == ".ipynb":
            cells = json.loads(path.read_text())["cells"]
            yield path, "\n".join("".join(cell["source"]) for cell in cells)
        else:
            yield path, path.read_text()


def heading_ids(text):
    # Localized headings retain explicit fragment aliases for incoming links.
    yield from re.findall(r'^<a id="([^"]+)"></a>$', text, re.MULTILINE)
    counts = {}
    for heading in re.findall(r"^#{1,6}\s+(.+)$", text, re.MULTILINE):
        heading = re.sub(r"<[^>]*>", "", heading).lower()
        slug = re.sub(r"[^\w\- ]", "", heading).replace(" ", "-")
        index = counts.get(slug, 0)
        counts[slug] = index + 1
        yield slug if index == 0 else f"{slug}-{index}"


class SimplifiedChineseMaterialTest(unittest.TestCase):
    def test_authored_text_is_simplified_chinese(self):
        for path, text in authored_files():
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertNotRegex(text, r"[\u0400-\u04ff]")
                if path.suffix == ".md" or path.name == "course.yaml" or path.match("quiz*.yaml"):
                    self.assertRegex(text, r"[\u3400-\u4dbf\u4e00-\u9fff]")
                if path.suffix == ".ipynb":
                    for cell in json.loads(path.read_text())["cells"]:
                        if cell["cell_type"] == "markdown":
                            self.assertRegex("".join(cell["source"]), r"[\u3400-\u4dbf\u4e00-\u9fff]", cell["id"])

    def test_local_markdown_fragments_match_translated_headings(self):
        for path, text in authored_files():
            if path.suffix not in {".md", ".ipynb"}:
                continue
            for target in re.findall(r"\]\(([^\s)]+)\)", text):
                url = urlsplit(target)
                if url.scheme or url.netloc or not url.fragment:
                    continue
                dest = (path.parent / unquote(url.path)).resolve() if url.path else path
                if dest.suffix != ".md":
                    continue
                with self.subTest(source=str(path), target=target):
                    self.assertTrue(dest.is_file())
                    self.assertIn(unquote(url.fragment), set(heading_ids(dest.read_text())))

    def test_level2_local_links_resolve(self):
        for path, text in authored_files():
            if path.relative_to(ROOT).parts[0] != "level2":
                continue
            if path.suffix not in {".md", ".ipynb"}:
                continue
            for target in re.findall(r"\]\(([^\s)]+)\)", text):
                url = urlsplit(target)
                if url.scheme or url.netloc or not url.path:
                    continue
                with self.subTest(source=str(path), target=target):
                    self.assertTrue((path.parent / unquote(url.path)).exists())


if __name__ == "__main__":
    unittest.main()
