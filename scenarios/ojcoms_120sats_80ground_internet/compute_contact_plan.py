"""Compute the native Geometric JSON with the installed CPD Python environment."""
from pathlib import Path
import hashlib
import json
from cpd import Ephemeris, compute_contacts, load_scenario

if __name__ == '__main__':
    directory = Path(__file__).resolve().parent
    scenario = load_scenario(directory / 'scenario.yaml')
    assert not scenario.light_time, 'scenario.yaml must declare light-time: false'
    problems = scenario.validate_references()
    if problems:
        raise ValueError(problems)
    print('Computing Geometric contacts for the full 72-hour scenario; no FCP.', flush=True)
    plan = compute_contacts(scenario, Ephemeris.build(scenario), light_time=False, refine=True)
    assert plan.access_mode == 'true' and plan.design_method is None
    native = directory / 'cpd_plan.json'
    temporary = native.with_suffix('.tmp')
    temporary.write_text(plan.model_dump_json(indent=2))
    temporary.replace(native)
    validation_file = directory / 'validation.json'
    validation = json.loads(validation_file.read_text())
    validation.update(contact_plan_computed=True, pending_geometric_json=False,
                      scenario_sha256=hashlib.sha256((directory/'scenario.yaml').read_bytes()).hexdigest())
    validation['active_contact_plan'] = {
        'source': native.name,
        'source_sha256': hashlib.sha256(native.read_bytes()).hexdigest(),
        'access_mode': plan.access_mode,
        'fcp_applied': False,
        'physical_contacts': len(plan.contacts),
    }
    validation_file.write_text(json.dumps(validation, indent=2)+'\n')
    print(f'Saved {len(plan.contacts)} physical contacts in {native}', flush=True)
