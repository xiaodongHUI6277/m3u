"""test_parser.py —— parser.py 的单元测试

全部使用虚构数据（example.com），不涉及任何真实订阅源。
运行：python3 -m unittest discover -s tests -v
"""

import sys
import unittest

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from parser import parse_file, parse_text  # noqa: E402

SAMPLE = Path(__file__).with_name("sample_playlist.m3u")


class ParserTest(unittest.TestCase):
    """针对示例播放列表的解析结果做断言。"""

    @classmethod
    def setUpClass(cls):
        cls.result = parse_file(SAMPLE)

    def test_channel_count(self):
        self.assertEqual(len(self.result.channels), 4)

    def test_name_and_url_extracted(self):
        first = self.result.channels[0]
        self.assertEqual(first.name, "示例新闻一台")
        self.assertEqual(first.url, "https://example.com/live/demo-news-01.m3u8")
        self.assertEqual(first.group, "示例新闻")

    def test_duplicate_url_detected(self):
        self.assertIn("https://example.com/live/demo-news-01.m3u8", self.result.duplicate_urls)

    def test_duplicate_name_detected(self):
        self.assertIn("示例新闻一台", self.result.duplicate_names)

    def test_missing_url_reported(self):
        joined = "\n".join(self.result.errors)
        self.assertIn("没有播放地址", joined)

    def test_unsupported_scheme_reported(self):
        joined = "\n".join(self.result.errors)
        self.assertIn("协议不受支持", joined)

    def test_result_not_ok(self):
        self.assertFalse(self.result.ok)


class EdgeCaseTest(unittest.TestCase):
    """边界情况。"""

    def test_empty_text(self):
        result = parse_text("")
        self.assertFalse(result.ok)
        self.assertIn("文件内容为空", result.errors[0])

    def test_missing_header(self):
        result = parse_text('#EXTINF:-1,测试频道\nhttps://example.com/a.m3u8\n')
        self.assertFalse(result.ok)
        self.assertIn("#EXTM3U", result.errors[0])

    def test_clean_playlist_passes(self):
        text = (
            "#EXTM3U\n"
            '#EXTINF:-1 group-title="示例",干净频道\n'
            "https://example.com/live/clean.m3u8\n"
        )
        result = parse_text(text)
        self.assertTrue(result.ok)
        self.assertEqual(len(result.channels), 1)

    def test_url_without_extinf(self):
        text = "#EXTM3U\nhttps://example.com/orphan.m3u8\n"
        result = parse_text(text)
        self.assertFalse(result.ok)
        self.assertIn("前面没有 #EXTINF", result.errors[0])


if __name__ == "__main__":
    unittest.main()
