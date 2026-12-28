"""The rules are written in three places. They must say the same thing under the same number."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# One phrase per rule that all three texts share. A new or moved rule has to be entered here.
TOPIC = {1: "number without a source", 2: "arithmetic in your head", 3: "make sure it can fail", 4: "held-out data opens once",
         5: "do not assume", 6: "label every statement", 7: "failures first", 8: "differs only in the claimed factor",
         9: "after", 10: "check the instrument before designing the method", 11: "holds? for the whole test",
         12: "you do not grade your own work", 13: "cite only what you opened", 14: "never refuse", 15: "log every deviation",
         16: "bound the claim", 17: "rehearse the evaluation", 18: "count a search once", 19: "after five returns",
         20: "approval comes from a person", 21: "when a result changes", 22: "a status is earned",
         23: "run of its own, inside limits"}


def lists():
    table = (ROOT / "docs" / "rules.md").read_text(encoding="utf-8")
    yield "docs/rules.md", {int(n): rule for n, rule in re.findall(r"(?m)^\| (\d+) \| (.*?) \|", table)}
    for name in ("src/burhan/templates/AGENTS.md", "skills/research/SKILL.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        section = re.split(r"(?m)^## ", text[text.lower().index("## rules" if "## Rules" in text else "## the rules"):])[1]
        yield name, {int(n): " ".join(rule.replace("**", "").split())
                     for n, rule in re.findall(r"(?ms)^(\d+)\. (.*?)(?=^\d+\. |\Z)", section)}


class Rules(unittest.TestCase):
    def test_every_list_has_every_rule_under_the_same_number(self):
        for name, rules in lists():
            self.assertEqual(list(rules), list(TOPIC), name)
            for number, topic in TOPIC.items():
                self.assertRegex(rules[number].lower(), topic, f"{name}, rule {number}")

    def test_the_readme_gives_the_right_count(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"(\d+) rules", text)), {str(len(TOPIC))})

    def test_the_count_in_words_is_right_too(self):
        words = {23: "Twenty-three"}[len(TOPIC)]
        for name in ("README.md", "docs/rules.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"([A-Z][a-z]+-[a-z]+) rules\b", text), [words], name)


if __name__ == "__main__":
    unittest.main()
