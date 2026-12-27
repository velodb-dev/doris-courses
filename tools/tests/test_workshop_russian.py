"""Russian routing, UI, and exact language bindings for course-file releases."""
import json
from pathlib import Path
import sys
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'ui/workshop')]
import content_contract_v2
import content_files_contract
import workshop_config as config
from workshop_content import consumer, event_from_template
from i18n import InstalledUI, LocaleUnavailable, Messages
from doris_workshop_ui import Renderer


class RussianTests(unittest.TestCase):
    def test_registered_locale_is_available_only_when_installed(self):
        content_contract_v2.validate_registry(content_files_contract.REGISTRY)
        data = yaml.safe_load((ROOT / 'doris-course/ru/ui.yaml').read_text())
        installed = InstalledUI({'en': Messages().source, 'ru': data})
        for alias in ('ru', 'ru-RU', 'ru-KZ', 'RU-cyrl'):
            with self.subTest(alias=alias):
                context = installed.context(explicit=alias)
                self.assertEqual(context.locale, 'ru')
                self.assertEqual(context.messages('quiz.text-2'), 'Проверить ответ')
                self.assertEqual(context.direction, 'ltr')
        self.assertEqual(installed.context(browser='ru-RU, en;q=0.5').locale, 'ru')
        self.assertEqual(installed.context(browser='kk-KZ').locale, 'en')
        with self.assertRaises(LocaleUnavailable):
            InstalledUI().context(explicit='ru')
        self.assertEqual(InstalledUI.from_snapshot(installed.snapshot('a' * 64)).messages['ru'].messages, data)
        ui = Renderer(context=context, asset_base='/workshop/static', home='/workshop/')
        self.assertIn('Русский', ui.language_picker())
        html = ui.environment_panel([{'kernel': 'doris-dw', 'title': 'Хранилища данных'}],
            dict(url='/workshop/environment', kernel=None, phase='stopped', revision='initial', xsrf=''))
        self.assertIn('Запустить', html)
        self.assertIn('locale=ru', html)

    def test_native_profiles_accept_ru_without_weakening_overlay_bindings(self):
        example = json.loads((config.SPEC / 'examples/multilingual.example.json').read_text())
        legacy = example['content']
        consumer.validate_binding(legacy)
        for locales in (['en', 'ru'], ['en', 'kk-Cyrl', 'ru'], ['en', 'ru', 'kk-Cyrl']):
            digest = {tag: str(i + 1) * 64 for i, tag in enumerate(locales)}
            value = dict(legacy, abi=consumer.FILES_ABI, capabilities=consumer.FILES_CAPABILITIES,
                         available_locales=locales, default_locale='ru', locale_digests=digest)
            consumer.validate_binding(value)
            config.schema_check(value, 'content-binding.schema.json')
            config.schema_check(dict(example, content=value), 'config.schema.json')
            for invalid in (dict(value, locale_digests={'en': '1' * 64}),
                            dict(value, default_locale='ru-RU'),
                            dict(value, available_locales=locales + ['ru']),
                            dict(value, abi=legacy['abi'], capabilities=legacy['capabilities'])):
                with self.subTest(languages=locales, invalid=invalid):
                    with self.assertRaises(ValueError):
                        consumer.validate_binding(invalid)
                    with self.assertRaises(config.ConfigError):
                        config.schema_check(invalid, 'content-binding.schema.json')
        with self.assertRaises(ValueError):
            consumer.validate_binding(dict(legacy, default_locale='ru'))

    def test_combined_event_pins_the_release_and_preserves_the_learner(self):
        template = config.load_document(config.SPEC / 'examples/combined.example.yaml')
        example = config.load_document(config.SPEC / 'examples/multilingual.example.json')
        binding = dict(example['content'], abi=consumer.FILES_ABI, capabilities=consumer.FILES_CAPABILITIES,
                       source_ref=template['course_ref'], default_locale='ru',
                       profiles=['real-time-analytics-complete', 'data-warehousing-complete', 'observability-complete'],
                       available_locales=['en', 'kk-Cyrl', 'ru'],
                       locale_digests={**example['content']['locale_digests'], 'ru': '4' * 64})
        event = event_from_template(template, binding)
        self.assertEqual(event['learner_ids'], ['s001'])
        self.assertEqual(event['content'], binding)
        self.assertEqual(event['course_profiles'], binding['profiles'])
        self.assertEqual(template['schema_version'], 1)
        with self.assertRaisesRegex(config.ConfigError, 'prebuilt'):
            event_from_template(config.load_document(config.SPEC / 'examples/prebuilt.example.yaml'), binding)

    def test_russian_has_separate_ui_and_preserves_question_and_option_order(self):
        russian = ROOT / 'doris-course/ru'
        banks = sorted(russian.glob('0*/level*/module*/quiz*.yaml'))
        self.assertEqual(len(banks), 33)
        for path in banks:
            with self.subTest(path=path.name):
                src = yaml.safe_load((russian.parent / path.relative_to(russian)).read_text())
                target = yaml.safe_load(path.read_text())
                def grading(bank):
                    return [(q['id'], q['type'], [option['id'] for option in q['options']], q['answer'])
                            for q in bank['questions']]
                self.assertEqual(grading(src), grading(target))
                self.assertEqual(src['passing_score_percent'], target['passing_score_percent'])
                for question in target['questions']:
                    for key in ('prompt', 'objective', 'explanation'):
                        self.assertRegex(question[key], '[А-Яа-яЁё]')


if __name__ == '__main__':
    unittest.main()
