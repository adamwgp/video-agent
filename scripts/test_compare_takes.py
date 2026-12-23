"""Only synthetic fixtures. Exercise the same entry point before any live comparison."""
from copy import deepcopy
from pathlib import Path
import subprocess
import tempfile
import unittest

from PIL import Image,PngImagePlugin
from compare_takes import evaluate
from preview import digest


class Pair(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        Image.new('RGB',(1280,720),'#ff4080').save(self.root/'test.png')
        (self.root/'text').write_text('fixture')
        self.doc=dict(shot='F0',version='r1',target='synthetic',
            route=dict(id='F0',precise_action=True,continuity=True,reuse=False),
            picture=self.ref('test.png'),brief=self.ref('text'),
            settings=dict(goal='performance',seconds=5,resolution='720p',
                          ratio='16:9',audio='silent',inputs=[dict(role='first',ratio='16:9')]),
            lanes=[dict(model=k,channel='fixture',attempts=[]) for k in ('happywan','seedance-2.5-flash')])
        result=evaluate(self.doc,self.root)
        self.pair=result['pair_sha256']
        self.lane=[q['lane_sha256'] for q in result['lanes']]

    def ref(self,name):
        return dict(file=name,sha256=digest(self.root/name))

    def make(self,name,color,n=120):
        subprocess.run(['ffmpeg','-nostdin','-n','-loglevel','error','-f','lavfi','-i',
                        f'color=c={color}:s=1280x720:r=24','-frames:v',str(n),'-an','-c:v','libx264',
                        '-threads','2','-preset','ultrafast',str(self.root/name)],check=True)
        return self.ref(name)

    def attempt(self,n,state='unknown',fee=None,film=None):
        r=dict(id='test'+str(n),pair_sha256=self.pair,lane_sha256=self.lane[n%2],fee_cny=fee,state=state,work_s=8,wait_s=9)
        if film:r['output']=film
        self.doc['lanes'][n%2]['attempts'].append(r)

    def test_missing_never_means_free(self):
        res=evaluate(self.doc,self.root)
        self.assertEqual(res['state'],'HOLD')
        self.assertEqual([x['observed_fee'] for x in res['lanes']],[None,None])
        self.assertFalse(res['dispatch'] or res['approval'])

    def test_pending_counts_and_all_fees(self):
        self.attempt(0,'failed','1.3')
        self.attempt(2,'discarded','0.7')
        self.attempt(1)
        r=evaluate(self.doc,self.root)
        self.assertEqual(r['lanes'][0]['observed_fee'],'2.0')
        self.assertEqual(r['lanes'][1]['submissions'],1)
        self.assertIn('ATTEMPT_LIMIT',[x[1] for x in r['alerts']])
        self.assertIn('CHECK_PREVIOUS',[x[1] for x in r['alerts']])

    def test_bad_input(self):
        self.doc['settings']['seconds']=6
        with self.assertRaises(ValueError):evaluate(self.doc,self.root)
        self.doc['settings']['seconds']=5
        (self.root/'text').write_text('changed')
        with self.assertRaises(ValueError):evaluate(self.doc,self.root)
        self.doc['brief']=self.ref('text')
        self.attempt(0)
        with self.assertRaisesRegex(ValueError,'stale'):evaluate(self.doc,self.root)

    def test_receipts_are_not_interchangeable(self):
        self.attempt(0)
        self.doc['lanes'].reverse()
        self.assertTrue(evaluate(self.doc,self.root)['alerts'])
        self.doc['lanes'][1]['channel']='moved'
        with self.assertRaisesRegex(ValueError,'stale'):evaluate(self.doc,self.root)

    def test_zero_scope_does_not_create_permission(self):
        scope=dict(comparison=self.pair,shot='F0',version='r1',accepted_payload=[self.doc['picture'],self.doc['brief']],
                   spec=self.doc['settings'],max_submissions_each=1,no_activation=True,no_recharge=True,no_api=True,
                   no_replacement=True,authorized='synthetic',external_cap_CNY='0',
                   channels={k['model']:k['channel'] for k in self.doc['lanes']})
        self.attempt(1,'failed','0.01')
        result=evaluate(self.doc,self.root,scope)
        self.assertIn('COST_LIMIT',[a[1] for a in result['alerts']])
        self.assertFalse(result['account_verified'] or result['approval'])
        for field,v in [('no_activation',False),('max_submissions_each',True),('external_cap_CNY','1')]:
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'zero-cost'):
                evaluate(self.doc,self.root,dict(scope,**{field:v}))

    def test_metadata(self):
        extra=PngImagePlugin.PngInfo();extra.add_text('File','not-clean.blend')
        Image.new('RGB',(1280,720)).save(self.root/'meta.png',pnginfo=extra)
        self.doc['picture']=self.ref('meta.png')
        with self.assertRaisesRegex(ValueError,'metadata'):evaluate(self.doc,self.root)

    def test_reject_duplicate_or_incomplete_and_preserve_performance_review(self):
        a=self.make('red.mp4','red')
        self.attempt(0,'delivered','0',a)
        self.attempt(1,'delivered','0',a)
        with self.assertRaisesRegex(ValueError,'duplicate decoded'):evaluate(self.doc,self.root)
        self.doc['lanes'][1]['attempts'][0]['output']=self.make('short.mp4','blue',117)
        self.assertIn(['seedance-2.5-flash','OUTPUT_MISMATCH'],evaluate(self.doc,self.root)['alerts'])
        self.doc['lanes'][1]['attempts'][0]['output']=self.make('blue.mp4','blue')
        result=evaluate(self.doc,self.root)
        self.assertEqual(result['state'],'REVIEW_PICTURES')
        self.assertIsNone(result['winner'])
        self.assertFalse(result['approval'])


if __name__=='__main__':
    unittest.main()
