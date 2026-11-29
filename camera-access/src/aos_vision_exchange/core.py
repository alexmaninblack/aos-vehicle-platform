# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Bounded typed exchange. Kernel resource/peer checks are the daemon's gate.

No sockets, TLS keys, model/Cloud/control calls or file I/O here. The owner
injects only the authenticated selected Gateway context/result operations.
"""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
import copy
from dataclasses import dataclass
import threading
import time
from uuid import uuid4
from vision_common import protocol as p

ROLES={'perception-publish':('status','publish'),'perception-read':('status','latest'),
    'context-read':('status','context'),'assessment-publish':('status','publish')}
CONTEXT_RETENTION=1
MAX_CONTEXTS=128
RESULT_RETENTION=1


def input_identity(raw):
    return dict(raw['producer'],modelProfile=raw['modelProfile'],
                preprocessingProfile=raw['preprocessingProfile'])


@dataclass(frozen=True)
class DeliveredInput:
    binding: dict
    frames: list
    identity: dict
    published_at: float
    display_detections: dict | None

    def same_capture(self,value):
        return self.binding==value['binding'] and self.frames==value['frames']

    def same_stream(self,raw):
        identity=input_identity(raw)
        identity['sequence']=self.identity['sequence']
        return self.binding==raw['binding'] and self.identity==identity


@contextmanager
def deadline_lock(lock,deadline,reason='EXCHANGE_DEADLINE'):
    left=deadline-time.monotonic()
    p.require(left>0 and lock.acquire(timeout=left),reason)
    try:
        p.require(deadline>time.monotonic(),reason)
        yield
    finally:lock.release()


class Exchange:
    def __init__(self,source_id,component_epoch,context_fetch,result_publish,clock=time.monotonic,epoch=None,native_display=False):
        p.identity(source_id);p.identity(component_epoch)
        self.source=source_id;self.component=component_epoch;self.fetch=context_fetch;self.post=result_publish
        self.clock=clock;self.epoch=epoch or str(uuid4());p.identity(self.epoch);self.active=True
        self.contexts=OrderedDict();self.raw=None;self.interpreted=None;self.raw_at=0.;self.interpreted_at=0.
        self.delivered_input=None
        self.marks={};self.binding=None;self.replaced=0;self.rejected=0
        # Writers remain serial. Latest readers share the raw slot, its one
        # delivery reference, and attachment state with those writers.
        self.raw_lock=threading.Lock()
        p.require(type(native_display) is bool,'NATIVE_DISPLAY_PROFILE_INVALID');self.native_display=native_display

    def close(self):
        with self.raw_lock:
            self.active=False;self.raw=None;self.delivered_input=None
        self.interpreted=None;self.contexts.clear()

    def expire(self):
        now=self.clock()
        with self.raw_lock:
            if now-self.raw_at>RESULT_RETENTION:self.raw=None
            if self.delivered_input and now-self.delivered_input.published_at>RESULT_RETENTION:
                self.delivered_input=None
        if now-self.interpreted_at>RESULT_RETENTION:self.interpreted=None
        for key,(_,at) in list(self.contexts.items()):
            if now-at>CONTEXT_RETENTION:del self.contexts[key]

    def response(self,state,reason):
        return dict(schemaVersion=1,exchangeEpoch=self.epoch,state=state,reason=reason)

    def _context_key(self,binding,frame):
        p.require(binding['sourceId']==self.source and binding['componentEpoch']==self.component,'NATIVE_SELECTION_MISMATCH')
        return p.digest(dict(binding=binding,frame=frame))

    def _fetch_context(self,binding,frame):
        wire=self.fetch(binding['sourceId'],binding['sourceEpoch'],frame['frame'])
        if wire is None:return None
        value=p.gateway_context(wire,self.component)
        p.require(value['binding']==binding and value['frame']==frame,'AUTHENTICATED_CAPTURE_MISMATCH')
        return value

    def _cache_context(self,key,value,stamp):
        self.contexts[key]=(copy.deepcopy(value),stamp)
        while len(self.contexts)>MAX_CONTEXTS:self.contexts.popitem(last=False)

    def context(self,binding,frame):
        p.binding(binding);p.frame(frame)
        key=self._context_key(binding,frame)
        if key in self.contexts:return self.contexts[key][0]
        value=self._fetch_context(binding,frame)
        if value is not None:self._cache_context(key,value,self.clock())
        return value

    def _calibration_reply(self,binding,frames,rows):
        available=all(row is not None and row['calibration']['available'] for row in rows)
        if available:
            a,b=[row['calibration'] for row in rows];p.require(a['profile']==b['profile'],'CALIBRATION_PROFILE_MISMATCH')
            calibration=dict(available=True,reason='CURRENT',profile=a['profile'],rawToModel=[a['rawToModel'],b['rawToModel']],resizedToVehicle=[a['resizedToVehicle'],b['resizedToVehicle']])
        else:calibration=dict(available=False,reason='CALIBRATION_UNAVAILABLE',profile=None,rawToModel=None,resizedToVehicle=None)
        value=dict(schemaVersion=1,kind='calibration',binding=binding,frames=frames,calibration=calibration)
        p.calibration(value);p.dumps(value,p.MAX_REQUEST)
        return self.response('CALIBRATION','CURRENT' if available else 'CALIBRATION_UNAVAILABLE'),value

    def calibration_status(self,role,request,serial,deadline):
        """Stage a read-only Perception calibration without blocking publication."""
        p.require(role=='perception-publish','RESOURCE_OPERATION_DENIED')
        p.fields(request,('schemaVersion','operation','binding','frames'))
        p.require(type(request['schemaVersion']) is int and request['schemaVersion']==1,'SCHEMA_INVALID')
        p.require(request['operation']=='status','RESOURCE_OPERATION_DENIED')
        binding,frames=request['binding'],request['frames'];p.binding(binding);p.frames(frames)
        with deadline_lock(serial,deadline):
            p.require(self.active,'EXCHANGE_DETACHED')
            self.expire();committed_binding=self.binding
            keys=[self._context_key(binding,frame) for frame in frames]
            staged=[self.contexts.get(key) for key in keys]
        # Cache entries are replaced, never edited. Only new rows receive a
        # receipt timestamp, and only after exact authenticated matching.
        for index,(frame,row) in enumerate(zip(frames,staged)):
            if row is not None:continue
            with deadline_lock(serial,deadline):
                p.require(self.active and self.binding==committed_binding,'EXCHANGE_DETACHED')
            value=self._fetch_context(binding,frame)
            if value is not None:staged[index]=(value,self.clock())
        reply=self._calibration_reply(binding,frames,[None if row is None else row[0] for row in staged])
        with deadline_lock(serial,deadline):
            p.require(self.active and self.binding==committed_binding,'EXCHANGE_DETACHED')
            self.expire();now=self.clock();pending=[]
            for key,row in zip(keys,staged):
                if row is None:continue
                value,stamp=row
                p.require(now-stamp<=CONTEXT_RETENTION,'CONTEXT_CAPTURE_EXPIRED')
                if key in self.contexts:p.require(self.contexts[key][0]==value,'AUTHENTICATED_CAPTURE_MISMATCH')
                else:pending.append((key,value,stamp))
            for key,value,stamp in pending:self._cache_context(key,value,stamp)
        return reply

    def mark(self,kind,value):
        """Last semantic identity plus capture high-water survives display expiry."""
        producer=value['producer'];current=value['frames'][-1];digest=p.digest(value);previous=self.marks.get(kind)
        if previous:
            old,old_digest=previous
            if producer['epoch']==old['epoch']:
                if producer['sequence']==old['sequence']:
                    p.require(digest==old_digest,'PRODUCER_IDENTITY_CONFLICT');return False
                p.require(producer['sequence']>old['sequence'],'PRODUCER_REPLAY')
            if value['binding']==old['binding']:
                p.require(current['frame']>old['frame'] and current['simulationTimeNs']>old['time'],'CAPTURE_REPLAY')
        return True

    def remember(self,kind,value):
        producer=value['producer'];frame=value['frames'][-1]
        self.marks[kind]=(dict(producer,binding=copy.deepcopy(value['binding']),frame=frame['frame'],time=frame['simulationTimeNs']),p.digest(value))

    def _input_reference(self,raw):
        display=None
        if self.native_display:
            from .visualization import project_detections
            display=project_detections(raw['models']['autospeed'])
        return DeliveredInput(raw['binding'],raw['frames'],input_identity(raw),self.raw_at,display)

    def _assessment_input(self,value):
        with self.raw_lock:
            current=self.raw
            reference=self.delivered_input
            if current is not None and current['binding']==value['binding'] and current['frames']==value['frames']:
                reference=self._input_reference(current)
            p.require(reference is not None and reference.same_capture(value)
                      and self.clock()-reference.published_at<=RESULT_RETENTION,'ASSESSMENT_INPUT_UNAVAILABLE')
        p.require(value['input']==reference.identity,'ASSESSMENT_INPUT_MISMATCH')
        return reference

    def _latest(self,request,deadline):
        if request['afterEpoch'] is None:p.require(request['afterSequence']==0,'CURSOR_INVALID')
        else:p.identity(request['afterEpoch']);p.integer(request['afterSequence'],1)
        wait=-1 if deadline is None else max(0,deadline-time.monotonic())
        p.require(self.raw_lock.acquire(timeout=wait),'EXCHANGE_DEADLINE')
        try:
            if deadline is not None:p.require(deadline>time.monotonic(),'EXCHANGE_DEADLINE')
            p.require(self.active,'EXCHANGE_DETACHED')
            raw=self.raw if self.clock()-self.raw_at<=RESULT_RETENTION else None
            if raw is None:return self.response('UNAVAILABLE','PERCEPTION_UNAVAILABLE'),None
            cursor=raw['producer']
            if request['afterEpoch']==cursor['epoch'] and request['afterSequence']>=cursor['sequence']:
                return self.response('UNCHANGED','NO_NEW_RESULT'),None
            # Assessment has one consumer and processes one input at a time.
            # Retain only the capture reference and optional display projection.
            self.delivered_input=self._input_reference(raw)
        finally:self.raw_lock.release()
        # Writers replace, never edit, a published raw DTO. Copy it outside
        # the lock; the reader must not mutate the slot or advance its age.
        return self.response('RESULT','CURRENT'),copy.deepcopy(raw)

    def request(self,role,request,value=None,*,deadline=None):
        p.require(role in ROLES,'RESOURCE_ROLE_INVALID');p.require(type(request) is dict,'FIELDS_INVALID')
        operation=request.get('operation');p.require(operation in ROLES[role],'RESOURCE_OPERATION_DENIED')
        base=('schemaVersion','operation')
        captured=operation=='status' and ('binding' in request or 'frames' in request)
        wanted=(base+('binding','frames') if captured else base) if operation=='status' else base+('exchangeEpoch',)+{
            'publish':('payloadBytes',),'latest':('afterEpoch','afterSequence'),'context':('binding','frame')}[operation]
        p.fields(request,wanted);p.require(type(request['schemaVersion']) is int and request['schemaVersion']==1,'SCHEMA_INVALID')
        if operation!='latest':
            self.expire();p.require(self.active,'EXCHANGE_DETACHED')
        if operation=='status':
            if not captured:return self.response('STATUS','READY'),None
            p.require(role=='perception-publish','RESOURCE_OPERATION_DENIED');p.binding(request['binding']);p.frames(request['frames'])
            rows=[self.context(request['binding'],frame) for frame in request['frames']]
            return self._calibration_reply(request['binding'],request['frames'],rows)
        p.require(request['exchangeEpoch']==self.epoch,'EXCHANGE_EPOCH_MISMATCH')
        if operation=='latest':return self._latest(request,deadline)
        if operation=='context':
            context=self.context(request['binding'],request['frame'])
            return (self.response('CONTEXT','CURRENT'),context) if context else (self.response('UNAVAILABLE','CONTEXT_UNAVAILABLE'),None)
        p.integer(request['payloadBytes'],1,p.MAX_RESULT);p.require(len(p.dumps(value))==request['payloadBytes'],'PAYLOAD_LENGTH_MISMATCH')
        kind='perception' if role=='perception-publish' else 'assessment';p.validate(value);p.require(value['kind']==kind,'RESOURCE_KIND_DENIED')
        # Never retimestamp/revive an idempotent duplicate after expiry.
        if not self.mark(kind,value):return self.response('ACCEPTED','IDEMPOTENT'),None
        contexts=[self.context(value['binding'],frame) for frame in value['frames']]
        p.require(all(row is not None for row in contexts),'CONTEXT_CAPTURE_UNAVAILABLE')
        if (kind=='perception' and any(v['valid'] for v in value['models'].values())) or (kind=='assessment' and any(value[key]['valid'] for key in ('lead','path','plan'))):
            p.require(all(row['calibration']['available'] for row in contexts),'CALIBRATION_UNAVAILABLE')
        if kind=='perception':
            if self.binding!=value['binding']:self.interpreted=None
            self.binding=copy.deepcopy(value['binding'])
            result=copy.deepcopy(value);received_at=self.clock()
            self.remember(kind,value)
            with self.raw_lock:
                if self.raw is not None:self.replaced+=1
                if self.delivered_input and not self.delivered_input.same_stream(result):
                    self.delivered_input=None
                self.raw=result;self.raw_at=received_at
        else:
            reference=self._assessment_input(value)
            if self.native_display:
                from .visualization import project_assessment,envelope
                transmitted=envelope(copy.deepcopy(value),project_assessment(
                    value,contexts[-1],copy.deepcopy(reference.display_detections)))
            else:transmitted=copy.deepcopy(value)
            p.require(self.clock()-reference.published_at<=RESULT_RETENTION,'ASSESSMENT_INPUT_UNAVAILABLE')
            p.require(self.post(transmitted) is True,'GATEWAY_RESULT_UNCONFIRMED')
            self.interpreted=copy.deepcopy(value);self.interpreted_at=self.clock()
            self.remember(kind,value)
            with self.raw_lock:
                if self.delivered_input == reference:self.delivered_input=None
        return self.response('ACCEPTED','CURRENT'),None
