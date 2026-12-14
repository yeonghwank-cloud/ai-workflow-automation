"""Offline tests for phonelink_mcp.py.

No phone, no Phone Link app and no network are needed: a fake Phone Link data
folder with small SQLite databases is built in a temporary directory, and the
server module is pointed at it. UI Automation actions (send/fetch/delete) are
only exercised up to their safety checks, never against a real window.
"""

import base64
import csv
import datetime
import importlib.util
import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SERVER = ROOT / "phonelink_mcp.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("phonelink_mcp_under_test", SERVER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pl = _load_module()

NOW = datetime.datetime.now(datetime.timezone.utc)


def ft(**delta):
    """FILETIME for `now - delta`, the format Phone Link stores."""
    return pl._filetime(NOW - datetime.timedelta(**delta))


def mojibake(text):
    """How Phone Link stores some UTF-8 MMS subjects (decoded as Latin-1)."""
    return text.encode("utf-8").decode("latin-1")


def build_fake_phone_link(package_dir):
    db_dir = os.path.join(package_dir, "LocalCache", "Indexed", "TEST-DEVICE-GUID", "System", "Database")
    os.makedirs(db_dir)

    with sqlite3.connect(os.path.join(db_dir, "contacts.db")) as conn:
        conn.executescript("""
            create table contact (contact_id integer primary key, display_name text);
            create table phonenumber (contact_id integer, phone_number text, display_phone_number text);
        """)
        conn.executemany("insert into contact values (?, ?)", [(1, "홍길동"), (2, "김철수"), (3, "김철민")])
        conn.executemany("insert into phonenumber values (?, ?, ?)", [
            (1, "+821011112222", "010-1111-2222"),
            (2, "01033334444", "010-3333-4444"),
            (3, "01055556666", "010-5555-6666"),
        ])
    conn.close()

    with sqlite3.connect(os.path.join(db_dir, "phone.db")) as conn:
        conn.executescript("""
            create table conversation (thread_id integer, recipient_list text, timestamp integer,
                                       msg_count integer, unread_count integer);
            create table rcs_conversation (thread_id integer, recipient_list text, timestamp integer,
                                           msg_count integer, unread_count integer);
            create table message (message_id integer, thread_id integer, type integer,
                                  from_address text, body text, timestamp integer);
            create table mms (message_id integer, thread_id integer, type integer,
                              from_address text, subject text, timestamp integer);
            create table mms_part (part_id integer, message_id integer, content_type text, text text,
                                   sequence_num integer, blob blob, name text);
            create table rcs_chat (message_id integer, thread_id integer, type integer,
                                   from_address text, body text, timestamp integer);
        """)
        conn.executemany("insert into conversation values (?, ?, ?, ?, ?)", [
            (1, "+821011112222", ft(minutes=40), 3, 1),
            (2, "01033334444", ft(days=2), 2, 0),
            (3, "01055556666", ft(days=3), 1, 0),
        ])
        # Same person as thread 1, written differently: must merge into one conversation.
        conn.execute("insert into rcs_conversation values (?, ?, ?, ?, ?)", (10, "010-1111-2222", ft(minutes=30), 1, 0))
        conn.executemany("insert into message values (?, ?, ?, ?, ?, ?)", [
            (1, 1, 1, "+821011112222", "내일 3시 회의 가능하세요?", ft(hours=1)),
            (2, 1, 2, "", "네 가능합니다", ft(minutes=50)),
            (3, 2, 1, "01033334444", "택배 도착했습니다", ft(days=2)),
            (4, 3, 1, "01055556666", "안녕하세요", ft(days=3)),
            (5, 2, 1, "01033334444", "오래된 문자", ft(days=10)),
        ])
        conn.execute("insert into mms values (?, ?, ?, ?, ?, ?)",
                     (100, 1, 1, "+821011112222", mojibake("사진"), ft(minutes=40)))
        conn.executemany("insert into mms_part values (?, ?, ?, ?, ?, ?, ?)", [
            (1000, 100, "text/plain", "사진 보내요", 0, None, None),
            (1001, 100, "image/jpeg", None, 1, b"\xff\xd8fake-jpeg", "a.jpg"),
        ])
        conn.execute("insert into rcs_chat values (?, ?, ?, ?, ?, ?)",
                     (200, 10, 1, "010-1111-2222", "RCS 메시지 테스트", ft(minutes=30)))
    conn.close()

    with sqlite3.connect(os.path.join(db_dir, "notifications.db")) as conn:
        conn.execute("create table notifications (json text, post_time integer)")
        stamp = int((NOW - datetime.timedelta(minutes=5)).timestamp() * 1000)
        note = {"appName": "테스트앱", "title": "알림 제목", "text": "알림 본문", "postTime": stamp}
        conn.execute("insert into notifications values (?, ?)", (json.dumps(note, ensure_ascii=False), stamp))
        conn.execute("insert into notifications values (?, ?)", ("not json", stamp - 1000))
    conn.close()

    with sqlite3.connect(os.path.join(db_dir, "photos.db")) as conn:
        conn.execute("""create table media (id integer, name text, taken_time integer, width integer, height integer,
                                            size integer, mime_type text, thumbnail blob, media blob)""")
        conn.executemany("insert into media values (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (1, "IMG_0001.jpg", ft(days=1), 4000, 3000, 2 * 1048576, "image/jpeg", b"thumb-bytes", None),
            (2, "IMG_0002.jpg", ft(days=40), 4000, 3000, 1048576, "image/jpeg", None, None),
        ])
    conn.close()


class FakeDataTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.package_dir = os.path.join(cls._tmp.name, "Packages", "Microsoft.YourPhone_8wekyb3d8bbwe")
        build_fake_phone_link(cls.package_dir)
        cls._saved_package_dir = pl.PACKAGE_DIR
        pl.PACKAGE_DIR = cls.package_dir

    @classmethod
    def tearDownClass(cls):
        pl.PACKAGE_DIR = cls._saved_package_dir
        cls._tmp.cleanup()


class HelperTests(unittest.TestCase):
    def test_norm_treats_korean_country_code_as_domestic(self):
        self.assertEqual(pl._norm("+82 10-1234-5678"), "01012345678")
        self.assertEqual(pl._norm("010-1234-5678"), "01012345678")
        self.assertEqual(pl._norm(""), "")
        self.assertEqual(pl._norm(None), "")

    def test_fix_text_restores_latin1_mojibake_only(self):
        self.assertEqual(pl._fix_text(mojibake("사진 보냄")), "사진 보냄")
        self.assertEqual(pl._fix_text("이미 정상인 한글"), "이미 정상인 한글")
        self.assertEqual(pl._fix_text("café"), "café")
        self.assertEqual(pl._fix_text(None), "")

    def test_time_reads_filetime_epoch_ms_and_epoch_seconds(self):
        moment = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.timezone.utc)
        self.assertEqual(pl._time(pl._filetime(moment)), moment)
        self.assertEqual(pl._time(int(moment.timestamp() * 1000)), moment)
        self.assertEqual(pl._time(int(moment.timestamp())), moment)
        self.assertIsNone(pl._time(0))

    def test_since_zero_days_means_everything(self):
        self.assertEqual(pl._since(None), 0)
        self.assertGreater(pl._since(1), pl._since(2))


class ProtocolTests(unittest.TestCase):
    def call(self, method, params=None, req_id=1):
        return pl._handle({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})

    def test_initialize_echoes_supported_protocol_version(self):
        reply = self.call("initialize", {"protocolVersion": "2025-03-26"})
        self.assertEqual(reply["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(reply["result"]["serverInfo"]["name"], "phonelink")
        self.assertIn("tools", reply["result"]["capabilities"])

    def test_initialize_falls_back_for_unknown_version(self):
        reply = self.call("initialize", {"protocolVersion": "1999-01-01"})
        self.assertIn(reply["result"]["protocolVersion"], pl.PROTOCOL_VERSIONS)

    def test_tools_list_is_complete_and_marks_write_tools(self):
        tools = {t["name"]: t for t in self.call("tools/list")["result"]["tools"]}
        self.assertEqual(len(tools), 14)
        for tool in tools.values():
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertTrue(tool["description"])
        self.assertFalse(tools["send_message"]["annotations"]["readOnlyHint"])
        self.assertTrue(tools["delete_photo"]["annotations"]["destructiveHint"])
        self.assertEqual(sorted(tools["delete_photo"]["inputSchema"]["required"]), ["confirm", "photo_id"])

    def test_notifications_get_no_reply_and_unknown_methods_error(self):
        self.assertIsNone(pl._handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertEqual(self.call("does/not/exist")["error"]["code"], -32601)
        self.assertEqual(self.call("ping")["result"], {})

    def test_unknown_tool_and_bad_arguments_are_tool_errors(self):
        reply = self.call("tools/call", {"name": "no_such_tool", "arguments": {}})
        self.assertTrue(reply["result"]["isError"])
        reply = self.call("tools/call", {"name": "read_conversation", "arguments": {}})
        self.assertTrue(reply["result"]["isError"])

    def test_missing_phone_link_data_is_reported_not_crashing(self):
        saved = pl.PACKAGE_DIR
        with tempfile.TemporaryDirectory() as empty:
            pl.PACKAGE_DIR = empty
            try:
                reply = self.call("tools/call", {"name": "phone_status", "arguments": {}})
            finally:
                pl.PACKAGE_DIR = saved
        self.assertTrue(reply["result"]["isError"])
        self.assertIn("Phone Link", reply["result"]["content"][0]["text"])

    def test_stdio_server_round_trip(self):
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        stdin = "\n".join(json.dumps(r) for r in requests) + "\nnot-json\n"
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        proc = subprocess.run([sys.executable, "-X", "utf8", str(SERVER)], input=stdin.encode("utf-8"),
                              capture_output=True, timeout=60, env=env)
        replies = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines() if line.strip()]
        self.assertEqual([r.get("id") for r in replies], [1, 2, None])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(len(replies[1]["result"]["tools"]), 14)
        self.assertEqual(replies[2]["error"]["code"], -32700)


class MessageTests(FakeDataTestCase):
    def test_phone_status_counts_threads_and_messages(self):
        text = pl.phone_status()
        self.assertIn("대화 4개", text)
        self.assertIn("메시지 7개", text)
        self.assertIn("사진 2장", text)
        self.assertIn("휴대폰 알림 2개", text)

    def test_list_conversations_merges_sms_and_rcs_threads_newest_first(self):
        text = pl.list_conversations()
        lines = [line for line in text.splitlines() if line.startswith("- ")]
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("- 홍길동"))
        self.assertIn("안읽음 1", lines[0])
        self.assertIn("RCS 메시지 테스트", lines[0])

    def test_list_conversations_filters(self):
        self.assertIn("홍길동", pl.list_conversations(unread_only=True))
        self.assertNotIn("김철수", pl.list_conversations(unread_only=True))
        self.assertIn("김철수", pl.list_conversations(query="3333"))
        self.assertEqual(pl.list_conversations(query="없는사람"), "조건에 맞는 대화가 없습니다.")

    def test_read_conversation_by_number_or_name(self):
        by_number = pl.read_conversation("+82 10 1111 2222")
        by_name = pl.read_conversation("홍길동")
        self.assertEqual(by_number, by_name)
        self.assertIn("홍길동: 내일 3시 회의 가능하세요?", by_name)
        self.assertIn("나: 네 가능합니다", by_name)
        self.assertIn("사진\n사진 보내요 [사진 첨부 part_id=1001]", by_name)  # mojibake subject restored
        self.assertIn("RCS 메시지 테스트", by_name)

    def test_read_conversation_respects_days_and_limit(self):
        self.assertNotIn("오래된 문자", pl.read_conversation("김철수", days=7))
        self.assertIn("오래된 문자", pl.read_conversation("김철수"))
        self.assertIn("최근 1개", pl.read_conversation("홍길동", limit=1))

    def test_ambiguous_or_unknown_target_is_refused(self):
        with self.assertRaisesRegex(pl.PhoneLinkError, "여러 개"):
            pl.read_conversation("김철")
        with self.assertRaisesRegex(pl.PhoneLinkError, "찾지 못했습니다"):
            pl.read_conversation("없는사람")

    def test_recent_messages_window_and_sent_filter(self):
        text = pl.recent_messages(days=1)
        self.assertIn("## 홍길동", text)
        self.assertNotIn("택배 도착했습니다", text)
        self.assertNotIn("네 가능합니다", pl.recent_messages(days=1, include_sent=False))

    def test_search_messages(self):
        text = pl.search_messages("택배")
        self.assertIn("검색 결과 1개", text)
        self.assertIn("(김철수)", text)
        self.assertIn("없습니다", pl.search_messages("존재하지않는단어"))
        with self.assertRaises(pl.PhoneLinkError):
            pl.search_messages("   ")

    def test_list_notifications_skips_broken_rows(self):
        text = pl.list_notifications()
        self.assertIn("휴대폰 알림 1개", text)
        self.assertIn("테스트앱: 알림 제목 / 알림 본문", text)

    def test_get_attachment_returns_only_images(self):
        content = pl.get_attachment(1001)
        self.assertEqual(content[1]["type"], "image")
        self.assertEqual(base64.b64decode(content[1]["data"]), b"\xff\xd8fake-jpeg")
        with self.assertRaises(pl.PhoneLinkError):
            pl.get_attachment(1000)


class PhotoTests(FakeDataTestCase):
    def test_list_photos_and_day_filter(self):
        self.assertIn("사진 2장", pl.list_photos())
        recent = pl.list_photos(days=7)
        self.assertIn("IMG_0001.jpg", recent)
        self.assertNotIn("IMG_0002.jpg", recent)
        self.assertIn("미리보기", recent)

    def test_list_photos_date_range(self):
        day = (NOW - datetime.timedelta(days=40)).astimezone().strftime("%Y-%m-%d")
        text = pl.list_photos(date_from=day, date_to=day)
        self.assertIn("IMG_0002.jpg", text)
        self.assertNotIn("IMG_0001.jpg", text)

    def test_photo_summary(self):
        text = pl.photo_summary(group_by="month")
        self.assertIn("촬영 월별 사진 2장", text)

    def test_get_photo_with_and_without_local_image(self):
        content = pl.get_photo(1)
        self.assertEqual(content[1]["mimeType"], "image/jpeg")
        self.assertEqual(base64.b64decode(content[1]["data"]), b"thumb-bytes")
        content = pl.get_photo(2)
        self.assertEqual(len(content), 1)
        self.assertIn("fetch_photo", content[0]["text"])
        with self.assertRaises(pl.PhoneLinkError):
            pl.get_photo(999)

    def test_export_photos_writes_files_and_csv(self):
        with tempfile.TemporaryDirectory() as out:
            text = pl.export_photos(folder=out, group_by="none")
            self.assertIn("미리보기 1장", text)
            self.assertTrue(os.path.isfile(os.path.join(out, "IMG_0001_미리보기.jpg")))
            with open(os.path.join(out, "사진목록.csv"), encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            self.assertEqual(len(rows), 3)  # header + 2 photos
            self.assertEqual(rows[0][0], "id")


class SafetyTests(FakeDataTestCase):
    def test_delete_photo_requires_explicit_confirm(self):
        for confirm in (False, None, "true", 1):
            with self.assertRaisesRegex(pl.PhoneLinkError, "confirm=true"):
                pl.delete_photo(1, confirm=confirm)

    def test_delete_photo_tool_call_without_confirm_is_refused(self):
        reply = pl._handle({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                            "params": {"name": "delete_photo", "arguments": {"photo_id": 1, "confirm": "yes"}}})
        self.assertTrue(reply["result"]["isError"])

    def test_send_message_rejects_empty_text_before_any_ui_action(self):
        with self.assertRaises(pl.PhoneLinkError):
            pl.send_message("01011112222", "   ")

    def test_recipient_must_be_a_number_or_single_number_contact(self):
        self.assertEqual(pl._recipient_number("+82 10-1111-2222"), "01011112222")
        self.assertEqual(pl._recipient_number("홍길동"), "01011112222")
        with self.assertRaisesRegex(pl.PhoneLinkError, "이름이 없습니다"):
            pl._recipient_number("모르는사람")


if __name__ == "__main__":
    unittest.main()
