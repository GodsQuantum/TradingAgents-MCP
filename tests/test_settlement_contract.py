"""Offline tests for the existing nine-tool contract.

All jobs and memory below are synthetic; no provider, broker or live data.
"""
import asyncio
import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

with tempfile.TemporaryDirectory() as bootstrap:
    old=os.environ.get("TRADINGAGENTS_DATA_DIR")
    os.environ["TRADINGAGENTS_DATA_DIR"]=bootstrap
    spec=importlib.util.spec_from_file_location("candidate_server",Path(os.environ.get("TRADINGAGENTS_TEST_SERVER",str(Path(__file__).resolve().parents[1]/"server.py"))))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    if old is None:os.environ.pop("TRADINGAGENTS_DATA_DIR",None)
    else:os.environ["TRADINGAGENTS_DATA_DIR"]=old

class SettlementContract(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for name in ("jobs","memory","results"):(self.root/name).mkdir()
        for key,value in (("DATA",self.root),("JOBS",self.root/"jobs"),("RESULTS",self.root/"results")):
            p=patch.object(m,key,value);p.start();self.addCleanup(p.stop)
        self.mem=self.root/"memory"/"paperfund_memory.md"
        self.general=self.root/"memory"/"trading_memory.md"
    def entry(self,day):
        return f"[{day.isoformat()} | FIXTURE | HOLD | pending]\n\nDECISION:\nSynthetic fixture."
    def fixture_job(self,scope="paperfund",summary=None):
        jid="a"*32;root=m.JOBS/jid;root.mkdir()
        spec={"job_id":jid,"kind":"settlement","params":{"memory_scope":scope},
              "result_file":str(root/"result.json"),"created_at":"2026-01-01T10:00:00Z"}
        m._atomic_json(root/"spec.json",spec)
        m._atomic_json(root/"job.json",{**spec,"status":"running","pid":999999})
        m._atomic_json(root/"result.json",{"job_id":jid,"status":"completed",
                        "finished_at":"2026-01-01T10:00:01Z","summary":summary or {"settled":2,"failed":0}})
        return jid,root
    def test_empty_paper_scope_does_not_read_general_or_spawn(self):
        self.general.write_text("invalid unrelated memory")
        with patch.object(m.subprocess,"Popen") as spawn:
            r=m.tradingagents_start_settlement("paperfund")
            self.assertEqual(r["status"],"no_work")
            self.assertEqual((r["memory_scope"],r["entries"],r["pending"],r["potentially_due"]),("paperfund",0,0,0))
            spawn.assert_not_called()
        self.assertEqual(list(m.JOBS.glob("*/spec.json")),[])
        self.assertEqual(self.general.read_text(),"invalid unrelated memory")
    def test_recent_pending_cannot_be_due(self):
        today=dt.datetime.now(dt.timezone.utc).date()
        self.mem.write_text(self.entry(today))
        before=self.mem.read_bytes()
        with patch.object(m.subprocess,"Popen") as spawn:
            r=m.tradingagents_start_settlement("paperfund")
            self.assertEqual((r["pending"],r["potentially_due"]),(1,0))
            self.assertFalse(r["market_maturity_verified"])
            spawn.assert_not_called()
        self.assertEqual(self.mem.read_bytes(),before)
    def test_old_pending_is_not_certified_due(self):
        self.mem.write_text(self.entry(dt.datetime.now(dt.timezone.utc).date()-dt.timedelta(days=30)))
        r=m._settlement_candidates("paperfund")
        self.assertEqual(r["potentially_due"],1)
        self.assertFalse(r["market_maturity_verified"])
    def test_unparsed_memory_fails_closed(self):
        self.mem.write_text("bad block")
        with patch.object(m.subprocess,"Popen") as spawn:
            with self.assertRaises(ValueError):m.tradingagents_start_settlement("paperfund")
            spawn.assert_not_called()
    def test_scoped_completion_counts_and_wait_no_metadata_write(self):
        jid,root=self.fixture_job()
        before={p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in root.iterdir()}
        a=m.tradingagents_get_job(jid)
        self.assertEqual(a["memory_scope"],"paperfund")
        self.assertEqual(a["result"]["settlement"],{"settled":2,"failed":0})
        r=asyncio.run(m.tradingagents_wait_job(jid,max_wait_seconds=0))
        self.assertTrue(r["terminal"]);self.assertEqual(r["memory_scope"],"paperfund")
        m.tradingagents_list_jobs()
        self.assertEqual(before,{p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in root.iterdir()})
    def test_scope_and_job_mismatch_rejected(self):
        jid,root=self.fixture_job()
        p=root/"spec.json";v=json.loads(p.read_text());v["params"]["memory_scope"]="general";m._atomic_json(p,v)
        with self.assertRaises(ValueError):m.tradingagents_get_job(jid)
    def test_wrong_result_identity_rejected(self):
        jid,root=self.fixture_job()
        p=root/"result.json";v=json.loads(p.read_text());v["job_id"]="b"*32;m._atomic_json(p,v)
        with self.assertRaises(ValueError):m.tradingagents_get_job(jid)
    def test_failed_counter_not_hidden(self):
        jid,_=self.fixture_job(summary={"settled":1,"failed":2})
        self.assertEqual(m.tradingagents_get_job(jid)["result"]["settlement"]["failed"],2)
    def test_malformed_counter_rejected(self):
        jid,_=self.fixture_job(summary={"settled":True,"failed":0})
        with self.assertRaises(ValueError):m.tradingagents_get_job(jid)

    def test_launch_intent_before_spawn_and_no_concurrent_duplicate(self):
        from concurrent.futures import ThreadPoolExecutor
        from types import SimpleNamespace
        self.mem.write_text(self.entry(dt.datetime.now(dt.timezone.utc).date()-dt.timedelta(days=30)))
        def spawn(*args,**kwargs):
            files=list(m.JOBS.glob("*/job.json"))
            self.assertEqual(len(files),1)
            job=json.loads(files[0].read_text())
            self.assertEqual(job["status"],"starting")
            self.assertIsNone(job["pid"])
            return SimpleNamespace(pid=12345)
        with patch.object(m.subprocess,"Popen",side_effect=spawn) as call, patch.object(m,"_pid_alive",return_value=True):
            with ThreadPoolExecutor(max_workers=2) as pool:
                rows=list(pool.map(lambda _:m.tradingagents_start_settlement("paperfund"),range(2)))
        self.assertEqual(call.call_count,1)
        self.assertEqual(sum(r["accepted"] is True for r in rows),1)
        self.assertEqual(len(list(m.JOBS.glob("*/spec.json"))),1)
    def test_uncertain_start_blocks_new_launch(self):
        jid,root=self.fixture_job()
        (root/"result.json").unlink()
        p=root/"job.json";v=json.loads(p.read_text());v.update(status="starting",pid=None);m._atomic_json(p,v)
        with patch.object(m.subprocess,"Popen") as spawn:
            r=m.tradingagents_start_settlement("paperfund")
            self.assertFalse(r["accepted"]);self.assertEqual(r["active_job_id"],jid)
            spawn.assert_not_called()
        r=asyncio.run(m.tradingagents_wait_job(jid,max_wait_seconds=0))
        self.assertFalse(r["terminal"])
    def test_spawn_failure_has_exact_terminal_receipt(self):
        self.mem.write_text(self.entry(dt.datetime.now(dt.timezone.utc).date()-dt.timedelta(days=30)))
        with patch.object(m.subprocess,"Popen",side_effect=OSError("synthetic")):
            with self.assertRaises(OSError):m.tradingagents_start_settlement("paperfund")
        files=list(m.JOBS.glob("*/job.json"));self.assertEqual(len(files),1)
        r=m.tradingagents_get_job(files[0].parent.name)
        self.assertEqual(r["status"],"failed");self.assertEqual(r["memory_scope"],"paperfund")
        self.assertIsNone(m._active_job())

if __name__=="__main__":unittest.main(verbosity=2)
