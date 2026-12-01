"""Load-aware conversion control. Never suspend the game servers or save capture."""
from __future__ import annotations

import json
from pathlib import Path
import threading


class BedrockUpdate:
    def __init__(self, configuration: Path, resources, enabled, report, *, map_enabled=None):
        self.policy = json.loads(configuration.read_text('utf-8'))
        if not 0 <= self.policy['start_cpu_percent'] < self.policy['pause_cpu_percent'] <= 100:
            raise ValueError('Invalid Bedrock update CPU thresholds')
        for key in ('check_interval_seconds', 'sample_interval_seconds',
                    'minimum_available_memory_mib', 'minimum_free_storage_mib'):
            if not isinstance(self.policy[key], (int, float)) or self.policy[key] <= 0:
                raise ValueError('Invalid Bedrock update setting: ' + key)
        self.resources = resources
        self.report = report
        self.supported = True
        self.enabled = self.supported and (self.policy['enabled'] if enabled is None else bool(enabled))
        self.map_enabled = bool(self.policy['map_enabled'] if map_enabled is None else map_enabled)
        self.force = threading.Event()
        self.cancel = threading.Event()
        self.worker = None
        self.world_id = None
        self.phase = 'idle'
        self.message = ''
        self.next_check = 0.0
        self.map_only = False

    def state(self):
        return {'enabled': self.enabled, 'map_enabled':self.map_enabled, 'supported': self.supported,
                'world': self.world_id, 'phase': self.phase, 'message': self.message,
                'start_cpu_percent': self.policy['start_cpu_percent'],
                'pause_cpu_percent': self.policy['pause_cpu_percent']}

    def set_phase(self, phase, message):
        if (phase, message) != (self.phase, self.message):
            self.phase, self.message = phase, message
            self.report('Bedrock update: ' + message)

    def capacity(self, *, starting):
        sample = self.resources.snapshot()
        cpu = (sample.get('cpu') or {}).get('percent')
        available = (sample.get('memory') or {}).get('available')
        storage = (sample.get('storage') or {}).get('available')
        threshold = self.policy['start_cpu_percent' if starting else 'pause_cpu_percent']
        return (cpu is not None and cpu < threshold and available is not None
                and available >= self.policy['minimum_available_memory_mib'] * 1048576
                and storage is not None and storage >= self.policy['minimum_free_storage_mib'] * 1048576)

    def begin(self, world_id, *, map_only=False):
        self.world_id = world_id
        self.force.clear()
        self.cancel.clear()
        self.map_only = map_only
        self.set_phase('scanning', 'Updating Atlas from Java regions' if map_only else 'Converting changed Java regions for Bedrock')
