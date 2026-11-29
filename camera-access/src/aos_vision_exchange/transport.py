# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Fixed selected Source HTTPS adapter, no URL, proxy, redirect or control API."""
import socket
import threading
import time
from vision_common import protocol as p
from .core import deadline_lock


class Gateway:
    def __init__(self,tls):
        self.tls=tls;self._request=threading.local();self._get_lock=threading.Lock()

    @property
    def deadline(self):return getattr(self._request,'deadline',None)

    @deadline.setter
    def deadline(self,value):self._request.deadline=value

    def exchange(self,method,path,value=None):
        end=self.deadline
        if end is None:end=time.monotonic()+2
        # A detached calibration and an ordinary context miss can both need
        # GET. Wait only on that lane, with the original request budget.
        if method=='GET':
            with deadline_lock(self._get_lock,end,'GATEWAY_DEADLINE'):return self._exchange(end,method,path,value)
        return self._exchange(end,method,path,value)

    def _exchange(self,end,method,path,value):
        def remaining():
            left=end-time.monotonic();p.require(left>0,'GATEWAY_DEADLINE');return left
        def timeout(connection):connection.settimeout(remaining())
        remaining()
        body=b'' if value is None else p.dumps(value)
        request=(method+' '+path+' HTTP/1.1\r\nHost: 127.0.0.1:6443\r\nConnection: close\r\n'
            +('Content-Type: application/json\r\nContent-Length: '+str(len(body))+'\r\n' if body else '')+'\r\n').encode('ascii')+body
        with socket.create_connection(('10.0.0.1',6443),timeout=remaining()) as tcp:
            timeout(tcp)
            with self.tls.wrap_socket(tcp,server_hostname='127.0.0.1') as connection:
                timeout(connection);connection.sendall(request);pending=bytearray()
                def line():
                    while b'\n' not in pending:
                        p.require(len(pending)<8192,'GATEWAY_HEADER_LIMIT');timeout(connection)
                        block=connection.recv(1);p.require(bool(block),'GATEWAY_TRUNCATED');pending.extend(block)
                    raw=bytes(pending);pending.clear();p.require(raw.endswith(b'\r\n'),'GATEWAY_HTTP_INVALID');return raw[:-2]
                status=line().split(b' ');p.require(len(status)>=3 and status[0]==b'HTTP/1.1' and status[1].isdigit(),'GATEWAY_HTTP_INVALID')
                headers={};total=0
                for _ in range(16):
                    row=line();total+=len(row);p.require(total<=8192,'GATEWAY_HEADER_LIMIT')
                    if not row:break
                    p.require(b':' in row and row[:1] not in (b' ',b'\t'),'GATEWAY_HEADER_INVALID');key,v=row.split(b':',1);key=key.lower()
                    p.require(key not in headers,'GATEWAY_HEADER_DUPLICATE');headers[key]=v.strip()
                else:raise p.Invalid('GATEWAY_HEADER_LIMIT')
                p.require(set(headers)=={b'content-type',b'content-length',b'connection',b'cache-control'}
                    and headers[b'content-type']==b'application/json' and headers[b'connection']==b'close' and headers[b'cache-control']==b'no-store','GATEWAY_RESPONSE_INVALID')
                length=headers[b'content-length'];p.require(length.isdigit() and len(length)<=5 and str(int(length)).encode()==length,'GATEWAY_LENGTH_INVALID')
                size=p.integer(int(length),1,p.MAX_REQUEST);raw=bytearray()
                while len(raw)<size:
                    timeout(connection);part=connection.recv(size-len(raw));p.require(bool(part),'GATEWAY_TRUNCATED');raw.extend(part)
                result=p.loads(bytes(raw),p.MAX_REQUEST)
                remaining();return int(status[1]),result

    def context(self,source,epoch,frame):
        p.identity(source);p.identity(epoch);p.integer(frame)
        status,value=self.exchange('GET','/vision/v1/context?sourceId='+source+'&sourceEpoch='+epoch+'&frame='+str(frame))
        if status in (404,409,503):return None
        p.require(status==200,'GATEWAY_CONTEXT_REJECTED');return value

    def publish(self,value):
        if value.get('kind')=='assessment-display':
            from .visualization import validate
            p.fields(value,('schemaVersion','kind','assessment','visualization'))
            p.require(type(value['schemaVersion']) is int and value['schemaVersion']==2,'DISPLAY_ENVELOPE_VERSION_INVALID')
            p.assessment(value['assessment']);validate(value['visualization'])
        else:p.assessment(value)
        status,result=self.exchange('POST','/vision/v1/results',value)
        p.fields(result,('schemaVersion','state','reason'))
        p.require(type(result['schemaVersion']) is int and result['schemaVersion']==1 and result['state']=='ACCEPTED'
            and result['reason'] in ('CURRENT','IDEMPOTENT') and status in (200,202),'GATEWAY_RESULT_REJECTED')
        end=self.deadline;p.require(end is None or time.monotonic()<end,'GATEWAY_DEADLINE')
        return True
