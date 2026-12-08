import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from backend.app.services.mixed_chat_delivery import message_parts, trial_enabled, send_mixed_reply, MixedDeliveryStopped
from backend.app.services.kick_chat_service import KickChatRejected

URL = 'https://example.test/shop/a'
URL2 = 'https://example.test/help'
ACK = {'data': {'is_sent': True}}

class PartsTests(unittest.TestCase):
    def test_plain_and_url_unchanged(self):
        for s in ('Hello world', URL, '  '+URL+'  '):
            self.assertEqual(message_parts(s), [s])
    def test_text_and_url(self):
        self.assertEqual(message_parts('Shop: '+URL), ['Shop:', URL])
    def test_order_and_multiple(self):
        self.assertEqual(message_parts('Shop: '+URL+' Help: '+URL2), ['Shop:',URL,'Help:',URL2])
    def test_ambiguous_and_excess_not_split(self):
        for s in ('Click '+URL+'.', 'Click https://user:pass@example.test/a', 'A '+URL+' B '+URL2+' C', 'A '+URL+' http://example.test', 'x'*501+' '+URL):
            self.assertEqual(message_parts(s), [s])
    def test_trial_scope(self):
        a=SimpleNamespace(slug='development');b=SimpleNamespace(slug='other');d=SimpleNamespace(APP_ENV='development');p=SimpleNamespace(APP_ENV='production')
        with patch.dict(os.environ,{'KCMS_DEV_SPLIT_CHAT_LINKS':'0'}): self.assertFalse(trial_enabled(a,d))
        with patch.dict(os.environ,{'KCMS_DEV_SPLIT_CHAT_LINKS':'1'}):
            self.assertTrue(trial_enabled(a,d));self.assertFalse(trial_enabled(b,d));self.assertFalse(trial_enabled(a,p))

class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_one_original(self):
        s=AsyncMock(return_value=ACK);msg='Shop: '+URL
        self.assertEqual(await send_mixed_reply(s,None,10,msg),ACK);s.assert_awaited_once_with(None,10,msg)
    async def test_enabled_plain_and_url_preserve(self):
        for msg in ('Hello',URL):
            s=AsyncMock(return_value=ACK);await send_mixed_reply(s,None,10,msg,True);s.assert_awaited_once_with(None,10,msg)
    async def test_success_paced_and_ordered(self):
        s=AsyncMock(return_value=ACK)
        with patch('backend.app.services.mixed_chat_delivery.asyncio.sleep',new_callable=AsyncMock) as pause:
            await send_mixed_reply(s,None,10,'Shop: '+URL,True)
        self.assertEqual([c.args[2] for c in s.await_args_list],['Shop:',URL]);pause.assert_awaited_once_with(1.0)
    async def test_unknown_or_rejected_first_stops(self):
        for reply in (None,{}, {'data':{'is_sent':False}},KickChatRejected(400),KickChatRejected(429),TimeoutError()):
            s=AsyncMock(side_effect=[reply,ACK]);
            with self.assertRaises(MixedDeliveryStopped):await send_mixed_reply(s,None,10,'Shop: '+URL,True)
            self.assertEqual(s.await_count,1)
    async def test_partial_failure_never_replays_or_continues(self):
        for reply in (KickChatRejected(400),KickChatRejected(429),TimeoutError(),None):
            s=AsyncMock(side_effect=[ACK,reply,ACK]);
            with patch('backend.app.services.mixed_chat_delivery.asyncio.sleep',new_callable=AsyncMock):
                with self.assertRaises(MixedDeliveryStopped):await send_mixed_reply(s,None,10,'Shop: '+URL+' '+URL2,True)
            self.assertEqual(s.await_count,2)
    async def test_single_failure_preserves_contract(self):
        s=AsyncMock(side_effect=KickChatRejected(429))
        with self.assertRaises(KickChatRejected):await send_mixed_reply(s,None,10,'Hello',True)
        self.assertEqual(s.await_count,1)
