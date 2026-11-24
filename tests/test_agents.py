import unittest

from helpers import PLUGIN
from geon_kit import mdfront


class AgentsTest(unittest.TestCase):
    def agent(self, name):
        return mdfront.read(PLUGIN / "agents" / f"{name}.md")

    def test_frontmatter_contract(self):
        expected = {"implementer": ("sonnet", "Read, Edit, Write, Bash, Grep, Glob"),
                    "qa": ("opus", "Read, Write, Bash, Grep, Glob"),
                    "fixer": ("opus", "Read, Edit, Write, Bash, Grep, Glob")}
        for name, (model, tools) in expected.items():
            meta, body = self.agent(name)
            self.assertEqual((meta["name"], meta["model"], meta["tools"]), (name, model, tools))
            self.assertTrue(meta["description"].startswith("Use when"), name)
            self.assertIn("brief", body)
            self.assertIn("Korean", body)
            self.assertLessEqual(len(body.splitlines()), 150, name)

    def test_role_contracts_are_spelled_out(self):
        needles = {
            "implementer": ["STATUS: DONE", "STATUS: BLOCKED", "IMPL:", "impl.md",
                            "never commit", "UNVERIFIED:", "capture --out"],
            "qa": ["VERDICT: PASS", "VERDICT: FAIL", "VERDICT: BLOCKED", "FINGERPRINT:",
                   "## Attempt", "unit fingerprint", "PRE_EXISTING", "WAIVED", "baseline",
                   "never edit product code", "capture --out"],
            "fixer": ["STATUS: FIXED", "STATUS: NEEDS_USER", "ERRORLOG:", "AGENT_MISTAKE",
                      "SPEC_GAP", "ENVIRONMENT", "PRE_EXISTING", "error find", "fix-"],
        }
        for name, expected in needles.items():
            _, body = self.agent(name)
            for needle in expected:
                self.assertIn(needle, body, f"{name}: {needle}")

    def test_record_templates(self):
        expected = {
            "impl.md": ["# 구현 보고 —", "## 요약", "## 변경", "## 추가한 테스트",
                        "## 실행한 검사", "## 확인하지 못한 것"],
            "qa.md": ["## Attempt", "### 수용 기준", "| 기준 | 충족 | 근거 |", "### 실행 결과",
                      "### 발견 사항", "### 지문", "fingerprint:"],
            "fix.md": ["# 조치 보고 —", "## 발견", "- 재현:", "- 근본 원인:", "- 분류:",
                       "- ErrorLog:", "- 조치:", "## 실행한 검사"],
        }
        for name, needles in expected.items():
            text = (PLUGIN / "templates" / name).read_text(encoding="utf-8")
            for needle in needles:
                self.assertIn(needle, text, f"{name}: {needle}")
