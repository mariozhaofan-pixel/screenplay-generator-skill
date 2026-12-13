#!/usr/bin/env python3
"""Regression tests for the packaged helper scripts (standard library only).

Run: python -X utf8 -B tools/test_skill_scripts.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parents[1] / "viral-screenwriter" / "scripts"
FIELDS = (
    ("场景与人物", "便利店收银台，夜班店员林岚独自值守"),
    ("画面与构图", "{n}号机位中景，收银台占画面下三分之一"),
    ("摄影机", "35mm，胸口高度，固定机位"),
    ("前后景与遮挡", "前景货架遮住左侧门口"),
    ("调度（IN/CHANGE/OUT）", "IN=林岚低头点货{n}；CHANGE=门铃响起她抬头；OUT=她把扫码枪握在手里{n}"),
    ("表演与微动作", "她停住数钱的手"),
    ("台词/旁白/屏幕文字", "林岚：欢迎光临。"),
    ("环境/拟音/音效/音乐", "冰柜低频嗡声"),
    ("剪辑与节奏", "门铃声上切"),
    ("钩子职责与回收", "H01 第{n}次提示同一件商品"),
    ("连续性与制作边界", "收银台灯光保持冷白，第{n}镜"),
)


def shot(number: int, start: str, end: str, seconds: str, role: str, skip: str = "") -> str:
    lines = [f"### CUT{number:03d}｜{start}–{end}｜{seconds}秒｜{role}"]
    for name, value in FIELDS:
        value = value.format(n=number)
        if name == skip:
            value = "林岚抬头看门口，没有写出调度状态"
        lines.append(f"- **{name}：** {value}")
    return "\n".join(lines)


def storyboard(skip: str = "") -> str:
    return "\n\n".join([
        "# 夜班\n\n## 方向确认摘要\n\n- 平台/时长/画幅：竖屏 6秒 9:16\n- 一句话故事：夜班店员发现每位顾客都买同一件商品\n"
        "- 开头承诺：第一位顾客的异常购买\n- 主角欲望与不可逆代价：林岚想弄清原因，代价是错过下班\n"
        "- 高潮选择与结局承诺：她决定自己也买一件\n- 用户确认：用户要求直接成稿",
        "## 当期研究与使用边界\n\n调研截止：2026-11-25；未执行当期核验。",
        "## 钩子链与回收表\n\n| H-ID | 钩子 | 首次 | 回收方式 | 回收 | 说明 |\n|---|---|---|---|---|---|\n"
        "| H01 | 同一件商品 | CUT001 | 揭示 | CUT002 | 两镜内回收 |",
        "## 人物、场景与关键道具\n\n- 林岚：夜班店员。",
        "## 逐镜分镜",
        shot(1, "00:00:00.000", "00:00:03.000", "3", "门铃打断点货"),
        shot(2, "00:00:03.000", "00:00:06.000", "3", "顾客放下同一件商品", skip),
        "## 终检\n\n- 结构完整。\n",
    ])


def run(script: str, *args: str) -> subprocess.CompletedProcess:
    environment = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-X", "utf8", "-B", str(SCRIPTS / script), *args],
                          capture_output=True, encoding="utf-8", errors="replace",
                          env=environment, timeout=120, check=False)


class ValidateOutputTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="screenwriter-validate-")
        self.root = Path(self.temp.name)
        self.draft = self.root / "分镜主稿.md"
        self.draft.write_bytes(storyboard().encode("utf-8"))

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_final_requires_expected_duration(self) -> None:
        completed = run("validate_output.py", str(self.draft), "--mode", "final")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("--expected-duration", completed.stderr)

    def test_final_pass_and_module_style_aliases(self) -> None:
        report = self.root / "report.json"
        completed = run("validate_output.py", str(self.draft), "--mode", "final", "--expected-end", "6",
                        "--time-tolerance", "0.05", "-o", str(report))
        self.assertEqual(completed.returncode, 0, completed.stdout)
        self.assertTrue(json.loads(report.read_text(encoding="utf-8"))["ok"])
        completed = run("validate_output.py", str(self.draft), "--mode", "final", "--expected-duration", "6")
        self.assertEqual(completed.returncode, 0, completed.stdout)

    def test_coverage_end_uses_given_duration_not_300(self) -> None:
        completed = run("validate_output.py", str(self.draft), "--mode", "final", "--expected-duration", "300")
        self.assertEqual(completed.returncode, 1)
        self.assertIn("coverage must end at 300.000s", completed.stdout)

    def test_missing_input_is_a_fail_report(self) -> None:
        completed = run("validate_output.py", str(self.root / "missing.md"), "--mode", "final",
                        "--expected-duration", "6")
        self.assertEqual(completed.returncode, 1)
        report = json.loads(completed.stdout)
        self.assertFalse(report["ok"])
        self.assertIn("cannot read input file", report["errors"][0])

    def test_missing_blocking_state_is_reported_once_per_state(self) -> None:
        self.draft.write_bytes(storyboard(skip="调度（IN/CHANGE/OUT）").encode("utf-8"))
        completed = run("validate_output.py", str(self.draft), "--mode", "final", "--expected-duration", "6")
        self.assertEqual(completed.returncode, 1)
        errors = json.loads(completed.stdout)["errors"]
        self.assertNotIn("CUT002 blocking must contain IN/CHANGE/OUT", errors)
        for state in ("IN", "CHANGE", "OUT"):
            self.assertEqual(errors.count(f"CUT002 has empty or non-concrete {state} state"), 1)

    def test_revision_mode_still_checks_the_authorized_delta(self) -> None:
        baseline = self.root / "修改前基线.md"
        baseline.write_bytes(self.draft.read_bytes())
        self.draft.write_bytes(storyboard().replace("35mm，胸口高度，固定机位", "50mm，眼平高度，缓推", 1).encode("utf-8"))
        allowed = run("validate_output.py", str(self.draft), "--mode", "revision", "--baseline", str(baseline),
                      "--cuts", "CUT001", "--fields", "摄影机")
        self.assertEqual(allowed.returncode, 0, allowed.stdout)
        refused = run("validate_output.py", str(self.draft), "--mode", "revision", "--baseline", str(baseline),
                      "--cuts", "CUT002", "--fields", "摄影机")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("unauthorized change outside target cuts: CUT001", refused.stdout)

    def test_retired_modes_are_rejected(self) -> None:
        for mode in ("question", "confirmation"):
            self.assertEqual(run("validate_output.py", str(self.draft), "--mode", mode).returncode, 2)


class CheckScreenplayTests(unittest.TestCase):
    front = ("# 《夜班》\n**项目类型：** 悬疑短剧\n一句话介绍：店员遇到昨天的自己。\n"
             "## 项目梗概\n她把收银条藏进钱包。\n**人物小传**：\n林岚：夜班店员。\n")
    body = "## **第　一　集　《失物》**\n**1-1　便利店　夜　内**\n△林岚收起小票。\n"
    second = "第2集：来电\n2-1街口 夜 外/内\n林岚（OS）：第三集？钩子和 CUT001 都删了。\n"
    end = "**后续故事情节节奏：**\n第三集：林岚离开了小镇。\n"

    def inspect_draft(self, draft, status=0, scope="full"):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "中文 稿件.md"
            data = draft.encode("utf-8-sig") if isinstance(draft, str) else draft
            path.write_bytes(data)
            result = run("check_screenplay.py", str(path), "--scope", scope)
            self.assertEqual(result.returncode, status, result.stdout + result.stderr)
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(list(path.parent.iterdir()), [path])
            report = json.loads(result.stdout)
            self.assertEqual(report["ok"], status == 0)
            self.assertEqual(bool(report["errors"]), status != 0)
            if status == 1:
                self.assertTrue(all(i["line"] >= 1 for i in report["errors"]))
            return report

    def test_silent_action_monologue_and_planning(self):
        report = self.inspect_draft(self.front + self.body + self.second + self.end)
        self.assertEqual(report["episodes"], 2)
        self.inspect_draft(self.body, 0, "body")
        self.inspect_draft(self.second, 0, "body")
        self.inspect_draft(self.front + self.body + "后续故事情节节奏：已完结。")
        summary = self.front.replace("她把", "第一集：她把").split("\n", 1)[1]
        self.assertEqual(self.inspect_draft(summary + self.body + self.end)["warnings"][0]["line"], 1)

    def test_fields_and_order(self):
        full = self.front + self.body + self.end
        for bad in (full.replace("项目类型", "题材"), full.replace("悬疑短剧", ""),
                    full.replace("项目梗概", "人物小传"), full.replace("林岚：夜班店员。", "待补充"),
                    full.replace("第三集：林岚离开了小镇。", ""), self.front + self.end + self.body,
                    self.front + self.body, self.body + self.front + self.end):
            with self.subTest(draft=bad):
                self.inspect_draft(bad, 1)
        self.inspect_draft(full, 1, "body")

    def test_batch_limit_and_hidden_expansion(self):
        pair = self.front + self.body + self.second
        self.inspect_draft(pair + self.second + self.end, 1)
        self.inspect_draft(pair + self.end + "3-1街口 日 外\n△她上车。", 1)
        self.inspect_draft(pair + "后续故事情节节奏：3-1街口 日 外\n林岚：等等。", 1)

    def test_each_episode_requires_head_and_performance(self):
        for bad in ("", "1-1街口 日 外\n△她走了。", "第一集\n△她走了。",
                    self.body + "第二集\n2-1街口 夜 外\n字幕：午夜\n△\n林岚：",
                    "第一集\n1-1街口 日 外\n人物：林岚\n", self.body + "第二集\n林岚：喂。"):
            with self.subTest(draft=bad):
                self.inspect_draft(bad, 1, "body")

    def test_numbered_location_requires_distinct_scene_number(self):
        for gap in (" ", "　"):
            self.inspect_draft(f"第一集\n1-1{gap}301室 日 内\n△她走了。", 0, "body")
        self.inspect_draft("第一集\n1-1301 日 内\n△她走了。", 1, "body")
        self.inspect_draft("1-1 301室 日 内\n△她走了。", 1, "body")

    def test_leaks_and_placeholders(self):
        for leak in ("**钩子账本：** H01", "【后台分析】", "### CUT001｜0–5秒", "角色名：逐字对白。", "△这里加钩子"):
            self.inspect_draft(self.body + leak, 1, "body")
        draft = (SCRIPTS.parent / "assets/templates/screenplay-template.md").read_text(encoding="utf-8")
        self.inspect_draft(draft, 1)
        # 每次只残留一条模板说明，防止其他缺项遮蔽漏检。
        for line in draft.splitlines():
            if line.startswith(("《", "1-1", "△", "（", "角色名")):
                with self.subTest(placeholder=line):
                    self.inspect_draft(self.front + self.body + line + "\n" + self.end, 1)

    def test_input_errors(self):
        self.inspect_draft(b"\xff", 2)
        self.inspect_draft("", 2, "invalid")
        missing = run("check_screenplay.py", str(SCRIPTS / "missing.md"))
        self.assertEqual(missing.returncode, 2)
        self.assertFalse(json.loads(missing.stdout)["ok"])


class CheckEnvironmentTests(unittest.TestCase):
    def test_sync_mode_requires_python_311(self) -> None:
        completed = run("check_environment.py", "--mode", "sync")
        report = json.loads(completed.stdout)["modes"]["sync"]
        expected = sys.version_info >= (3, 11)
        self.assertEqual(report["ready"], expected)
        self.assertEqual(completed.returncode == 0, expected)

    def test_all_mode_keeps_media_scope(self) -> None:
        report = json.loads(run("check_environment.py", "--mode", "all").stdout)
        self.assertEqual(sorted(report["modes"]), ["asr", "ocr", "video", "writing"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
