import unittest

from tools.avrora_momentum_shadow import SYMBOLS, canonical, decide, signature


class MomentumShadowGateTests(unittest.TestCase):
    def payload(self, qualified):
        def scores(winning):
            return {'signals':40,'symbols':sorted(SYMBOLS),
                    'net_usdt':{cost:{'6':8 if winning else -1,'9':1,'13':2}
                                for cost in ('25','40')}}
        return {'schema':'AVRORA_MOMENTUM_INPUT_V1','source_event_sha256':'a'*64,'source_seq':16,
                'study':{'schema':'AVRORA_MOMENTUM_HISTORICAL_EXIT_COMPARISON_V1',
                         'real':'OFF','holdout':'SEALED','screen_pass':qualified,
                         'chosen_on_development_m15':6,
                         'metrics':{'development':scores(True),'validation':scores(qualified)}}}

    def test_failed_validation_never_produces_hold(self):
        body = self.payload(False)
        result = decide(canonical(dict(body,hmac_sha256=signature(b'a'*32, body))),b'a'*32)
        self.assertEqual(result['decision'], 'REJECT')
        self.assertIsNone(result['hold_m15'])

    def test_accepts_only_after_both_intervals_pass(self):
        body = self.payload(True)
        result = decide(canonical(dict(body,hmac_sha256=signature(b'a'*32, body))),b'a'*32)
        self.assertEqual(result['decision'], 'ACCEPT_SHADOW')
        self.assertEqual(result['hold_m15'], 6)
        self.assertEqual(result['real'], 'OFF')

    def test_rejects_a_forged_input(self):
        with self.assertRaisesRegex(ValueError, 'AUTHENTICATION_FAILED'):
            decide(canonical(dict(self.payload(True),hmac_sha256='fake')),b'a'*32)
