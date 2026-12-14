#!/usr/bin/env python3
"""parser.py —— M3U 播放列表解析器（基础版 · 仅标准库）

用途
    1. 读取本地 .m3u / .m3u8 文件
    2. 提取频道名称、播放地址（顺带取出分组、台标、时长）
    3. 检查常见格式错误
    4. 检测重复的播放地址与重复的频道名称

用法
    python3 parser.py tests/sample_playlist.m3u
    python3 parser.py tests/sample_playlist.m3u --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ATTR_PATTERN = re.compile(r'([A-Za-z0-9_-]+)="([^"]*)"')
SUPPORTED_SCHEMES = ("http://", "https://", "rtmp://", "rtsp://", "udp://", "rtp://")
MAX_URL_PREVIEW = 60


@dataclass
class Channel:
    """一个频道条目。"""

    name: str
    url: str
    line_no: int
    duration: str = "-1"
    group: str = ""
    logo: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "url": self.url,
            "group": self.group,
            "logo": self.logo,
            "duration": self.duration,
            "line_no": self.line_no,
        }


@dataclass
class ParseResult:
    """解析结果：频道列表 + 问题清单。"""

    channels: List[Channel] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    duplicate_urls: Dict[str, int] = field(default_factory=dict)
    duplicate_names: Dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """没有任何格式问题时为 True。"""
        return not self.errors


def _shorten(text: str) -> str:
    """截断过长的地址，避免刷屏。"""
    if len(text) <= MAX_URL_PREVIEW:
        return text
    return text[: MAX_URL_PREVIEW - 3] + "..."


def _duplicates(values: List[str]) -> Dict[str, int]:
    """找出出现次数大于 1 的值。"""
    counter: Dict[str, int] = {}
    for value in values:
        counter[value] = counter.get(value, 0) + 1
    return {value: count for value, count in counter.items() if count > 1}


def _parse_extinf(line: str, line_no: int) -> Tuple[str, Dict[str, str], str]:
    """解析 #EXTINF 行，返回 (时长, 属性, 频道名)。"""
    body = line[len("#EXTINF:"):]
    if "," not in body:
        raise ValueError(f"第 {line_no} 行：#EXTINF 缺少逗号，无法识别频道名称")
    meta, name = body.split(",", 1)
    name = name.strip()
    if not name:
        raise ValueError(f"第 {line_no} 行：#EXTINF 的频道名称为空")
    duration = meta.split(" ", 1)[0].strip() or "-1"
    attrs = dict(ATTR_PATTERN.findall(meta))
    return duration, attrs, name


def parse_text(text: str) -> ParseResult:
    """解析 M3U 文本内容。"""
    result = ParseResult()
    lines = text.lstrip("\ufeff").splitlines()

    if not any(line.strip() for line in lines):
        result.errors.append("文件内容为空")
        return result

    if lines[0].strip().upper() != "#EXTM3U":
        result.errors.append("第 1 行：缺少 #EXTM3U 文件头（可能是普通文本或 .pls 格式）")

    pending: Optional[Tuple[int, str, Dict[str, str], str]] = None

    for index, raw in enumerate(lines, start=1):
        line = raw.strip()

        if not line:
            continue

        if line.upper() == "#EXTM3U":
            continue

        if line.upper().startswith("#EXTINF:"):
            if pending is not None:
                result.errors.append(f"第 {pending[0]} 行：#EXTINF 之后没有播放地址")
            try:
                duration, attrs, name = _parse_extinf(line, index)
            except ValueError as exc:
                result.errors.append(str(exc))
                pending = None
                continue
            pending = (index, duration, attrs, name)
            continue

        if line.startswith("#"):
            # 其他指令（#EXTVLCOPT、#EXTGRP 等）本版本直接忽略
            continue

        # 到这里应当是一条播放地址
        if pending is None:
            result.errors.append(f"第 {index} 行：出现播放地址但前面没有 #EXTINF")
            continue

        ext_line, duration, attrs, name = pending
        pending = None

        if not line.lower().startswith(SUPPORTED_SCHEMES):
            result.errors.append(f"第 {index} 行：播放地址协议不受支持 -> {_shorten(line)}")

        result.channels.append(
            Channel(
                name=name,
                url=line,
                line_no=index,
                duration=duration,
                group=attrs.get("group-title", ""),
                logo=attrs.get("tvg-logo", ""),
            )
        )

    if pending is not None:
        result.errors.append(f"第 {pending[0]} 行：#EXTINF 之后没有播放地址（文件已结束）")

    result.duplicate_urls = _duplicates([channel.url for channel in result.channels])
    result.duplicate_names = _duplicates([channel.name for channel in result.channels])
    return result


def parse_file(path: str | Path) -> ParseResult:
    """解析本地文件。"""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return parse_text(text)


def format_report(result: ParseResult, source: str) -> str:
    """把解析结果整理成便于阅读的文本。"""
    lines = [f"文件：{source}", f"解析到频道：{len(result.channels)} 个"]

    if result.channels:
        lines.append("")
        lines.append("前 5 个频道：")
        for channel in result.channels[:5]:
            prefix = f"[{channel.group}] " if channel.group else ""
            lines.append(f"  - {prefix}{channel.name}  ->  {_shorten(channel.url)}")

    if result.duplicate_urls:
        lines.append("")
        lines.append(f"重复播放地址：{len(result.duplicate_urls)} 个")
        for url, count in sorted(result.duplicate_urls.items()):
            lines.append(f"  - {_shorten(url)} × {count}")

    if result.duplicate_names:
        lines.append("")
        lines.append(f"重复频道名称：{len(result.duplicate_names)} 个")
        for name, count in sorted(result.duplicate_names.items()):
            lines.append(f"  - {name} × {count}")

    lines.append("")
    if result.errors:
        lines.append(f"格式问题：{len(result.errors)} 处")
        for message in result.errors:
            lines.append(f"  ! {message}")
    else:
        lines.append("格式检查：通过，没有发现结构性问题")

    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="解析本地 M3U 播放列表文件")
    parser.add_argument("file", help="本地 .m3u / .m3u8 文件路径")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    args = parser.parse_args(argv)

    path = Path(args.file)
    if not path.is_file():
        print(f"找不到文件：{path}", file=sys.stderr)
        return 2

    result = parse_file(path)

    if args.json:
        payload = {
            "file": str(path),
            "channels": [channel.to_dict() for channel in result.channels],
            "errors": result.errors,
            "duplicate_urls": result.duplicate_urls,
            "duplicate_names": result.duplicate_names,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_report(result, str(path)))

    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
