#!/usr/bin/env python3
"""只读预检默认格式新稿（full）或仅正文稿（body）。不适用于窄修、非标稿或分镜稿，不评价创作质量。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

FIELDS = ("项目类型", "一句话介绍", "项目梗概", "人物小传", "后续故事情节节奏")
FIELD = re.compile(r"(" + "|".join(FIELDS) + r")\s*(?:[：:]\s*(.*))?$")
EPISODE = re.compile(r"第\s*([\d零〇一二两三四五六七八九十百千万]+)\s*集")
SCENE = re.compile(
    r"(\d+)\s*[-－—–]\s*\d+(?:\s+|(?=\D))(\S.*?)\s*[日夜]\s*[内外](?:\s*[/／]\s*[内外])?$"
)
SPEECH = re.compile(r"([^：:，。！？]+?)\s*[：:]\s*(.*)$")
INTERNAL = re.compile(
    r"(?:[-+*]\s*)?[【\[]?(?:(?:钩子账本|钩子链与回收表|人物练习表|来源台账|逆向检查|作者点评|"
    r"后台分析|人物分析|本集钩子|剧集记忆锚点|剧情简介|镜数预算|逐镜分镜)(?:\s*[：:】\]]|$)|"
    r"CUT\s*\d+(?:\s*[｜|：:】\]]|$))",
    re.I,
)
TEMPLATE = re.compile(
    r"△\s*写清人物手上的事，周围什么发生了变化|"
    r"《剧名》$|△\s*以本剧稳定的身份、关系、道具或情境锚点|（确有需要时写|角色名\s*[：:]\s*逐字对白|"
    r"（此文件是空白结构模板|(?:△\s*)?[（【\[]?这里加(?:简介|钩子|记忆锚点)"
)


def substantive(value: str) -> bool:
    return bool(re.search(r"\w", value)) and not re.fullmatch(
        r"\W*(?:待填(?:写)?|待补(?:充)?|占位|TODO|TBD)\W*", value, re.I
    )


def check(text: str, scope: str) -> dict:
    errors, warnings = [], []

    def error(line: int, message: str) -> None:
        errors.append({"line": line, "message": message})

    def warn(line: int, message: str) -> None:
        warnings.append({"line": line, "message": message})

    seen = {}
    field = None
    filled = False
    episodes = []
    scene = playable = False
    first = True

    def finish_section() -> None:
        if field:
            if not filled:
                error(seen[field], f"{field}为空或只有占位符")
        elif episodes:
            if not scene:
                error(episodes[-1], "本集缺少标准场头（如 1-1车站 夜 外）")
            elif not playable:
                error(episodes[-1], "本集场头后缺少△动作或逐字对白")

    for number, raw in enumerate(text.splitlines(), 1):
        line = re.sub(r"^#{1,6}\s*", "", raw.strip()).replace("**", "").replace("__", "").strip()
        if not line:
            continue
        if first and scope == "full" and not re.fullmatch(r"《.+》", line):
            warn(number, "请确认剧名是否以《片名》置顶")
        first = False
        if TEMPLATE.match(line) or INTERNAL.match(line):
            error(number, "发现模板说明、后台标签或分镜标记")
            continue

        label = FIELD.fullmatch(line)
        if label:
            finish_section()
            field, value = label.groups()
            if scope == "body":
                error(number, "仅正文稿含项目栏目")
            elif field in seen:
                error(number, f"{field}重复")
            elif FIELDS.index(field) != len(seen) or bool(episodes) != (field == FIELDS[-1]):
                error(number, f"{field}位置错误")
            seen[field] = number
            filled = False
            if not value:
                continue
            if field != FIELDS[-1]:
                filled = substantive(value)
                continue
            line = value

        # 后续节奏允许以“第三集：……”列计划，场头或动作段则表明仍在展开正文。
        episode = EPISODE.match(line)
        if field == FIELDS[-1]:
            if SCENE.fullmatch(line) or line.startswith("△"):
                error(number, "后续故事情节节奏中出现正文场头或动作段")
            else:
                filled |= substantive(line[episode.end():] if episode else line)
            continue

        # 梗概可能按集概述；真正的集标题应在人物小传之后。
        if episode and field not in FIELDS[:3]:
            finish_section()
            field = None
            episodes.append(number)
            scene = playable = False
            if len(episodes) > 2:
                error(number, "正文超过两集（重复版本也计入）")
            continue

        head = SCENE.fullmatch(line)
        if head or line.startswith("△"):
            if field or not episodes:
                error(number, "场头或动作段未置于集号之后的正文中")
            elif head:
                scene = True
                if head[2] == "地点":
                    error(number, "场头地点仍为模板占位")
            elif scene:
                playable |= substantive(line[1:])
            else:
                warn(number, "动作出现在首个场头之前")
        elif field:
            filled |= substantive(line)
        elif episodes and scene:
            speech = SPEECH.fullmatch(line)
            if speech and speech[1] not in {"字幕", "人物", "人物清单", "场景", "时间", "地点", "备注"}:
                playable |= substantive(speech[2])

    finish_section()
    if scope == "full":
        for name in FIELDS:
            if name not in seen:
                error(1, f"缺少{name}")
    if not episodes:
        error(1, "缺少正文集号")
    return {"ok": not errors, "scope": scope, "episodes": len(episodes), "errors": errors, "warnings": warnings}


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ValueError(message)


def main() -> int:
    parser = Parser(description=__doc__)
    parser.add_argument("draft", type=Path)
    parser.add_argument("--scope", choices=["full", "body"], default="full")
    try:
        args = parser.parse_args()
        report = check(args.draft.read_text(encoding="utf-8-sig"), args.scope)
        status = 0 if report["ok"] else 1
    except (OSError, ValueError) as exc:
        report = {"ok": False, "errors": [{"line": None, "message": str(exc)}], "warnings": []}
        status = 2
    sys.stdout.buffer.write((json.dumps(report, ensure_ascii=False) + "\n").encode("utf-8"))
    return status


if __name__ == "__main__":
    sys.exit(main())
