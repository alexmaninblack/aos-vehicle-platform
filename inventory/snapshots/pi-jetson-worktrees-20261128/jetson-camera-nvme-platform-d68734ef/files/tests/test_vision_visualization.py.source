# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Pure OEM projection tests; no runtime, models, credentials or network."""
import copy
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
for name in ('camera-access/src','camera-access/shared'):sys.path.insert(0,str(ROOT/name))
from aos_vision_exchange import visualization as v
from aos_vision_exchange.core import Exchange
from vision_common import protocol as p
from test_vision_exchange import uid,raw,frame,calibrated_profile


def fixture():
    r=raw();profile=calibrated_profile();r['binding']['calibrationId']=profile['id']
    r['models']=dict(autodrive=dict(valid=True,distanceNormalized=.5,curvatureRaw=0.,presenceProbability=.8),
        autosteer=dict(valid=True,xp=[.5]*64,confidence=[1.]*64),
        autospeed=dict(valid=True,detections=[dict(box=[10.,20.,30.,40.],score=.8,classId=1,probabilities=[.1,.8,.1,.1])]))
    context=dict(schemaVersion=1,kind='context',binding=r['binding'],frame=r['frames'][-1],
        dynamics=dict(available=False,speedMps=None,simulationTimeNs=None),
        vehicleProfile=dict(id=None,available=False,frontAxleToCogM=None,speedLimitMps=None),
        calibration=dict(available=True,reason='CURRENT',profile=profile,
            rawToModel=p.multiply(v.inverse(p.MODEL_VIEW),v.inverse([[1.25,0.,0.],[0.,1.25,80.],[0.,0.,1.]])),
            resizedToVehicle=[[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]]))
    a=dict(schemaVersion=1,kind='assessment',binding=r['binding'],frames=r['frames'],producer=dict(epoch=uid(6),sequence=1,serviceVersion='0.1.1'),
        input=dict(r['producer'],modelProfile=r['modelProfile'],preprocessingProfile=r['preprocessingProfile']),state='AVAILABLE',reason='CURRENT',deltaSimulationNs=100000000,
        lead=dict(valid=False,present=None,distanceMetres=None,relativeSpeedMps=None,distanceStddevMetres=None),
        path=dict(valid=True,points=[[10.,20.],[30.,40.]],crossTrackMetres=0.,yawRadians=0.,curvaturePerMetre=0.),
        plan=dict(valid=False,accelerationMps2=None,steeringRadians=None),timingsMs=dict(total=1.))
    return r,a,context


class VisualizationTests(unittest.TestCase):
    def test_projection_uses_real_crop_resize_and_current_frame_homography(self):
        r,a,c=fixture();value=v.project(r,a,c)
        self.assertEqual(value['path'],[[12.5,105.],[37.5,130.]])
        self.assertEqual(value['detections'],[dict(box=[12.5,105.,37.5,130.],score=.8,classId=1)])
        self.assertNotIn('className',str(value));self.assertNotIn('distance',str(value))

    def test_source_frame_and_producer_mismatches_fail_closed(self):
        for key in ('binding','frames','input'):
            r,a,c=fixture()
            if key=='binding':a[key]=dict(a[key],sourceId=uid(99))
            elif key=='frames':a[key]=copy.deepcopy(a[key]);a[key][-1]['sha256']='b'*64
            else:a[key]=dict(a[key],sequence=9)
            with self.assertRaises(p.Invalid):v.project(r,a,c)

    def test_unavailable_input_clears_all_markers(self):
        r,a,c=fixture();a.update(state='UNAVAILABLE',path=dict(valid=False,points=None,crossTrackMetres=None,yawRadians=None,curvaturePerMetre=None))
        self.assertEqual(v.project(r,a,c),v.empty())
        r,a,c=fixture();c['calibration']=dict(available=False,reason='UNAVAILABLE',profile=None,rawToModel=None,resizedToVehicle=None)
        self.assertEqual(v.project(r,a,c),v.empty())

    def test_annotation_bounds_are_strict_and_never_change_model_thresholds(self):
        value=dict(pathValid=True,path=[[1281.,0.]],detectionsValid=False,detections=[])
        with self.assertRaises(p.Invalid):v.validate(value)
        r,a,c=fixture();r['models']['autospeed']['detections'][0]['box']=[-10.,-100.,30.,40.]
        self.assertEqual(v.project(r,a,c)['detections'][0]['box'],[0.,0.,37.5,130.])
        c['calibration']['resizedToVehicle']=[[0.,0.,0.]]*3
        with self.assertRaises(p.Invalid):v.project(r,a,c)

    def test_v2_wraps_unchanged_application_result_and_remains_bounded(self):
        r,a,c=fixture();original=copy.deepcopy(a);result=v.envelope(a,v.project(r,a,c))
        self.assertEqual(result['schemaVersion'],2);self.assertEqual(result['assessment'],original)
        self.assertEqual(a,original);self.assertLessEqual(len(p.dumps(result)),p.MAX_RESULT)

    def test_legacy_exchange_default_is_not_silently_enabled(self):
        broker=Exchange(uid(2),uid(1),lambda *_:None,lambda _:True)
        self.assertFalse(broker.native_display)
        with self.assertRaises(p.Invalid):Exchange(uid(2),uid(1),lambda *_:None,lambda _:True,native_display=1)

    def test_existing_v1_app_messages_flow_through_the_native_oem_wrapper(self):
        r,a,c=fixture();posted=[]
        def context(source,epoch,n):
            result=copy.deepcopy(c);result.update(kind='gateway-context',frame=next(f for f in r['frames'] if f['frame']==n))
            result['binding']={k:value for k,value in result['binding'].items() if k!='componentEpoch'};return result
        def post(value):posted.append(value);return True
        broker=Exchange(uid(2),uid(1),context,post,epoch=uid(8),native_display=True)
        for role,value in (('perception-publish',r),('assessment-publish',a)):
            header,_=broker.request(role,dict(schemaVersion=1,operation='publish',exchangeEpoch=uid(8),payloadBytes=len(p.dumps(value))),value)
            self.assertEqual(header['state'],'ACCEPTED')
        self.assertEqual(len(posted),1);self.assertEqual(posted[0]['assessment'],a)
        self.assertEqual(posted[0]['visualization'],v.project(r,a,c));self.assertEqual(broker.interpreted,a)

    def test_superseded_pair_uses_its_own_detections_in_a_valid_plan(self):
        first, result, capture_context = fixture()
        result['lead'].update(valid=True, present=False)
        result['plan'].update(valid=True, accelerationMps2=0., steeringRadians=[0.])
        newer = copy.deepcopy(first)
        newer['producer']['sequence'] = 2
        newer['frames'] = [frame(3), frame(4)]
        newer['models']['autospeed']['detections'][0]['box'] = [60., 70., 80., 90.]
        posted = []

        def context(source, epoch, n):
            wire = copy.deepcopy(capture_context)
            wire.update(kind='gateway-context', frame=frame(n))
            del wire['binding']['componentEpoch']
            return wire

        broker = Exchange(uid(2), uid(1), context, lambda value: posted.append(value) is None,
                          clock=lambda: 1., epoch=uid(8), native_display=True)

        def publish(role, value):
            request = dict(schemaVersion=1, operation='publish', exchangeEpoch=uid(8),
                           payloadBytes=len(p.dumps(value)))
            return broker.request(role, request, value)[0]

        self.assertEqual(publish('perception-publish', first)['state'], 'ACCEPTED')
        broker.request('perception-read', dict(schemaVersion=1, operation='latest',
                       exchangeEpoch=uid(8), afterEpoch=None, afterSequence=0))
        self.assertEqual(publish('perception-publish', newer)['state'], 'ACCEPTED')
        self.assertEqual(publish('assessment-publish', result)['state'], 'ACCEPTED')
        self.assertEqual(posted, [v.envelope(result, v.project(first, result, capture_context))])
        self.assertEqual(broker.raw, newer)


if __name__=='__main__':unittest.main()
