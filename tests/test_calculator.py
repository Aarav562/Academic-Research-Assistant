import unittest

from agents.agent import _numbers_from
from agents.tools import extract_expression, safe_calculator_tool


class CalculatorTest(unittest.TestCase):
    def test_correct_results(self):
        cases = {
            "What is 25 x 4 plus 3?": "103",
            "sqrt(16) + 2": "6",
            "square root of 16 plus 2": "6",
            "What is 17 mod 5 + 1": "3",
            "20% of 50 plus 3": "13",
            "What is the average of 5, 10 and 15?": "10",
            "three times seven": "21",
            "1,000,000 / 4": "250000",
            "2 to the power of 10": "1,024",
            "-5 + 3": "-2",
        }
        for question, answer in cases.items():
            with self.subTest(question):
                res = safe_calculator_tool(question)
                self.assertTrue(res["success"], res["result"])
                self.assertTrue(res["result"].endswith(f"= **{answer}**"), res["result"])

    def test_refuses_what_it_does_not_understand(self):
        for question in ["log(100) * 2", "half of 50 plus 10", "5 factorial + 1", "5% - 3", "15% of (100+20)",
                         "10% of 5 squared", "twenty-five times 2", "compare results from 2017-2020", "25", "", "10 / 0"]:
            with self.subTest(question):
                self.assertFalse(safe_calculator_tool(question)["success"])

    def test_no_code_is_evaluated(self):
        self.assertEqual(extract_expression("__import__('os').getcwd()"), "")

    def test_planner_expression_must_match_the_question(self):
        accepted = [("(5+10+15)/3", "average of 5, 10 and 15"), ("16**0.5 + 2", "square root of 16 plus 2"),
                    ("100*1.05**3", "100 grows 5% for 3 years"), ("3*7", "three times seven")]
        rejected = [("25 / 100 * 80", "what is 12 times 9"),       # copied from an example
                    ("5 + 10 / 3", "average of 5, 10 and 15"),     # dropped an operand
                    ("", "what is 12 times 9"), ("1 + 1", "add them up")]
        for expression, question in accepted:
            with self.subTest(expression):
                self.assertTrue(_numbers_from(expression, question))
        for expression, question in rejected:
            with self.subTest(expression):
                self.assertFalse(_numbers_from(expression, question))


if __name__ == "__main__":
    unittest.main()
