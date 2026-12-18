"""Offline regressions for no-copy live scans and independent dirty receipts."""
import json
from pathlib import Path
import runpy
import sys
from unittest.mock import Mock, patch

import pytest

from lifecycle import driver, minecraft_data, world_artifacts
from lifecycle.bedrock_update import BedrockUpdate


def fixture_world(tmp_path):
    world = tmp_path/'Java'; world.mkdir(); (world/'level.dat').touch()
    region = world/'region'; region.mkdir(); (region/'r.0.0.mca').write_bytes(b'region')
    root = world/'CinterForge'; output = root/'Worlds/Java'; output.mkdir(parents=True)
    (output/'Java.mcworld').touch(); (output/'Java.pff').touch()
    return world, region, root


def test_dirty_scan_only_stats_regions_and_ignores_metadata(tmp_path):
    world, region, root = fixture_world(tmp_path)
    (region/'.DS_Store').touch(); (world/'playerdata').mkdir(); (world/'playerdata/player.dat').touch()
    (root/'extra.mca').touch(); (region/'r.0.0.mca.backup').touch()
    with patch.object(Path, 'open', side_effect=AssertionError('dirty scan read file bytes')):
        inventory = world_artifacts.java_region_inventory(world)
    assert set(inventory) == {'region/r.0.0.mca'}
    (region/'r.0.0.mca').unlink()
    assert world_artifacts.java_region_inventory(world) == {}


def test_independent_dirty_receipts(tmp_path):
    world, region, root = fixture_world(tmp_path)
    receipt = {'source':str(world.resolve()), 'archive':'Java.mcworld','files':world_artifacts.java_region_inventory(world)}
    (root/'JavaSourceFiles.json').write_text(json.dumps(receipt))
    (root/'JavaMapSourceFiles.json').write_text(json.dumps(receipt))
    (world/'.DS_Store').touch(); (world/'playerdata').mkdir(); (world/'playerdata/player.dat').touch()
    assert not world_artifacts.java_regions_changed(world, 'Java')
    assert not world_artifacts.java_regions_changed(world, 'Java',map_only=True)
    (region/'r.0.0.mca').write_bytes(b'new region')
    assert world_artifacts.java_regions_changed(world, 'Java')
    assert world_artifacts.java_regions_changed(world, 'Java',map_only=True)
    receipt['files']=world_artifacts.java_region_inventory(world)
    (root/'JavaMapSourceFiles.json').write_text(json.dumps(receipt))
    assert not world_artifacts.java_regions_changed(world, 'Java',map_only=True)
    assert world_artifacts.java_regions_changed(world, 'Java')


@pytest.mark.parametrize('fails', [False, True])
def test_live_scan_always_restores_autosave(tmp_path, capsys, fails):
    with patch.dict(sys.modules, {'minecraft_data':minecraft_data, 'world_artifacts':world_artifacts}):
        module = runpy.run_path(str(driver.REPO/'data/java_server.py'))
    commands = []
    messages = {'save-off':'Automatic saving is now disabled','save-all flush':'Saved the game','save-on':'Automatic saving is now enabled'}
    class Console:
        def send(self, command): commands.append(command)
        def wait(self, predicate, timeout):
            assert predicate('[12:00:00] [Server thread/INFO]: ' + messages[commands[-1]])
    def scan():
        assert commands == ['save-all flush','save-off', 'save-all flush']
        if fails: raise OSError('scan failed')
    module['scan_live_world'](Console(), tmp_path/'world', 'a'*32, scan)
    assert commands == ['save-all flush','save-off','save-all flush','save-on','save-all flush']
    assert ('ERROR scan failed' if fails else 'OK') in capsys.readouterr().out


def sample(cpu):
    return {'cpu':{'percent':cpu},'memory':{'available':2*1024**3},'storage':{'available':8*1024**3}}


def test_load_hysteresis_and_modes():
    resources = Mock(); resources.snapshot.return_value = sample(35)
    update = BedrockUpdate(driver.REPO/'data/BedrockUpdate.json', resources, True, lambda _:None)
    assert update.capacity(starting=True)
    resources.snapshot.return_value = sample(60)
    assert not update.capacity(starting=True)
    assert update.capacity(starting=False)
    resources.snapshot.return_value = sample(90)
    assert not update.capacity(starting=False)
    update.begin('world',map_only=True)
    assert update.map_only and not update.cancel.is_set()
    update.force.set()
    update.begin('world',map_only=False)
    assert not update.map_only and not update.force.is_set()


def test_managed_java_conversion_never_stops_or_copies_world(tmp_path):
    world = tmp_path/'Java'; world.mkdir()
    manager = Mock(); manager._world_settings.return_value = {}
    control = driver.CraftMasterManagement('linux', tmp_path/'binary', tmp_path, manager)
    control.java_key = 'selected'
    row = {'id':'selected','path':str(world),'export':'Java','dimensions':['overworld'],'edition':'java'}
    with (patch.object(control, 'scan_running_java') as scan,
          patch.object(driver, 'verify_converted_world', return_value={'viewer':'map'}) as verify,
          patch.object(control, 'stop_java') as stop):
        assert control.convert_archive(row,map_only=True) == {'viewer':'map'}
    scan.assert_called_once_with(row,map_only=True,update=None)
    assert verify.call_args.kwargs['map_only']
    stop.assert_not_called()


def test_native_scan_failure_keeps_process_diagnostic(tmp_path, capsys):
    with patch.dict(sys.modules, {'minecraft_data':minecraft_data, 'world_artifacts':world_artifacts}):
        module = runpy.run_path(str(driver.REPO/'data/java_server.py'))
    world, region, root = fixture_world(tmp_path)
    data = tmp_path/'data'; data.mkdir()
    (data/'BedrockUpdate.json').write_text(json.dumps({'converter_nice': 0}))
    binary = tmp_path/'scanner'
    binary.write_text('#!/bin/sh\necho "Required CraftMaster assets missing" >&2\nexit 1\n')
    binary.chmod(0o755)
    with pytest.raises(RuntimeError, match='Native scan failed: exit 1: Required CraftMaster assets missing'):
        module['native_world_scan'](binary, data, world, False, lambda: False)
    assert 'Native scan: Required CraftMaster assets missing' in capsys.readouterr().out
    assert not (root/'JavaSourceFiles.json').exists()


def test_background_load_abort_pauses_without_retry(tmp_path, monkeypatch):
    from contextlib import nullcontext
    manager = Mock(); manager._world_settings.return_value = {}
    control = driver.CraftMasterManagement('linux', tmp_path/'binary', tmp_path, manager)
    control.java_key = 'selected'
    control.java_status = Mock(return_value='running')
    control.world = Mock(return_value={'id':'selected','path':str(tmp_path),'export':'Java'})
    resources = Mock(); resources.snapshot.return_value = sample(30)
    messages = []
    update = BedrockUpdate(driver.REPO/'data/BedrockUpdate.json', resources, True, messages.append, map_enabled=True)
    control.background_update = update
    def abort(*args, **kwargs):
        update.set_phase('waiting', 'Yielding and restoring Java autosaving: CPU 90% (limit 75%)')
        raise RuntimeError('Scan yielded to server load or cancellation')
    control.convert_and_resume = Mock(side_effect=abort)
    monkeypatch.setattr(driver, 'bedrock_host_lock', lambda *args: nullcontext())
    dirty = Mock(return_value=True)
    monkeypatch.setattr(world_artifacts, 'java_regions_changed', dirty)
    control.maybe_background_update(); update.worker.join(timeout=5)
    assert not update.worker.is_alive()
    assert update.phase == 'paused' and 'CPU 90%' in update.message
    for _ in range(10):
        update.next_check=0; control.maybe_background_update()
    assert control.convert_and_resume.call_count == 1
    assert dirty.call_count == 2
    assert len(messages) == 3
    update.resume()
    control.maybe_background_update(); update.worker.join(timeout=5)
    assert control.convert_and_resume.call_count == 2


def test_capacity_reason_identifies_actual_resource():
    resources=Mock(); resources.snapshot.return_value={'cpu':{'percent':82}, 'memory':{'available':128*1048576}, 'storage':None}
    update=BedrockUpdate(driver.REPO/'data/BedrockUpdate.json', resources, True, lambda _:None)
    reason=update.capacity_reason(starting=False)
    assert 'CPU 82%' in reason and 'available memory 128 MiB' in reason and 'free storage measurement unavailable' in reason
