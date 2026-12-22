import asyncio
from datetime import datetime, date, timezone
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import jarvis
from jarvis_core.gmail_digest import (
    GmailDigestStore, TZ, window_for, split_messages, send_due_digest,
)
from jarvis_core.gmail_digest_reader import search_query, CDP


def clock(hour, minute=0, day=20):
    return datetime(2026, 11, day, hour, minute, tzinfo=TZ)


class DigestStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = GmailDigestStore(Path(self.temp.name) / 'digest.sqlite3')

    def test_runs_at_22_vietnam_time_and_can_catch_up_next_morning(self):
        self.store.enable(clock(20))
        self.assertIsNone(self.store.due_day(clock(21, 59)))
        self.assertEqual(self.store.due_day(clock(22)), date(2026, 11, 20))
        self.assertEqual(self.store.due_day(clock(7, day=21)), date(2026, 11, 20))
        self.assertEqual(self.store.due_day(datetime(2026, 11, 20, 15, tzinfo=timezone.utc)), date(2026,11,20))

    def test_enabling_after_22_starts_at_next_22_without_immediate_send(self):
        self.store.enable(clock(23))
        self.assertIsNone(self.store.due_day(clock(23)))
        self.assertEqual(self.store.due_day(clock(22, day=21)), date(2026, 11, 21))

    def test_enabled_schedule_survives_restart_and_repeated_enable(self):
        self.store.enable(clock(20))
        self.store.enable(clock(23))
        reopened = GmailDigestStore(self.store.path)
        self.assertEqual(reopened.settings()['start_day'], '2026-11-20')
        self.assertEqual(reopened.due_day(clock(22)), date(2026,11,20))
        reopened.disable()
        self.assertIsNone(reopened.due_day(clock(23)))

    def test_24_hour_windows_are_contiguous_and_timezone_correct(self):
        start, end = window_for(date(2026,11,20))
        next_start, _ = window_for(date(2026,11,21))
        self.assertEqual(end, next_start)
        self.assertEqual((end-start).total_seconds(), 86400)
        self.assertEqual(start.hour, 22)
        query = search_query(start,end)
        self.assertIn(f'after:{int(start.timestamp())}', query)
        self.assertIn('-in:spam -in:trash -from:me', query)

    def test_split_keeps_all_content_and_respects_discord_size(self):
        text = ('Thư mới về lịch học\n' * 400).strip()
        chunks = split_messages(text)
        self.assertTrue(all(0 < len(chunk) <= 1850 for chunk in chunks))
        self.assertEqual(''.join(''.join(chunks).split()), ''.join(text.split()))


class DigestDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = GmailDigestStore(Path(self.temp.name) / 'digest.sqlite3')
        self.store.enable(clock(20))
        self.channel = SimpleNamespace(id=123, send=AsyncMock())
        self.host = SimpleNamespace(
            CORE=SimpleNamespace(gmail_digest=self.store, local_ai=Mock(), conversation=Mock()),
            configured_gmail_account=lambda:'user@example.com',
            get_discord_notification_channel=AsyncMock(return_value=self.channel),
            discord_command_lock=asyncio.Lock(),
            redact_sensitive=lambda text:text,
            format_gmail_preview_summary=lambda rows,limit=10:'Fallback summary',
            speak=Mock(), speak_last_response=Mock(), set_command_response=Mock(),
            mark_gmail_messages_read=AsyncMock(),
        )
        self.host.CORE.local_ai.summarize_gmail.return_value = 'Lịch học thay đổi. Việc cần làm: kiểm tra lịch.'
        self.rows = [
            {'id':'1','subject':'Đã đọc','unread':False},
            {'id':'2','subject':'Chưa đọc','unread':True},
        ]
        self.reader = self.enterContext(patch('jarvis_core.gmail_digest_reader.read_day',
            new=AsyncMock(return_value={'ok':True,'messages':self.rows,'truncated':False})))

    async def test_sends_read_and_unread_digest_to_discord_without_speech_or_mark_read(self):
        result = await send_due_digest(self.host, now=clock(22))
        self.assertEqual(result['status'], 'sent')
        self.host.CORE.local_ai.summarize_gmail.assert_called_once_with(self.rows, folder="kết quả tìm kiếm 24 giờ")
        self.assertIn('22:00 19/11 → 22:00 20/11', self.channel.send.await_args_list[0].args[0])
        self.host.speak.assert_not_called()
        self.host.speak_last_response.assert_not_called()
        self.host.set_command_response.assert_not_called()
        self.host.mark_gmail_messages_read.assert_not_awaited()
        self.host.CORE.conversation.add.assert_not_called()

    async def test_completed_digest_is_not_sent_twice_even_after_store_reopens(self):
        await send_due_digest(self.host, now=clock(22))
        count = self.channel.send.await_count
        self.host.CORE.gmail_digest = GmailDigestStore(self.store.path)
        self.assertEqual((await send_due_digest(self.host, now=clock(23)))['status'], 'already_sent')
        self.assertEqual(self.channel.send.await_count, count)
        self.reader.assert_awaited_once()

    async def test_before_due_or_without_discord_does_not_open_browser(self):
        self.assertEqual((await send_due_digest(self.host, now=clock(21)))['status'], 'not_due')
        self.host.get_discord_notification_channel.return_value = None
        self.assertEqual((await send_due_digest(self.host, now=clock(22)))['status'], 'no_channel')
        self.reader.assert_not_awaited()

    async def test_delivery_retries_only_unsent_chunks(self):
        account = hashlib.sha256(b'user@example.com').hexdigest()
        self.store.prepare(account, date(2026,11,20), ['First chunk','Second chunk'])
        self.channel.send.side_effect = [None, RuntimeError('offline')]
        with self.assertRaises(RuntimeError):
            await send_due_digest(self.host, now=clock(22))
        self.channel.send.reset_mock()
        self.channel.send.side_effect = None
        result = await send_due_digest(self.host, now=clock(23))
        self.assertEqual(result['status'], 'sent')
        self.channel.send.assert_awaited_once_with('Second chunk')
        self.reader.assert_not_awaited()

    async def test_unavailable_mail_does_not_send_false_empty_report(self):
        self.reader.return_value = {'ok':False,'reason':'login','messages':[]}
        result = await send_due_digest(self.host, now=clock(22))
        self.assertEqual(result['status'], 'login')
        self.channel.send.assert_not_awaited()

    async def test_actual_empty_window_is_reported(self):
        self.reader.return_value = {'ok':True,'messages':[],'truncated':False}
        await send_due_digest(self.host, now=clock(22))
        self.assertIn('Không có thư nhận được', self.channel.send.await_args.args[0])
        self.host.CORE.local_ai.summarize_gmail.assert_not_called()

    async def test_model_failure_uses_previews_instead_of_losing_digest(self):
        self.host.CORE.local_ai.summarize_gmail.side_effect = RuntimeError('unavailable')
        await send_due_digest(self.host, now=clock(22))
        self.assertIn('Fallback summary', self.channel.send.await_args.args[0])

    async def test_digest_status_command_is_silent(self):
        with patch.object(jarvis.CORE, 'gmail_digest', self.store), patch.object(jarvis, 'speak') as speak:
            await jarvis.route_command('lịch tổng kết gmail', source='test', allow_local_ai=False)
            jarvis.speak_last_response()
        speak.assert_not_called()
        self.assertIn('22:00', jarvis.last_command_response)


class CDPTests(unittest.IsolatedAsyncioTestCase):
    async def test_protocol_ignores_events_until_the_matching_reply(self):
        socket = SimpleNamespace(send_json=AsyncMock(), receive_json=AsyncMock(side_effect=[
            {'method':'Page.loaded'}, {'id':1,'result':{'targetId':'owned'}}]))
        result = await CDP(socket).call('Target.createTarget', {'url':'about:blank','background':True})
        self.assertEqual(result, {'targetId':'owned'})
        self.assertTrue(socket.send_json.await_args.args[0]['params']['background'])


class DigestReaderTests(unittest.IsolatedAsyncioTestCase):
    class Context:
        def __init__(self, value): self.value = value
        async def __aenter__(self): return self.value
        async def __aexit__(self, *_args): return False

    async def run_reader(self, page_data, next_pages, *, max_rows=500):
        import aiohttp
        from jarvis_core.gmail_digest_reader import read_day
        self.commands = []
        states = iter(page_data)
        next_flags = iter(next_pages)
        last = page_data[-1]
        host = SimpleNamespace(
            configured_gmail_account=lambda:'user@example.com',
            configured_gmail_url=lambda:'https://mail.google.com/mail/u/?authuser=user%40example.com',
            ensure_jarvis_chrome=Mock(return_value=True),
            _jarvis_debug_port_owner_pid=lambda:123,
            _process_has_jarvis_chrome_args=lambda pid:pid==123,
            JARVIS_CHROME_DEBUG_URL='http://127.0.0.1:9223',
            JARVIS_CHROME_DEBUG_PORT=9223,
            GMAIL_INBOX_SCRIPT='() => ({ok:true,messages:[]})',
            mcp_page_topology_changed=False,
        )
        response = SimpleNamespace(json=AsyncMock(return_value={
            'webSocketDebuggerUrl':'ws://127.0.0.1:9223/devtools/browser/test'}))
        http = SimpleNamespace(get=Mock(return_value=self.Context(response)),
                               ws_connect=Mock(return_value=self.Context(object())))
        async def call(_self, method, params=None, session=None):
            nonlocal last
            self.commands.append((method, params, session))
            if method=='Target.createTarget': return {'targetId':'digest-only'}
            if method=='Target.attachToTarget': return {'sessionId':'attached'}
            if method=='Runtime.evaluate':
                if 'next.click()' in params['expression']:
                    return {'result':{'value':next(next_flags)}}
                last = next(states, last)
                return {'result':{'value':last}}
            return {}
        with patch.object(aiohttp, 'ClientSession', return_value=self.Context(http)), \
             patch.object(CDP, 'call', new=call), \
             patch('jarvis_core.gmail_digest_reader.asyncio.sleep', new=AsyncMock()):
            result = await read_day(host, *window_for(date(2026,11,20)), max_rows=max_rows)
        return result

    def state(self, rows, **extra):
        return {'ok':True,'accountOk':True,'searchOk':True,'messages':rows, **extra}

    async def test_reader_paginates_deduplicates_and_only_closes_its_own_background_target(self):
        result = await self.run_reader([
            self.state([{'id':'a','unread':False}]),
            self.state([{'id':'a','unread':False},{'id':'b','unread':True}]),
        ], [True,False])
        self.assertTrue(result['ok'])
        self.assertEqual([row['id'] for row in result['messages']], ['a','b'])
        created = [params for method,params,_ in self.commands if method=='Target.createTarget']
        closed = [params for method,params,_ in self.commands if method=='Target.closeTarget']
        self.assertEqual(created, [{'url':'about:blank','background':True}])
        self.assertEqual(closed, [{'targetId':'digest-only'}])
        self.assertFalse(result['truncated'])

    async def test_reader_does_not_report_zero_mail_before_account_and_search_are_verified(self):
        result = await self.run_reader([self.state([], accountOk=False)], [])
        self.assertFalse(result['ok'])
        self.assertEqual(result['reason'], 'search_not_ready')
        self.assertEqual(self.commands[-1][0], 'Target.closeTarget')

    async def test_reader_reports_real_empty_search_and_truncation_explicitly(self):
        result = await self.run_reader([self.state([], empty=True)], [])
        self.assertTrue(result['ok'])
        self.assertEqual(result['messages'], [])
        result = await self.run_reader([self.state([{'id':'a'},{'id':'b'}])], [False], max_rows=1)
        self.assertEqual(len(result['messages']), 1)
        self.assertTrue(result['truncated'])
