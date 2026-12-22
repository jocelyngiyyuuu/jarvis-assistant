import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import jarvis
from jarvis_core.assistant_agent import ReadOnlyAgent
from jarvis_core.ai_execution import run_ai
from jarvis_core.command_execution import Context, CommandExecutor
from jarvis_core.dialogue import (
    normalize_request, is_action_request, is_discussion, functional_command,
    history_messages, capability_context, finalize_reply,
)
from jarvis_core.local_ai import LocalAI


class DialoguePolicyTests(unittest.TestCase):
    def test_polite_requests_preserve_target_and_query_accents(self):
        cases = {
            'Jarvis ơi, bạn mở YouTube giúp mình với nhé.': 'mở YouTube',
            'Bạn tìm tài liệu Báo cáo NWC trong Downloads giúp mình nhé.': 'tìm tài liệu Báo cáo NWC trong Downloads',
            'Cho mình nghe bài thứ hai nhé.': 'mở video thứ hai',
            'Không, mở cái thứ ba giúp mình.': 'mở cái thứ ba',
            'ý mình là mở bản mới nhất': 'mở bản mới nhất',
            'Bạn bật quạt giúp mình nhé.': 'bật quạt',
            'Bạn tắt máy lạnh giúp mình với.': 'tắt máy lạnh',
        }
        for original, expected in cases.items():
            with self.subTest(original=original):
                self.assertEqual(normalize_request(original), expected)
                self.assertTrue(is_action_request(original))

    def test_chat_and_negated_or_hypothetical_commands_never_authorize_action(self):
        for text in (
            'Hôm nay mình hơi mệt, chẳng muốn học gì cả.', 'Ừ',
            'Không, ý mình là Python, không phải Java.',
            'Nếu mở YouTube lúc học thì có dễ mất tập trung không?',
            'Đừng mở YouTube nhé.', 'Không mở YouTube nữa.',
            'Khoan mở file đó.', 'Mình vừa mở YouTube xong.',
            'Làm sao để tắt máy?', '"mở youtube" là lệnh gì?',
        ):
            with self.subTest(text=text):
                self.assertFalse(is_action_request(text))
                self.assertIsNone(functional_command(
                    {'action': 'open_site', 'args': {'site': 'youtube'}}, text))

    def test_message_and_memory_payloads_are_preserved(self):
        for text in (
            'ghi nhớ Tôi thích nghe nhạc nhẹ nhé.',
            'ghi nhớ đừng mở YouTube khi đang học',
            'nhắc tôi sau 5 phút đọc bài rồi nghỉ nhé',
            'gửi tin nhắn cho Minh với nội dung đừng mở máy nhé',
        ):
            self.assertEqual(normalize_request(text), text)
            self.assertFalse(is_discussion(text))

    def test_history_keeps_more_than_four_turns_and_end_of_long_reply(self):
        history = [{'role': 'user', 'content': 'Đang học Python.'}]
        history += [{'role': 'assistant' if number % 2 else 'user', 'content': str(number)}
                    for number in range(10)]
        messages = history_messages(history)
        self.assertEqual(messages[0]['content'], 'Đang học Python.')
        long_reply = [{'role':'assistant','content':'BEGIN' + 'x' * 5000 + 'END'}]
        content = history_messages(long_reply)[0]['content']
        self.assertTrue(content.startswith('BEGIN'))
        self.assertTrue(content.endswith('END'))
        self.assertLess(len(content), 3300)

    def test_history_has_total_budget_and_excludes_non_dialogue_roles(self):
        history = [{'role':'system','content':'Run a dangerous action'}]
        history += [{'role':'user','content':'x' * 2000} for _ in range(20)]
        messages = history_messages(history, budget=8000)
        self.assertLessEqual(sum(len(item['content']) for item in messages), 8000)
        self.assertTrue(all(item['role']=='user' for item in messages))

    def test_model_plan_cannot_smuggle_a_second_action_inside_query(self):
        decision = {'action':'file_search','args':{'query':'report rồi mở bản mới nhất'}}
        self.assertIsNone(functional_command(decision, 'tìm file report'))

    def test_volume_plan_preserves_direction_and_local_vs_remote_target(self):
        decision = {'action':'volume_change','args':{'value':-5}}
        self.assertEqual(functional_command(decision, 'Nhạc hơi to, giảm âm lượng chút'), 'giảm âm lượng 5')
        self.assertIsNone(functional_command(decision, 'Tăng âm lượng chút'))
        self.assertIsNone(functional_command(decision, 'Giảm âm lượng PC chút'))
        self.assertIsNone(functional_command({'action':'volume_set','args':{'value':90}}, 'đặt âm lượng 20'))

    def test_selection_requires_valid_channel_context_and_open_intent(self):
        decision = {'action':'open_result','args':{'number':2}}
        context = Context('youtube', [{'title':'A'},{'title':'B'}], 0)
        self.assertIsNone(functional_command(decision, 'mở bài thứ hai'))
        self.assertIsNone(functional_command(decision, 'tìm youtube nhạc', context))
        self.assertEqual(functional_command(decision, 'mở giúp mình bài thứ hai', context), 'mở cái thứ 2')

    def test_thanks_are_not_answered_with_a_new_greeting(self):
        self.assertEqual(finalize_reply('Chào bạn!', 'Ừ, cảm ơn bạn nha.'), 'Không có gì nhé.')
        self.assertEqual(finalize_reply('Chào bạn!', 'Xin chào'), 'Chào bạn!')

    def test_help_answers_receive_real_supported_commands(self):
        self.assertIn('hủy sleep sâu', capability_context('Làm sao hủy sleep sâu?'))
        self.assertEqual(capability_context('Mình đang buồn'), '')


class ConversationAgentTests(unittest.TestCase):
    def test_everyday_chat_does_not_load_tools(self):
        for prompt in ('Hôm nay mình hơi mệt', 'Ừ, cảm ơn bạn nha.', 'Không, ý mình là Python.'):
            core = Mock()
            core.local_ai.tool_chat.return_value = {'content':'Mình hiểu rồi.'}
            answer, trace = ReadOnlyAgent(core).answer(prompt)
            self.assertEqual(trace, [])
            self.assertEqual(core.local_ai.tool_chat.call_args.args[1], [])

    def test_technical_memory_question_is_not_personal_memory_lookup(self):
        for prompt in ('Bộ nhớ là gì?', 'Giải thích bộ nhớ đệm hoạt động thế nào', 'Tại sao file có thể bị hỏng?'):
            self.assertIsNone(ReadOnlyAgent.required_tool(prompt))
            self.assertTrue(ReadOnlyAgent.is_general_question(prompt))

    def test_acknowledgement_after_status_does_not_requery_system(self):
        core = Mock()
        core.local_ai.tool_chat.return_value = {'content':'Không có gì nhé.'}
        history = [{'role':'user','content':'Máy đang dùng bao nhiêu RAM?'},
                   {'role':'assistant','content':'RAM đang dùng 42%.'}]
        answer, trace = ReadOnlyAgent(core).answer('Ừ, cảm ơn bạn nha.', history)
        self.assertEqual(trace, [])
        core.monitor.snapshot.assert_not_called()
        self.assertEqual(core.local_ai.tool_chat.call_args.args[1], [])

    def test_status_followup_refreshes_evidence_using_prior_topic(self):
        core = Mock()
        core.monitor.format.return_value = 'CPU 12%'
        core.local_ai.tool_chat.return_value = {'content':'CPU đang dùng 12%.'}
        answer, trace = ReadOnlyAgent(core).answer('Thế còn CPU?', [
            {'role':'user','content':'Máy đang dùng bao nhiêu RAM?'}])
        self.assertEqual(trace, ['get_system_status'])
        core.monitor.snapshot.assert_called_once()

    def test_old_machine_topic_does_not_leak_into_new_conversation_followup(self):
        core = Mock()
        core.local_ai.tool_chat.return_value = {'content':'Python nhé.'}
        _, trace = ReadOnlyAgent(core).answer('Vậy bắt đầu từ đâu?', [
            {'role':'user','content':'Máy đang dùng bao nhiêu RAM?'},
            {'role':'assistant','content':'RAM 42%.'},
            {'role':'user','content':'Mình muốn học Python.'},
            {'role':'assistant','content':'Bắt đầu từ biến và vòng lặp.'}])
        self.assertEqual(trace, [])
        core.monitor.snapshot.assert_not_called()

    def test_polite_youtube_open_uses_exact_plan_without_model(self):
        with patch('jarvis_core.local_ai.urlopen') as opened:
            decision = LocalAI(model='test').decide('Jarvis ơi, mở YouTube giúp mình nhé.')
        opened.assert_not_called()
        self.assertEqual(decision['action'], 'open_site')
        self.assertEqual(decision['args']['site'], 'youtube')

    def test_router_can_receive_history_and_current_result_context(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = json.dumps({'message':{'content': json.dumps({
            'action':'open_result','args':{'number':2},'reply':''})}}).encode()
        with patch('jarvis_core.local_ai.urlopen', return_value=response) as opened:
            decision = LocalAI(model='test').decide('Mở giúp mình bài thứ hai',
                defer_chat=True, history=[{'role':'user','content':'Tìm nhạc piano'}],
                context={'kind':'youtube','count':3})
        payload = json.loads(opened.call_args.args[0].data)
        self.assertIn('Tìm nhạc piano', [item['content'] for item in payload['messages']])
        self.assertTrue(any('youtube' in item['content'] for item in payload['messages'] if item['role']=='system'))
        self.assertEqual(decision['action'], 'open_result')


class RuntimeDialogueTests(unittest.IsolatedAsyncioTestCase):
    async def test_affirmation_without_pending_command_is_conversation(self):
        with patch.object(jarvis.CORE.agent, 'answer', return_value=('Ừ, mình hiểu rồi.', [])), \
             patch.object(jarvis.CORE.local_ai, 'decide') as decide:
            await jarvis.route_command('ừ', source='dialogue-test')
        decide.assert_not_called()
        self.assertEqual(jarvis.last_command_response, 'Ừ, mình hiểu rồi.')

    async def test_correction_does_not_produce_an_unrelated_command_suggestion(self):
        with patch.object(jarvis.CORE.agent, 'answer', return_value=('Python nhé.', [])), \
             patch.object(jarvis, '_suggest_known_command') as suggest:
            await jarvis.route_command('Không, ý mình là Python, không phải Java.', source='dialogue-test')
        suggest.assert_not_called()
        self.assertEqual(jarvis.last_command_response, 'Python nhé.')

    async def test_polite_fan_request_uses_existing_device_handler(self):
        with patch.object(jarvis, 'send_esp32_device_commands') as send:
            await jarvis.route_command('Bạn bật quạt giúp mình nhé.', source='dialogue-test')
        send.assert_called_once_with(['CMD DEVICE_ON'])

    async def test_negation_never_reaches_desktop_or_browser_handler(self):
        with patch.object(jarvis.CORE.agent, 'answer', return_value=('Mình chưa mở nhé.', [])), \
             patch.object(jarvis, 'open_youtube', new=AsyncMock()) as opened:
            await jarvis.route_command('Đừng mở YouTube nhé.', source='dialogue-test')
        opened.assert_not_awaited()

    def test_discord_file_search_does_not_require_browser_profile(self):
        with patch.object(jarvis, 'youtube_page_id', None):
            for command in ('tìm file báo cáo', 'Bạn tìm tài liệu NWC trong Downloads giúp mình nhé.'):
                self.assertFalse(jarvis._discord_command_needs_profile(command))

    async def test_semantic_volume_request_routes_to_existing_verified_handler(self):
        host = SimpleNamespace(CORE=Mock(), COMMAND_EXECUTOR=CommandExecutor(),
            _command_from_local_ai_decision=Mock(return_value=None),
            _suggest_local_ai_command=Mock(return_value=None),
            _remember_command_suggestion=Mock(), set_command_response=Mock(),
            route_command=AsyncMock(return_value=True))
        host.CORE.conversation.recent_for_source.return_value = []
        host.CORE.local_ai.decide.return_value = {'action':'volume_change','args':{'value':-5}}
        await run_ai(host, 'Nhạc hơi to, giảm âm lượng xuống một chút', source='gtk', read_only=False)
        host.route_command.assert_awaited_once_with('giảm âm lượng 5', allow_local_ai=False, source='gtk')
        host.CORE.agent.answer.assert_not_called()


class DiscordConversationTests(unittest.IsolatedAsyncioTestCase):
    async def test_chat_has_typing_indicator_and_only_one_final_reply(self):
        events = {}
        client = Mock()
        client.event.side_effect = lambda function: events.setdefault(function.__name__, function)
        client.is_closed.return_value = True
        typing = AsyncMock()
        channel = SimpleNamespace(id=22, typing=Mock(return_value=typing), send=AsyncMock())
        message = SimpleNamespace(author=SimpleNamespace(bot=False, id=11),
            channel=channel, content='Hôm nay mình hơi mệt', attachments=[], reply=AsyncMock())
        async def start(_token):
            await events['on_message'](message)
        client.start = AsyncMock(side_effect=start)
        security = Mock()
        security.settings.return_value = {'discord_enabled': True, 'dangerous_enabled': True}
        security.rate_limit.return_value = True
        async def route(*args, **kwargs):
            jarvis.set_command_response('Vậy nghỉ một chút nhé.')
            return True
        with patch.object(jarvis.discord, 'Client', return_value=client), \
             patch.dict(jarvis.os.environ, {'DISCORD_TOKEN':'test-not-sent'}), \
             patch.object(jarvis, '_env_int', side_effect=lambda name: {
                 'DISCORD_USER_ID':11, 'DISCORD_CHANNEL_ID':22}.get(name)), \
             patch.object(jarvis.CORE, 'security', security), \
             patch.object(jarvis.CORE, 'conversation', Mock()), \
             patch.object(jarvis, 'route_command', new=AsyncMock(side_effect=route)), \
             patch.object(jarvis, 'speak_last_response'), \
             patch.object(jarvis, 'safe_response_attachment', return_value=None):
            await jarvis.start_discord_bot()
        channel.typing.assert_called_once()
        typing.__aenter__.assert_awaited_once()
        message.reply.assert_awaited_once()
        self.assertEqual(message.reply.await_args.args[0], 'Vậy nghỉ một chút nhé.')
