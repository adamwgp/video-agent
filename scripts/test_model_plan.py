"""Offline comparisons of shot intent, input modes and the exact one-still trial."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from model_plan import plan


class Options(unittest.TestCase):
    def setUp(self):
        self.doc = dict(shot='R4', version='t1', target='look up, hesitate, then give',
                        route=dict(id='R4', precise_action=False, continuity=False, reuse=False,
                                   variable=True, budget_ok=True),
                        model_plan=dict(goal='performance', seconds=5, resolution='720p',
                                        ratio='16:9', audio='silent', inputs=[dict(role='first',ratio='16:9')]))

    def evaluate(self, **kw):
        self.doc['model_plan'].update(kw)
        r = plan(self.doc)
        self.assertFalse(any(r[k] for k in ('dispatch','batch','final_approval')))
        self.assertEqual(r['account'], 'unverified')
        return r

    def test_ordinary_shot(self):
        r = self.evaluate()
        self.assertEqual((r['state'],r['candidate'],r['mode']),('VERIFY_ACCOUNT','seedance-2.5-flash','adaptive_from_first'))

    def test_manual_over_default(self):
        for n in (31,45):
            r = self.evaluate(seconds=n)
            self.assertEqual((r['candidate'],r['state'],r['manual_option']),(None,'REPLAN','happywan'))
        self.assertEqual(self.evaluate(model='happywan',resolution='1080p')['state'],'DESIGN_ONLY')
        self.assertEqual(self.evaluate(seconds=46)['flags'],['DURATION'])
        self.assertEqual(self.evaluate(seconds=5,resolution='4k')['flags'],['RESOLUTION'])

    def test_do_not_switch(self):
        r=self.evaluate(model='seedance-2.5-flash',seconds=31,resolution='1080p')
        self.assertEqual((r['state'],r['candidate']),('REPLAN','seedance-2.5-flash'))
        self.assertCountEqual(r['flags'],['DURATION','RESOLUTION'])
        self.assertEqual(self.evaluate(model='other')['state'],'HOLD_MODEL')

    def test_contact_and_budget(self):
        self.doc['route']['budget_ok']=False
        self.assertEqual(self.evaluate()['state'],'LOCAL_FIRST')
        self.doc['route'].update(precise_action=True, budget_ok=True)
        self.assertEqual(self.evaluate(model='happywan')['state'],'CONTROLLED')
        self.doc['route'].update(separable=True,protected=True,matched_ab=True,clear_gain=True)
        self.assertEqual(self.evaluate()['state'],'CONTROLLED')
        self.assertEqual(self.evaluate(goal='plate')['route']['production_route'],'混合')
        self.doc['route']['clear_gain']=False
        self.assertEqual(self.evaluate(goal='plate')['state'],'CONTROLLED')

    def test_existing_and_dialogue(self):
        self.assertEqual(self.evaluate(goal='dialogue',audio='sync')['candidate'],'seedance-2.5-flash')
        self.assertEqual(self.evaluate(usable_local=True)['state'],'LOCAL_EDIT')
        self.assertEqual(self.evaluate(usable_local=False,goal='voice')['state'],'LOCAL_EDIT')

    def test_same_length_recuts(self):
        vid=[dict(role='video',seconds=5)]
        r=self.evaluate(goal='edit',audio='keep',inputs=vid)
        self.assertTrue(r['audio_lock'])
        self.assertEqual(r['state'],'DESIGN_ONLY')
        self.assertIn('CHECK_EDIT_DURATION',self.evaluate(seconds=6)['flags'])
        self.assertEqual(r['mode'],'edit_requires_channel_review')

    def test_wrong_mode(self):
        base=self.doc['model_plan']['inputs']
        ref=[dict(role='video',seconds=5)]
        self.assertIn('INCOMPATIBLE_INPUTS',self.evaluate(model='happywan',inputs=base+ref)['flags'])
        r=self.evaluate(inputs=[dict(role='image',ratio='16:9')]+ref)
        self.assertEqual((r['mode'],r['seconds_in']['video'],r['state']),('reference','5','DESIGN_ONLY'))
        self.assertIn('FRAMING_MISMATCH',self.evaluate(inputs=base,ratio='9:16')['flags'])

    def test_track_units_and_limits(self):
        r=self.evaluate(inputs=[dict(role='video',seconds='15.01')]*2)
        self.assertIn('REFERENCE_SECONDS',r['flags'])
        self.assertNotIn('REFERENCE_SECONDS',self.evaluate(model='happywan')['flags'])
        self.assertIn('REFERENCE_COUNT', self.evaluate(model='seedance-2.5-flash',inputs=[dict(role='video',seconds=4)]*6)['flags'])

    def test_bad_data(self):
        for k,v in [('seconds',True),('seconds',-1),('ratios','16:9'),('inputs',[{'role':'video','seconds':'NaN'}]),('usable_local',1)]:
            bad=deepcopy(self.doc)
            bad['model_plan'][k]=v
            with self.subTest(field=k), self.assertRaises(ValueError):
                plan(bad)



if __name__ == '__main__':
    unittest.main()
