"""Execution preflight: protocol doubles are NOT container boundary validation."""
import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from agentharness import isolation
from agentharness import cli
from agentharness.execution import DockerWorkBackend
from agentharness.tools import ToolFailure


@pytest.mark.parametrize("rid,level", [(0,"untrusted"),(4096,"low"),(8192,"medium"),
    (8448,"medium"),(12288,"high"),(16384,"system"),(None,"unknown")])
def test_integrity_rid_labels(rid, level):
    assert isolation.integrity_level(rid) == level


def test_native_process_integrity_is_read_only_and_bounded():
    result = isolation.process_integrity()
    assert result["level"] in {"not_applicable","unknown","untrusted","low","medium","high","system"}
    assert set(result) == {"platform", "level", "rid"}
    assert result["rid"] is None or type(result["rid"]) is int


@pytest.mark.parametrize("level,reason", [("low","docker_access_denied_low_integrity"),
    ("medium","docker_access_denied"),("unknown","docker_access_denied")])
def test_denied_is_not_reported_as_engine_missing(monkeypatch, level, reason):
    monkeypatch.setattr(isolation,"process_integrity",lambda:{"platform":"nt","level":level,"rid":4096 if level=="low" else None})
    monkeypatch.setattr(isolation.shutil,"which",lambda _:"docker.exe")
    monkeypatch.setenv("AGENTHARNESS_API_KEY","PRIVATE_SENTINEL")
    def run(args, **kw):
        assert "AGENTHARNESS_API_KEY" not in kw["env"]
        assert kw["shell"] is False
        return NS(returncode=1,stdout=b"",stderr=b"permission denied PRIVATE_SENTINEL")
    monkeypatch.setattr(isolation.subprocess,"run",run)
    result=isolation.isolation_status()
    assert result["reason"]==reason
    assert result["status"]=="BLOCKED" and not result["sandbox_execution_validated"]
    assert result["host_process"]["level"]==level
    assert "PRIVATE_SENTINEL" not in json.dumps(result)


def test_low_integrity_is_not_itself_proof_of_engine_failure(monkeypatch):
    monkeypatch.setattr(isolation,"process_integrity",lambda:{"platform":"nt","level":"low","rid":4096})
    monkeypatch.setattr(isolation.shutil,"which",lambda _:"docker.exe")
    monkeypatch.setattr(isolation.subprocess,"run",lambda *a,**k:NS(returncode=0,stdout=b"28.0",stderr=b""))
    result=isolation.isolation_status()
    assert result["engine_reachable"]
    assert result["reason"]=="sandbox_boundary_not_validated"
    assert not result["sandbox_execution_validated"]


def test_backend_preserves_access_diagnosis_without_raw_errors(monkeypatch):
    monkeypatch.setattr(isolation,"process_integrity",lambda:{"platform":"nt","level":"low","rid":4096})
    backend=DockerWorkBackend()
    monkeypatch.setattr("agentharness.execution.subprocess.run",lambda *a,**k:NS(returncode=1,stdout=b"",stderr=b"permission denied PRIVATE_SENTINEL"))
    with pytest.raises(ToolFailure) as caught:
        backend._metadata(["info"])
    assert caught.value.code=="isolation_unavailable"
    assert "low-integrity" in caught.value.message
    assert "PRIVATE_SENTINEL" not in caught.value.message


def test_work_check_reports_blocked_without_attempting_execution(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(cli,"root_dir",lambda:tmp_path)
    metadata={"reason":"docker_access_denied_low_integrity","engine_reachable":False,
              "host_process":{"platform":"nt","level":"low","rid":4096}}
    monkeypatch.setattr(isolation,"isolation_status",lambda:metadata)
    async def must_not_prepare(*a,**k):
        raise AssertionError("Cannot execute before metadata probe succeeds")
    monkeypatch.setattr(DockerWorkBackend,"prepare",must_not_prepare)
    assert cli.main(["work-check"])==2
    result=json.loads(capsys.readouterr().out)
    assert result["status"]=="BLOCKED"
    assert result["model_api"]=="NOT_RUN" and not result["execution_enabled"]
    report=Path(result["report_path"])
    assert report.is_relative_to(tmp_path/"tmp")
    assert json.loads(report.read_text("utf-8"))==result


def test_work_check_success_is_scoped_not_a_service_enable(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(cli,"root_dir",lambda:tmp_path)
    monkeypatch.setattr(isolation,"isolation_status",lambda:{"engine_reachable":True,"reason":"sandbox_boundary_not_validated"})
    async def prepare(self,root):
        assert Path(root).is_relative_to(tmp_path/"tmp")
        root.mkdir(parents=True)
        self.ready=True
        return {"validated":True,"image_id":"sha256:"+"a"*64}
    monkeypatch.setattr(DockerWorkBackend,"prepare",prepare)
    assert cli.main(["work-check"])==0
    result=json.loads(capsys.readouterr().out)
    assert result["status"]=="PASS"
    assert result["model_api"]=="NOT_RUN" and not result["execution_enabled"]
    assert result["boundary"]["validated"] is True
    assert "current process" in result["scope"]


def test_work_check_container_failure_is_not_pass(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(cli,"root_dir",lambda:tmp_path)
    monkeypatch.setattr(isolation,"isolation_status",lambda:{"engine_reachable":True,"reason":"sandbox_boundary_not_validated"})
    async def prepare(self,root):
        raise ToolFailure("isolation_unavailable","Fixed boundary probe failed")
    monkeypatch.setattr(DockerWorkBackend,"prepare",prepare)
    assert cli.main(["work-check"])==2
    result=json.loads(capsys.readouterr().out)
    assert result["status"]=="BLOCKED" and result["reason"]=="isolation_unavailable"
    assert not result["execution_enabled"]
