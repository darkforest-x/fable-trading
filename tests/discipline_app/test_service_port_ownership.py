"""Simulate launchd locally. No test starts or stops a service."""
import json
import sqlite3
import subprocess
import sys

import pytest

from yoyo.discipline_app.scripts import live_service, local_service


def fake_launchd(monkeypatch, folder, loaded):
    calls = []
    for module in (live_service, local_service):
        plist = folder / (module.LABEL + '.plist')
        plist.touch()
        monkeypatch.setattr(module, 'PLIST', plist)
        monkeypatch.setattr(module, 'RUNTIME', folder)

    def run(args, **kwargs):
        _, command, target, *_ = args
        label = target.rsplit('/', 1)[-1]
        calls.append((command, label))
        if command == 'bootout':
            loaded.remove(label)
        return subprocess.CompletedProcess(args, int(command == 'print' and label not in loaded), stdout='')

    monkeypatch.setattr(subprocess, 'run', run)
    monkeypatch.setattr(sys, 'argv', ['service', 'start'])
    return calls


@pytest.mark.parametrize('positions', [[], ['managed']])
def test_live_claims_port_only_after_checking_paper(monkeypatch, tmp_path, positions):
    calls = fake_launchd(monkeypatch, tmp_path, {live_service.LABEL, local_service.LABEL})
    with sqlite3.connect(tmp_path/'paper.sqlite3') as db:
        db.execute('CREATE TABLE state(id INTEGER, body TEXT)')
        db.execute('INSERT INTO state VALUES(1, ?)', (json.dumps(dict(positions=positions, pending=[])),))
    if positions:
        with pytest.raises(SystemExit):
            live_service.main()
        assert all(command == 'print' for command, _ in calls)
    else:
        assert live_service.main() == 0
        assert [command for command, _ in calls if command != 'print'] == ['bootout', 'disable']
        assert all(label == local_service.LABEL for command, label in calls if command != 'print')


@pytest.mark.parametrize('has_live', [True, False])
def test_explicit_paper_start_checks_live_owner(monkeypatch, tmp_path, has_live):
    calls = fake_launchd(monkeypatch, tmp_path, {live_service.LABEL} if has_live else set())
    monkeypatch.setattr(sys, 'platform', 'darwin')
    if has_live:
        with pytest.raises(SystemExit):
            local_service.main()
        assert all(command == 'print' for command, _ in calls)
    else:
        assert local_service.main() == 0
        assert [command for command, _ in calls if command != 'print'] == ['enable', 'bootstrap']
