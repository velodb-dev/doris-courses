"""Simplified Chinese course files, grade compatibility, routing and installation."""
from itertools import permutations
import json
from pathlib import Path
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'ui/workshop')]
import content_files_contract
from course_files_producer import ordered_grading
import workshop_config as config
from workshop_content import consumer, event_from_template
from i18n import InstalledUI, LocaleUnavailable, Messages
from doris_workshop_ui import Renderer


ZH = 'zh-Hans'
NATIVE = ROOT / 'doris-course' / ZH


class SimplifiedChineseTests(unittest.TestCase):
    def test_installed_ui_and_environment_controls(self):
        translated = yaml.safe_load((NATIVE / 'ui.yaml').read_text())
        ui = InstalledUI({'en': Messages().source, ZH: translated})
        installed = InstalledUI.from_snapshot(ui.snapshot('a' * 64))
        for alias in ('zh', 'zh-Hans', 'ZH-cn', 'zh-SG', 'zh-Hans-CN', 'zh-Hans-SG'):
            with self.subTest(alias=alias):
                self.assertEqual(installed.context(explicit=alias).locale, ZH)
                self.assertEqual(installed.context(browser=alias + ', en;q=0.5').locale, ZH)
                with self.assertRaises(LocaleUnavailable):
                    InstalledUI().context(explicit=alias)
        for preference in ('zh-TW', 'zh-Hant-HK', 'zh-HK', 'zh-MO'):
            self.assertEqual(installed.context(browser=preference + ', en;q=0.8').locale, 'en')
        context = installed.context(preference='zh-CN')
        self.assertEqual(context.messages('quiz.text-15', number=2, total=6), '第 2 题，共 6 题')
        renderer = Renderer(context=context, asset_base='/workshop/static', home='/workshop/')
        self.assertIn('简体中文', renderer.language_picker())
        panel = renderer.environment_panel([{'kernel': 'doris-dw', 'title': '数据仓库'}],
            dict(url='/workshop/environment', kernel=None, phase='stopped', revision='initial', xsrf=''))
        self.assertIn('启动', panel)
        self.assertIn('locale=zh-Hans', panel)

    def test_native_bindings_allow_ordered_subsets_and_require_exact_digests(self):
        template = config.load_document(config.SPEC / 'examples/combined.example.yaml')
        legacy = config.load_document(config.SPEC / 'examples/multilingual.example.json')['content']
        translations = content_files_contract.LOCALES[1:]
        self.assertEqual(set(translations), {'kk-Cyrl', 'ru', ZH})
        for n in range(1, len(translations) + 1):
            for subset in permutations(translations, n):
                tags = ['en', *subset]
                value = dict(legacy, abi=consumer.FILES_ABI, capabilities=consumer.FILES_CAPABILITIES,
                             source_ref=template['course_ref'],
                             profiles=['real-time-analytics-complete', 'data-warehousing-complete',
                                       'observability-complete'],
                             available_locales=tags, default_locale=ZH if ZH in tags else 'en',
                             locale_digests={tag: str(i + 1) * 64 for i, tag in enumerate(tags)})
                with self.subTest(locales=tags):
                    consumer.validate_binding(value)
                    config.schema_check(value, 'content-binding.schema.json')
                    self.assertEqual(event_from_template(template, value)['content'], value)
        for invalid in (dict(value, default_locale='zh-CN'), dict(value, available_locales=tags + [ZH]),
                        dict(value, locale_digests=legacy['locale_digests']),
                        dict(value, available_locales=tags[::-1]),
                        dict(value, available_locales=['en', 'ru'], default_locale='ru'),
                        dict(value, abi=legacy['abi'], capabilities=legacy['capabilities'])):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    consumer.validate_binding(invalid)
                with self.assertRaises(config.ConfigError):
                    config.schema_check(invalid, 'content-binding.schema.json')

    def test_all_course_banks_preserve_the_order_and_grading(self):
        banks = sorted(NATIVE.glob('0*/level*/module*/quiz*.yaml'))
        self.assertEqual(len(banks), 33)
        for path in banks:
            with self.subTest(bank=path.name):
                source = yaml.safe_load((NATIVE.parent / path.relative_to(NATIVE)).read_text())
                target = yaml.safe_load(path.read_text())
                self.assertEqual(ordered_grading(source), ordered_grading(target))
                for question in target['questions']:
                    for key in ('objective', 'prompt', 'explanation'):
                        self.assertRegex(question[key], r'[\u4e00-\u9fff]')

    def test_notebooks_include_chinese_instructions(self):
        paths = sorted(NATIVE.glob('0*/level*/*/*.ipynb'))
        self.assertEqual(len(paths), 72)
        for path in paths:
            with self.subTest(notebook=path.name):
                cells = json.loads(path.read_text())['cells']
                for cell in cells:
                    if cell['cell_type'] == 'markdown':
                        self.assertRegex(''.join(cell['source']), r'[\u4e00-\u9fff]', cell['id'])


if __name__ == '__main__':
    unittest.main()
