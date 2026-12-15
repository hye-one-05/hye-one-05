import unittest
from eyes.gemini import response_text


class ModelResponseTextTests(unittest.TestCase):
    def test_completed_text_parts_and_thought_exclusion(self):
        value = {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [
            {'text': 'private', 'thought': True}, {'text': '{"x":'}, {'text': '1}'}]}}]}
        self.assertEqual(response_text(value), '{"x":1}')

    def test_null_or_malformed_text_becomes_a_handled_value_error(self):
        for parts in [[{'text': None}], [None], {}, [], [{'text': 123}]]:
            with self.subTest(parts=parts), self.assertRaises(ValueError):
                response_text({'candidates': [{'finishReason': 'STOP', 'content': {'parts': parts}}]})

    def test_incomplete_and_empty_envelopes_are_not_json(self):
        for value in [{}, {'candidates': []}, {'candidates': [None]},
                      {'candidates': [{'finishReason': 'MAX_TOKENS', 'content': {'parts': [{'text': '{}'}]}}]}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                response_text(value)


if __name__ == '__main__':
    unittest.main()
