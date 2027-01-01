
import json,socket,struct,time,unittest, threading
from unittest.mock import patch
from minipool import crypto,service
from minipool.rpc import VMeshRPC,NoRedirect,RPCError
from tests.test_stratum import FakeRPC
from tests.test_crypto import sample_gbt
from tests.test_version_rolling import MinerConnection
def wait(predicate,timeout=5):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        if predicate():return True
        time.sleep(.025)
    return False
def pool_for(rpc=None,**kwargs):
    config={'node':{'cookie_path':'missing'},'pool':{'bind':'127.0.0.1','stratum_port':0,'refresh_seconds':1,'share_difficulty':1,**kwargs}}
    pool=service.PoolState(config);pool.rpc=rpc or FakeRPC();pool.start()
    assert wait(lambda:pool.status()['node_ready'])
    return pool
def connect(pool):
    s=socket.create_connection(pool.server.server_address,timeout=4);s.settimeout(4)
    c=MinerConnection(s)
    c.send(1,'mining.configure',[['version-rolling'],{'version-rolling.mask':'1fffe000'}]);assert c.read()['result']['version-rolling']
    c.send(2,'mining.subscribe',[]);ex1=c.read()['result'][1]
    c.send(3,'mining.authorize',[crypto.DEV_FEE_ADDRESS+'.test','x']);assert c.read()['result']
    assert c.read()['method']=='mining.set_difficulty'
    return s,c,ex1,c.read()['params']
def find(n,ex1,winning):
    cb=bytes.fromhex(n[2]+ex1+'12345678'+n[3]);bits=int(n[6],16);nt=crypto.compact_target(n[6])
    for nonce in range(100):
        header=struct.pack('<I',int(n[5],16))+bytes(32)+crypto.dsha(cb)+struct.pack('<III',int(n[7],16),bits,nonce)
        if (int.from_bytes(crypto.dsha(header),'little')<=nt)==winning:return f'{nonce:08x}'
    raise AssertionError('mock proof not found')
class ReliabilityTests(unittest.TestCase):
    def test_same_template_restored_after_rpc_outage(self):
        class SometimesRPC(FakeRPC):
            fail=False
            def template(self):
                if self.fail:raise RuntimeError('fixture unavailable')
                return super().template()
        rpc=SometimesRPC();pool=pool_for(rpc)
        try:
            with connect(pool)[0] as s:
                rpc.fail=True
                self.assertTrue(wait(lambda:not pool.status()['node_ready']))
                rpc.fail=False
                self.assertTrue(wait(lambda:pool.status()['node_ready']))
                self.assertEqual(pool.status()['node_error'],'')
        finally:pool.close()
    def test_same_effective_header_is_duplicate(self):
        pool=pool_for(refresh_seconds=10)
        try:
            with patch.object(service,'DIFF1',2**256-1):
                s,c,ex1,n=connect(pool)
                with s:
                    nonce=find(n,ex1,False)
                    base=[crypto.DEV_FEE_ADDRESS+'.test',n[0],'12345678',n[7],nonce]
                    c.send(4,'mining.submit',base);self.assertTrue(c.read()['result'])
                    c.send(5,'mining.submit',base+['00000000'])
                    self.assertIn('Duplicate',c.read()['error'][1])
                    self.assertEqual(pool.status()['accepted'],1)
        finally:pool.close()
    def test_native_candidate_precedes_stricter_share_target(self):
        pool=pool_for(share_difficulty=1024,refresh_seconds=10)
        try:
            s,c,ex1,n=connect(pool)
            with s:
                nonce=find(n,ex1,True)
                c.send(4,'mining.submit',[crypto.DEV_FEE_ADDRESS+'.test',n[0],'12345678',n[7],nonce])
                self.assertTrue(c.read()['result'])
                self.assertTrue(wait(lambda:pool.status()['blocks']==1))
                self.assertIsNotNone(pool.rpc.last_block)
        finally:pool.close()
    def test_connection_limit_releases_slot(self):
        pool=pool_for(max_connections=1)
        try:
            with socket.create_connection(pool.server.server_address,timeout=2) as first:
                self.assertTrue(wait(lambda:len(pool.connected)==1))
                with socket.create_connection(pool.server.server_address,timeout=2) as second:
                    second.settimeout(2)
                    try:self.assertEqual(second.recv(1),b'')
                    except ConnectionResetError:pass
                self.assertEqual(len(pool.connected),1)
            self.assertTrue(wait(lambda:len(pool.connected)==0))
            with socket.create_connection(pool.server.server_address,timeout=2) as third:
                third.settimeout(2);c=MinerConnection(third)
                c.send(1,'mining.subscribe',[]);self.assertEqual(c.read()['id'],1)
        finally:pool.close()
    def test_new_jobs_commit_distinct_work_and_minimal_child_height(self):
        work=crypto.make_child_work(sample_gbt(),crypto.DEV_FEE_ADDRESS)
        a=crypto.parent_job(work,b'abcd','first');b=crypto.parent_job(work,b'abcd','second')
        self.assertNotEqual(a.coinb1,b.coinb1)
        self.assertEqual(crypto.coinbase_height(1),b'\x51')
        self.assertEqual(crypto.coinbase_height(16),b'\x60')
        self.assertEqual(crypto.coinbase_height(17),b'\x01\x11')
    def test_rpc_disables_proxy_and_refuses_redirect(self):
        rpc=VMeshRPC('nonexistent')
        import urllib.request
        self.assertFalse(any(isinstance(h,urllib.request.ProxyHandler) and h.proxies for h in rpc.opener.handlers))
        with self.assertRaises(RPCError):
            NoRedirect().redirect_request(None,None,302,'found',{},'https://example.invalid/')
    def test_invalid_fixed_difficulty_rejected_before_listener(self):
        for value in (0,-1,1.5,2**24+1):
            with self.subTest(value=value),self.assertRaises(ValueError):
                service.PoolState({'node':{'cookie_path':'missing'},'pool':{'share_difficulty':value}})
