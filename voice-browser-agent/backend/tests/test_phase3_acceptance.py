"""Offline Phase 3 acceptance tests. No API calls or real browser writes."""
import asyncio
from collections import deque
import pytest
from app.agent import orchestrator as module
from app.agent.task_state import AgentTaskState, InterruptionReason
from app.agent.safety import is_consequential, redact_observation

OBS = {'observationId':'obs-test','compact':'[1] textbox Name', 'structured':{'page':{'url':'https://example.test/form'},'elements':[{'ref':1,'label':'Name'}]}}
def decision(kind, **kw): return {'decision':kind, **kw}
FILL = decision('ACT', action={'type':'fill','ref':1,'observationId':'obs-test','params':{'value':'Jane'}}, reason_summary='Fill name')
class Provider:
    def __init__(self, items): self.items=deque(items); self.calls=[]
    async def generate_decision(self, **kw):
        self.calls.append(kw.copy())
        item=self.items.popleft()
        if callable(item): item=await item()
        return item, {}
class Bridge:
    def __init__(self): self.events=[]; self.agent=None; self.result={'status':'verified','verification':{'detail':'Name equals Jane'}}
    async def broadcast(self,event):
        self.events.append(event)
        if event['type']=='AGENT_OBSERVE': self.agent.on_observation_received(OBS)
        if event['type']=='AGENT_EXECUTE': self.agent.on_action_result_received(self.result)
    def of(self,kind): return [e for e in self.events if e['type']==kind]

def setup(items, monkeypatch):
    monkeypatch.setattr(module,'SETTLE_TIMEOUT',0)
    bridge=Bridge(); state=AgentTaskState(goal='Fill name',tab_id=7)
    provider=Provider(items); agent=module.Orchestrator(state,bridge,provider); bridge.agent=agent
    return agent,bridge,state,provider
async def until(predicate):
    for _ in range(200):
        if predicate(): return
        await asyncio.sleep(.005)
    pytest.fail('Expected event not received')

def test_observe_act_reobserve_complete(monkeypatch):
    async def run():
        a,b,s,p=setup([FILL,decision('COMPLETE',reason_summary='Name filled')],monkeypatch)
        await asyncio.wait_for(a.start(),3)
        assert s.status=='completed'
        assert len(b.of('AGENT_OBSERVE'))==2
        assert len(b.of('AGENT_EXECUTE'))==1
        assert s.verification_evidence
    asyncio.run(run())

def test_question_reply_once(monkeypatch):
    async def run():
        a,b,s,p=setup([decision('ASK_USER',question='Name?'),FILL,decision('COMPLETE')],monkeypatch)
        task=a.start()
        try:
            await until(lambda:b.of('TASK_QUESTION'))
            assert not b.of('AGENT_EXECUTE')
            a.add_user_message('Jane')
            await asyncio.wait_for(task,3)
            assert sum(m['text']=='Jane' for m in s.conversation)==1
        finally: a.stop()
    asyncio.run(run())

def test_correction_discards_inflight_decision(monkeypatch):
    async def run():
        entered=asyncio.Event(); release=asyncio.Event()
        async def old():
            entered.set(); await release.wait(); return FILL
        a,b,s,p=setup([old,decision('COMPLETE')],monkeypatch)
        task=a.start()
        try:
            await asyncio.wait_for(entered.wait(),1)
            a.add_user_message('Do not fill anything'); release.set()
            await asyncio.wait_for(task,3)
            assert not b.of('AGENT_EXECUTE'), 'Stale model decision dispatched after correction'
        finally: a.stop()
    asyncio.run(run())

def test_pause_blocks_inflight_decision(monkeypatch):
    async def run():
        entered=asyncio.Event(); release=asyncio.Event()
        async def old(): entered.set(); await release.wait(); return FILL
        a,b,s,p=setup([old,decision('COMPLETE')],monkeypatch); task=a.start()
        try:
            await asyncio.wait_for(entered.wait(),1); a.interrupt(InterruptionReason.USER_PAUSE); release.set()
            await asyncio.sleep(.05)
            assert not b.of('AGENT_EXECUTE'), 'Action dispatched while paused'
            a.resume(); await asyncio.wait_for(task,3)
        finally: a.stop(); await asyncio.gather(task,return_exceptions=True)
    asyncio.run(run())

def test_reject_approval_prevents_dispatch(monkeypatch):
    async def run():
        send=decision('ACT',action={'type':'click','ref':1,'observationId':'obs-test'},reason_summary='Submit form')
        a,b,s,p=setup([send,decision('FAIL',failure_reason='Rejected')],monkeypatch); task=a.start()
        try:
            await until(lambda:b.of('TASK_APPROVAL_REQUIRED')); assert not b.of('AGENT_EXECUTE')
            assert a.resolve_approval(False); await asyncio.wait_for(task,3)
            assert not b.of('AGENT_EXECUTE')
        finally: a.stop()
    asyncio.run(run())

def test_stop_during_reasoning(monkeypatch):
    async def run():
        entered=asyncio.Event()
        async def old(): entered.set(); await asyncio.Event().wait()
        a,b,s,p=setup([old],monkeypatch); task=a.start()
        await asyncio.wait_for(entered.wait(),1); a.stop(); await asyncio.gather(task,return_exceptions=True)
        assert s.status=='cancelled'; assert not b.of('AGENT_EXECUTE')
        assert b.of('TASK_CANCELLED'), 'UI never notified of cancellation'
    asyncio.run(run())

def test_failed_write_cannot_be_reported_success(monkeypatch):
    async def run():
        a,b,s,p=setup([FILL,decision('COMPLETE',reason_summary='Filled')],monkeypatch)
        b.result={'status':'failed','error':'disabled'}
        await asyncio.wait_for(a.start(),3)
        assert s.status!='completed', 'Unverified failed write reported completed'
    asyncio.run(run())

def test_lookalike_localhost_is_not_safe():
    assert is_consequential('click','Submit','http://localhost.example.test/form','Submit')

def test_compact_secret_redacted():
    secret='synthetic-secret-123'
    obs={'compact':f'[1] textbox API key val="{secret}"','structured':{'elements':[{'label':'API key','value':secret}]}}
    assert secret not in str(redact_observation(obs)), 'Secret survives in model-facing compact text'
