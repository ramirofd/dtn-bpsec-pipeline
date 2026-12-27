"""Repeat the IP220 sweeps on the full plan with the previous absolute limits."""

from __future__ import annotations

import json
from pathlib import Path
from time import strftime

import gurobipy as gp
import pandas as pd

from models import model6_max_connectivity_then_routes as model6
from models import model7_max_min_then_routes as model7
from modules.domain import Scenario
from modules.network.contact_plans.json_reader import JsonContactPlanReader
from modules.network.topology import Topology
from pipelines.catalogs import RouteCatalog
from pipelines.routing import CGRIonYenRouting, RoutingBatchRequest
from pipelines.simulation import RouteAnnotationStage, RoutingStage
from pipelines.activation import gateway_requirements
from models.common.gateway_budgets import resource_universe

DIR = Path(__file__).resolve().parent
INPUT_DIR = DIR / "results_models_6_7_ip220"
OUTPUT_DIR = DIR / "full_plan_results"
# Distinct gateways and key scopes in the original catalogs, by K.
PREVIOUS_LIMITS = {1: (41, 111), 3: (63, 133), 5: (72, 139), 10: (83, 139)}
MODELS = {"M6": model6, "M7": model7}


def verified_catalogs():
    """Rebuild the catalog and verify route order, contacts, gateways and key scopes."""
    networks = {r["id"]: frozenset(r["nodes"])
             for r in json.loads((DIR / "topology.json").read_text())["networks"]}
    networks[2000] = frozenset({220})
    top = Topology({n: d for d, ns in networks.items() for n in ns}, networks)
    contacts = JsonContactPlanReader().parse((DIR / "contact_plan_ip220_ion_yen.json").read_text())
    pairs = tuple(p for j in range(1, 41) for p in ((j, 220), (220, j)))
    base = Scenario(top, contacts, pairs)
    routes = RoutingStage(CGRIonYenRouting(max_routes=10)).compute(
        RoutingBatchRequest(base, curr_time=0, num_routes=10))
    data = pd.read_csv(INPUT_DIR / "M6_catalog.csv.gz")
    contact_index = {c: i for i, c in enumerate(base.contacts)}
    for k in (10, 5):
        cat = RouteCatalog(base, {r: v for r, v in routes.by_id.items() if r.candidate_id <= k})
        ann = RouteAnnotationStage().annotate(cat)
        gw = gateway_requirements(ann, network_id=1000, all_crossings=True)
        problem, _, _ = resource_universe(ann, transit_network_id=1000, all_crossings=True)
        for i, (ref, f) in enumerate(zip(cat.by_id, data.loc[data.K.eq(k)].itertuples(), strict=True)):
            assert (ref.pair, ref.candidate_id, i) == ((f.source, f.destination), f.rank, f.id)
            assert [contact_index[c] for c in cat.by_id[ref].contacts] == json.loads(f.contacts)
            assert sorted(gw[ref]) == json.loads(f.gateways)
            assert sorted(map(str, problem.requirements[ref].required_key_scopes)) == json.loads(f.scopes)
        yield k, ann


def solve_sweep(env, model, ann, k):
    """Vary the integer bounds while keeping the objective and resource activation fixed."""
    g0, s0 = PREVIOUS_LIMITS[k]
    refs = list(ann.routes.by_id)
    rows = []
    with gp.Model(env=env) as m:
        b = MODELS[model].build(m, ann, transit_network_id=1000, all_crossings=True)
        m.update()
        for s in range(0, 101, 10):
            b.key_constraint.RHS = s * s0 // 100
            for g in range(0, 101, 10):
                b.sweep_constraint.RHS = g * g0 // 100
                m.optimize()
                assert m.Status == gp.GRB.OPTIMAL
                ids = [i for i, r in enumerate(refs) if b.activation.route_vars[r].X > .5]
                rows.append((model, k, g, s, g*g0//100, s*s0//100, json.dumps(ids), m.ObjVal))
            print(strftime("%H:%M:%S"), model, k, s, flush=True)
    return pd.DataFrame(rows, columns=["model", "K", "GW", "S", "gateway_limit", "scope_limit", "ids", "objective"])


def run():
    fingerprint = pd.read_csv(INPUT_DIR / "M6_sweep.csv").fingerprint.unique().item()
    OUTPUT_DIR.mkdir(exist_ok=True)
    with gp.Env(params={"OutputFlag": 0, "Threads": 2}) as env:
        for k, ann in verified_catalogs():
            for model in MODELS:
                data = solve_sweep(env, model, ann, k)
                data.assign(fingerprint=fingerprint).to_csv(OUTPUT_DIR / f"{model}_K{k}_previous_limits.csv.gz", index=False)


if __name__ == "__main__":
    run()
