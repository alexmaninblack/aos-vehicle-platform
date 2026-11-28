# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Exercise production dispatch and IPC framing with memory-only peers."""
import io
import socket
import struct
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_vision_exchange as fixtures
from test_vision_exchange import binding, frame, raw, uid
from aos_vision_exchange import core, daemon, transport
from vision_common import ipc, protocol as p


def publish(value):
    return dict(schemaVersion=1,operation='publish',exchangeEpoch=uid(8),payloadBytes=len(p.dumps(value)))


def latest(**cursor):
    return dict(dict(schemaVersion=1,operation='latest',exchangeEpoch=uid(8),afterEpoch=None,afterSequence=0),**cursor)


def calibration(n=4):
    return dict(schemaVersion=1,operation='status',binding=binding(),frames=[frame(n-1),frame(n)])


def assessment(source,seq):
    return dict(schemaVersion=1,kind='assessment',binding=source['binding'],frames=source['frames'],
        producer=dict(epoch=uid(5),sequence=seq,serviceVersion='0.1.0'),
        input=dict(source['producer'],modelProfile=p.MODEL_PROFILE,preprocessingProfile=p.PREPROCESSING_PROFILE),
        state='WARMING',reason='FIRST_INPUT',deltaSimulationNs=None,
        lead=dict(valid=False,present=None,distanceMetres=None,relativeSpeedMps=None,distanceStddevMetres=None),
        path=dict(valid=False,points=None,crossTrackMetres=None,yawRadians=None,curvaturePerMetre=None),
        plan=dict(valid=False,accelerationMps2=None,steeringRadians=None),timingsMs=dict(total=1.))


class MemoryConnection:
    def __init__(self,messages,after_receive=None):
        def encode(value):
            payload=p.dumps(value)
            return struct.pack('!I',len(payload))+payload
        self.incoming=io.BytesIO(b''.join(map(encode,messages)))
        self.outgoing=io.BytesIO();self.done=threading.Event();self.after_receive=after_receive
        self.unread=len(self.incoming.getvalue());self.finished_at=None

    def __enter__(self):return self
    def __exit__(self,*args):self.finished_at=time.monotonic();self.done.set()
    def getsockopt(self,level,option,size):return struct.pack('3i',123,20001,20001)
    def settimeout(self,left):
        if not 0<left<=2:raise AssertionError('IPC deadline changed')
    def recv(self,size):
        data=self.incoming.read(size);self.unread-=len(data)
        if self.unread==0 and self.after_receive:self.after_receive()
        return data
    def send(self,data):return self.outgoing.write(data)

    def reply(self):
        data=io.BytesIO(self.outgoing.getvalue());messages=[]
        while prefix:=data.read(4):
            size,=struct.unpack('!I',prefix)
            messages.append(p.loads(data.read(size)))
        return messages


class VisionExchangeServerTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.ExchangeTests();self.fixture.setUp();self.now=1.
        self.gateway=transport.Gateway(None);self.entered=threading.Event();self.release=threading.Event()
        self.fetch=self.fixture.context;self.post=self.fixture.publish
        self.exchange=core.Exchange(uid(2),uid(1),lambda *args:self.fetch(*args),lambda v:self.post(v),clock=lambda:self.now,epoch=uid(8))
        self.server=daemon.Server(self.exchange,self.gateway,uid=20002)
        self.threads=[];self.errors=[]
        patcher=patch.object(daemon,'socket',SimpleNamespace(SOL_SOCKET=socket.SOL_SOCKET,SO_PEERCRED=1,timeout=socket.timeout))
        patcher.start();self.addCleanup(patcher.stop)
        self.addCleanup(self.cleanup_handlers)

    def cleanup_handlers(self):
        self.release.set();self.server.stop.set()
        for worker in self.threads:worker.join(3)
        self.assertFalse(any(worker.is_alive() for worker in self.threads))
        self.assertFalse(self.errors)
        self.assertIsNone(self.gateway.deadline)
        self.exchange.close()

    def start(self,role,*messages,after_receive=None):
        connection=MemoryConnection(messages,after_receive);connections=iter([(connection,None)])
        def accept():
            item=next(connections,None)
            if item is not None:return item
            self.server.stop.wait(.01)
            raise socket.timeout()
        def serve():
            try:self.server.serve(SimpleNamespace(accept=accept),role)
            except Exception as error:self.errors.append(error)
        worker=threading.Thread(target=serve,daemon=True);self.threads.append(worker);worker.start()
        return connection

    def reply(self,connection):
        self.assertTrue(connection.done.wait(1),'request did not finish')
        return connection.reply()

    def send(self,role,request,*payload):return self.reply(self.start(role,request,*payload))

    def seed(self):
        source=raw()
        self.assertEqual(self.send('perception-publish',publish(source),source)[0]['state'],'ACCEPTED')
        return source

    def test_ready_and_expired_latest_during_300ms_gateway_get(self):
        source=self.seed();started=[];ended=[];deadlines=[]
        def fetch(*args):
            deadlines.append(self.gateway.deadline)
            started.append(time.monotonic());self.entered.set()
            if not self.release.wait(1.5):raise AssertionError('reader did not finish before Gateway')
            time.sleep(max(0,.300-(time.monotonic()-started[0])))
            ended.append(time.monotonic())
            deadlines.append(self.gateway.deadline)
            return self.fixture.context(*args)
        self.fetch=fetch
        context=self.start('context-read',dict(schemaVersion=1,operation='context',exchangeEpoch=uid(8),binding=binding(),frame=frame(100)))
        self.assertTrue(self.entered.wait(1));deadline=deadlines[0]
        self.assertIsNotNone(deadline);self.assertTrue(self.server.lock.locked())
        read=self.start('perception-read',latest());self.assertEqual(self.reply(read)[1],source)
        self.assertEqual(self.send('perception-read',latest(afterEpoch=source['producer']['epoch'],afterSequence=1))[0]['state'],'UNCHANGED')
        self.now=2.001
        self.assertEqual(self.send('perception-read',latest())[0]['state'],'UNAVAILABLE')
        self.assertEqual(self.exchange.raw_at,1.)
        self.assertIsNone(self.gateway.deadline)
        self.release.set()
        self.assertEqual(self.reply(context)[0]['state'],'CONTEXT')
        self.assertEqual(deadlines,[deadline,deadline])
        self.assertLess(read.finished_at,ended[0]);self.assertGreaterEqual(ended[0]-started[0],.300)

    def test_latest_during_post_does_not_unserialize_writers(self):
        source=self.seed();result=assessment(source,1);queued=threading.Event();serial=self.server.lock;deadlines=[]
        # The existing lock still guards the next writer, not just its I/O.
        def acquire(*args,**kwargs):queued.set();return serial.acquire(*args,**kwargs)
        self.server.lock=SimpleNamespace(acquire=acquire,release=serial.release)
        def post(value):
            deadlines.append(self.gateway.deadline)
            self.entered.set()
            if not self.release.wait(1.5):raise AssertionError('POST not released')
            deadlines.append(self.gateway.deadline)
            return self.fixture.publish(value)
        self.post=post
        posting=self.start('assessment-publish',publish(result),result)
        self.assertTrue(self.entered.wait(1));deadline=deadlines[0]
        self.assertIsNotNone(deadline)
        queued.clear()
        newer=raw(4,2);publishing=self.start('perception-publish',publish(newer),newer)
        self.assertTrue(queued.wait(1));self.assertTrue(serial.locked());self.assertFalse(publishing.done.is_set())
        self.assertEqual(self.send('perception-read',latest())[1],source)
        self.assertIsNone(self.gateway.deadline)
        self.release.set()
        self.assertEqual(self.reply(posting)[0]['state'],'ACCEPTED')
        self.assertEqual(deadlines,[deadline,deadline])
        self.assertEqual(self.reply(publishing)[0]['state'],'ACCEPTED')
        self.assertEqual(self.send('perception-read',latest())[1],newer)
        second=assessment(newer,2)
        self.assertEqual(self.send('assessment-publish',publish(second),second)[0]['state'],'ACCEPTED')
        self.assertEqual(self.send('assessment-publish',publish(second),second)[0]['reason'],'IDEMPOTENT')
        self.assertEqual(self.send('assessment-publish',publish(result),result)[0]['state'],'REJECTED')
        self.assertEqual([v['producer']['sequence'] for v in self.fixture.posts],[1,2])

    def test_calibration_get_does_not_block_ready_context_or_ordered_post(self):
        source=self.seed();wire=[];deadlines=[]
        def fetch(src,epoch,n):
            deadlines.append(self.gateway.deadline);wire.append(('GET',n))
            if n==3:
                self.entered.set()
                if not self.release.wait(1.5):raise AssertionError('GET was not released')
                deadlines.append(self.gateway.deadline)
            return self.fixture.context(src,epoch,n)
        def post(value):
            wire.append(('POST',value['producer']['sequence']))
            self.assertGreater(self.gateway.deadline,deadlines[0])
            return self.fixture.publish(value)
        self.fetch=fetch;self.post=post
        status=self.start('perception-publish',calibration())
        self.assertTrue(self.entered.wait(1));self.assertFalse(self.server.lock.locked())
        ready=dict(schemaVersion=1,operation='context',exchangeEpoch=uid(8),binding=binding(),frame=frame(2))
        self.assertEqual(self.send('context-read',ready)[0]['state'],'CONTEXT')
        result=assessment(source,1)
        self.assertEqual(self.send('assessment-publish',publish(result),result)[0]['state'],'ACCEPTED')
        self.assertFalse(status.done.is_set())
        self.release.set()
        self.assertEqual(self.reply(status)[0]['state'],'CALIBRATION')
        self.assertEqual(wire,[('GET',3),('POST',1),('GET',4)])
        self.assertEqual(deadlines,[deadlines[0]]*3)
        self.assertEqual(self.send('assessment-publish',publish(result),result)[0]['reason'],'IDEMPOTENT')

    def test_detach_during_calibration_discards_staged_context(self):
        self.seed();fetched=[]
        def fetch(src,epoch,n):
            fetched.append(n);self.entered.set()
            if not self.release.wait(1.5):raise AssertionError('GET was not released')
            return self.fixture.context(src,epoch,n)
        self.fetch=fetch
        status=self.start('perception-publish',calibration())
        self.assertTrue(self.entered.wait(1))
        with self.server.lock:self.exchange.close()
        self.release.set()
        self.assertEqual(self.reply(status)[0]['state'],'REJECTED')
        self.assertEqual(fetched,[3]);self.assertEqual(self.exchange.contexts,{})

    def test_calibration_cannot_refresh_an_expired_cached_context(self):
        self.seed()
        def fetch(*args):
            self.entered.set()
            if not self.release.wait(1.5):raise AssertionError('GET was not released')
            return self.fixture.context(*args)
        self.fetch=fetch
        status=self.start('perception-publish',calibration(3))  # cached 2, new 3
        self.assertTrue(self.entered.wait(1));self.now=2.001;self.release.set()
        self.assertEqual(self.reply(status)[0]['state'],'REJECTED')
        self.assertEqual(self.exchange.contexts,{})

    def test_calibration_does_not_commit_rows_past_original_ipc_deadline(self):
        self.seed();now=[10.];attempts=[]
        clock=SimpleNamespace(monotonic=lambda:now[0])
        def fetch(src,epoch,n):
            attempts.append((n,self.gateway.deadline))
            now[0]=12.
            return self.fixture.context(src,epoch,n)
        self.fetch=fetch
        with patch.object(daemon,'time',clock),patch.object(core,'time',clock),patch.object(ipc,'time',clock):
            self.assertEqual(self.send('perception-publish',calibration()),[])
        self.assertEqual(attempts,[(3,12.)])
        self.assertEqual(len(self.exchange.contexts),2)

    def test_calibration_does_not_commit_after_live_binding_changes(self):
        self.seed();fetched=[]
        def fetch(src,epoch,n):
            fetched.append((epoch,n));value=self.fixture.context(src,epoch,n)
            value['binding']['sourceEpoch']=epoch
            if epoch==uid(3) and n==3:
                self.entered.set()
                if not self.release.wait(1.5):raise AssertionError('GET was not released')
            return value
        self.fetch=fetch
        status=self.start('perception-publish',calibration())
        self.assertTrue(self.entered.wait(1))
        # New binding was committed by the owner while the old response was
        # pending. The detached read cannot reinstall the old frame context.
        changed=raw(6,2);changed['binding']['sourceEpoch']=uid(9)
        with self.server.lock:
            self.assertEqual(self.exchange.request('perception-publish',publish(changed),changed)[0]['state'],'ACCEPTED')
        self.release.set()
        self.assertEqual(self.reply(status)[0]['state'],'REJECTED')
        self.assertEqual(fetched,[(uid(3),3),(uid(9),5),(uid(9),6)])
        self.assertNotIn(self.exchange._context_key(binding(),frame(3)),self.exchange.contexts)
        self.assertEqual(self.send('perception-read',latest())[1],changed)

    def test_conflicting_context_during_calibration_does_not_overwrite_cache(self):
        self.seed();older=self.fixture.context(uid(2),uid(3),3)
        def fetch(src,epoch,n):
            if n==3:
                self.entered.set()
                if not self.release.wait(1.5):raise AssertionError('GET was not released')
                return older
            return self.fixture.context(src,epoch,n)
        self.fetch=fetch
        status=self.start('perception-publish',calibration())
        self.assertTrue(self.entered.wait(1))
        key=self.exchange._context_key(binding(),frame(3))
        different=self.fixture.context(uid(2),uid(3),3)
        different['dynamics'].update(available=True,speedMps=4.,simulationTimeNs=frame(3)['simulationTimeNs'])
        cached=p.gateway_context(different,uid(1))
        with self.server.lock:self.exchange._cache_context(key,cached,1.)
        self.release.set()
        self.assertEqual(self.reply(status)[0]['state'],'REJECTED')
        self.assertEqual(self.exchange.contexts[key],(cached,1.))
        self.assertNotIn(self.exchange._context_key(binding(),frame(4)),self.exchange.contexts)

    def test_latest_preserves_original_ipc_deadline(self):
        self.seed();now=[10.]
        clock=SimpleNamespace(monotonic=lambda:now[0])
        # Framing completes right at the original deadline. No new budget
        # for the fast path or reply; timeout is not serialized as a result.
        with patch.object(daemon,'time',clock),patch.object(core,'time',clock),patch.object(ipc,'time',clock):
            expired=self.start('perception-read',latest(),after_receive=lambda:now.__setitem__(0,12.))
            self.assertEqual(self.reply(expired),[])
        self.assertEqual(self.exchange.rejected,1)
        self.assertIsNone(self.gateway.deadline)

    def test_unconfirmed_post_does_not_commit_or_retry(self):
        source=self.seed();result=assessment(source,1);attempts=[]
        def post(value):
            attempts.append(value['producer']['sequence'])
            raise p.Invalid('GATEWAY_DEADLINE')
        self.post=post
        self.assertEqual(self.send('assessment-publish',publish(result),result)[0]['state'],'REJECTED')
        self.assertIsNone(self.exchange.interpreted)
        self.assertNotIn('assessment',self.exchange.marks)
        self.assertEqual(self.send('perception-read',latest())[1],source)
        self.assertEqual(attempts,[1])
        self.assertIsNone(self.gateway.deadline)

    def test_latest_keeps_epoch_role_copy_and_detach_checks(self):
        source=self.seed()
        self.assertEqual(self.send('context-read',latest())[0]['state'],'REJECTED')
        self.assertEqual(self.send('perception-read',latest(exchangeEpoch=uid(9)))[0]['state'],'REJECTED')
        self.assertEqual(self.send('perception-read',latest(afterSequence=1))[0]['state'],'REJECTED')
        _,snapshot=self.exchange.request('perception-read',latest())
        snapshot['frames'][-1]['frame']=999
        self.assertEqual(self.send('perception-read',latest())[1],source)
        with self.server.lock:self.exchange.close()
        self.assertEqual(self.send('perception-read',latest())[0]['state'],'REJECTED')


class GatewayLaneTests(unittest.TestCase):
    def setUp(self):
        self.entered=threading.Event();self.release=threading.Event();self.wire=[]
        self.worker=None;self.after_reply=None;self.hold_get=False
        self.fixture=fixtures.ExchangeTests();self.fixture.setUp()
        self.gateway=transport.Gateway(SimpleNamespace(wrap_socket=self.wrap))
        patcher=patch.object(transport,'socket',SimpleNamespace(create_connection=self.connect))
        patcher.start();self.addCleanup(patcher.stop);self.addCleanup(self.close)

    def close(self):
        self.release.set()
        if self.worker is not None:
            self.worker.join(3);self.assertFalse(self.worker.is_alive())
        self.assertFalse(self.gateway._get_lock.locked())

    def connect(self,address,timeout):
        self.assertEqual(address,('10.0.0.1',6443));self.assertTrue(0<timeout<=2)
        owner=self
        class Wire:
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def settimeout(self,left):owner.assertTrue(0<left<=2)
            def sendall(self,request):
                method=request.split(b' ',1)[0];owner.wire.append(method)
                if method==b'GET':
                    payload=p.dumps(owner.fixture.context(uid(2),uid(3),3));status=b'200 OK'
                else:
                    payload=p.dumps(dict(schemaVersion=1,state='ACCEPTED',reason='CURRENT'));status=b'202 Accepted'
                self.reply=io.BytesIO(b'HTTP/1.1 '+status+b'\r\nContent-Type: application/json\r\nContent-Length: '+
                    str(len(payload)).encode()+b'\r\nConnection: close\r\nCache-Control: no-store\r\n\r\n'+payload)
                if method==b'GET' and owner.hold_get:
                    owner.entered.set();owner.assertTrue(owner.release.wait(1.5))
            def recv(self,size):
                block=self.reply.read(size)
                if owner.after_reply and self.reply.tell()==len(self.reply.getvalue()):owner.after_reply()
                return block
        return Wire()

    def wrap(self,tcp,*,server_hostname):
        self.assertEqual(server_hostname,'127.0.0.1');return tcp

    def test_get_slot_wait_uses_original_deadline_without_blocking_post(self):
        self.hold_get=True;seen=[]
        def delayed():
            end=time.monotonic()+2;self.gateway.deadline=end
            try:
                value=self.gateway.context(uid(2),uid(3),3)
                seen.append((value['frame'],end==self.gateway.deadline))
            except Exception as error:seen.append(error)
        self.worker=threading.Thread(target=delayed,daemon=True);self.worker.start()
        self.assertTrue(self.entered.wait(1));self.assertIsNone(self.gateway.deadline)
        self.gateway.deadline=time.monotonic()+.035
        with self.assertRaisesRegex(p.Invalid,'GATEWAY_DEADLINE'):self.gateway.context(uid(2),uid(3),3)
        self.assertEqual(self.wire,[b'GET'])  # expired before dialing
        self.gateway.deadline=time.monotonic()+2
        self.assertTrue(self.gateway.publish(assessment(raw(),1)))
        self.assertEqual(self.wire,[b'GET',b'POST']);self.assertTrue(self.worker.is_alive())
        self.release.set();self.worker.join(1)
        self.assertEqual(seen,[(frame(3),True)])

    def test_late_post_ack_is_not_confirmed_or_retried(self):
        now=[1.];self.after_reply=lambda:now.__setitem__(0,3.)
        self.gateway.deadline=3.
        with patch.object(transport,'time',SimpleNamespace(monotonic=lambda:now[0])):
            with self.assertRaisesRegex(p.Invalid,'GATEWAY_DEADLINE'):self.gateway.publish(assessment(raw(),1))
        self.assertEqual(self.wire,[b'POST'])


if __name__=='__main__':unittest.main()
