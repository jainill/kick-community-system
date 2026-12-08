import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from backend.app.services.shop_chat_reply import compose_shop_reply, send_shop_reply, FALLBACK
from backend.app.services.kick_chat_service import KickChatRejected
from backend.app.services.builtin_chat_commands import validate_template, pack_builtin, default_config

URL='https://public.example.test/shop/development'

class ShopURLTests(unittest.TestCase):
    def compose(self, response='', origin='https://public.example.test'):
        with patch('backend.app.services.shop_chat_reply.get_shop_items',return_value=[]):
            return compose_shop_reply(None,SimpleNamespace(id=1,slug='development'),SimpleNamespace(COMMUNITY_REGISTRATION_ORIGIN=origin),{'name':'!shop','response':response},'viewer','')
    def test_default_exact_url(self):
        self.assertEqual(self.compose(),(URL,URL))
    def test_explicit_variable_exact_url(self):
        self.assertEqual(self.compose('{shop_url}'),(URL,URL))
    def test_custom_template_preserved(self):
        self.assertEqual(self.compose('Shop: {shop_url}'),('Shop: '+URL,URL))
    def test_missing_origin_preserves_listing(self):
        self.assertEqual(self.compose('{shop_url}',None),('The community shop is currently empty.',None))
    def test_variable_scoped_to_shop(self):
        validate_template('shop','{shop_url}')
        with self.assertRaises(ValueError):validate_template('points','{shop_url}')
        self.assertIn('shop_url',pack_builtin(dict(default_config('shop'),key='shop'),'owner')['variables'])

class ShopHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def test_400_one_plain_fallback(self):
        sender=AsyncMock(side_effect=[KickChatRejected(400),{'data':{'is_sent':True}}])
        await send_shop_reply(sender,None,1,10,URL,URL)
        self.assertEqual(sender.await_count,2)
        self.assertEqual(sender.await_args.kwargs['message'],FALLBACK)
    async def test_fallback_rejected_no_retry(self):
        sender=AsyncMock(side_effect=[KickChatRejected(400),KickChatRejected(400)])
        self.assertIsNone(await send_shop_reply(sender,None,1,10,URL,URL))
        self.assertEqual(sender.await_count,2)
    async def test_other_errors_never_retry(self):
        for exc in (KickChatRejected(429),KickChatRejected(500),TimeoutError(),RuntimeError('other')):
            sender=AsyncMock(side_effect=exc)
            with self.assertRaises(type(exc)):await send_shop_reply(sender,None,1,10,URL,URL)
            self.assertEqual(sender.await_count,1)
    async def test_400_without_url_never_retry(self):
        sender=AsyncMock(side_effect=KickChatRejected(400))
        with self.assertRaises(KickChatRejected):await send_shop_reply(sender,None,1,10,'plain',None)
        self.assertEqual(sender.await_count,1)
