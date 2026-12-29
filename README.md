# BPSec Keys

This repository contains experiments on Contact Graph Routing (CGR), BPSec
protection and key allocation in delay-tolerant networks (DTNs). The
[pipeline guide](docs/pipeline_usage.ipynb) walks through scenario setup, route
generation, protection policies and route selection.

## Optimization models

| Model | Objective | Main constraint |
|---|---|---|
| [1](models/model1_max_routes.py) | Maximize the number of enabled routes | Key budget |
| [2](models/model2_min_keys.py) | Minimize the number of distinct keys | Target connectivity |
| [3](models/model3_min_keys_full_connectivity.py) | Minimize the number of distinct keys | At least one route per pair |
| [4](models/model4_max_connectivity_under_budget.py) | Maximize the number of connected pairs | Key budget |
| [5](models/model5_min_max_keys_per_node.py) | Minimize the largest key inventory at any node | Target connectivity |
| [6](models/model6_max_connectivity_then_routes.py) | Maximize connected pairs, then total routes | Gateway and key budgets |
| [7](models/model7_max_min_then_routes.py) | Maximize the minimum number of routes per pair, then total routes | Gateway and key budgets |

## Setup and tests

Use Python 3.13 and select the same environment in your notebook editor. Solving
the optimization problems requires a Gurobi license that supports the model size.
Run these commands from the repository root.

```bash
python -m pip install -r requirements-notebooks.txt
python -m unittest discover -s tests
```

## Reference scenarios

- The [basic example](scenarios/basic/results.ipynb) introduces routes, key
  inventories and the first optimization models.
- [WiSEE, four polar planes](scenarios/wisee_four_planes_polar/four_planes.ipynb)
  uses Model 2 to compare protection schemes at different connectivity levels.
  For each selected route, data-at-rest exposure measures the percentage of
  intermediate nodes that participate in protection operations. Each node
  counts once per route. The mean gives equal weight to each route with at
  least one intermediate node. It excludes direct routes and returns `NaN`
  if none qualify. Both the exposure curve and the trade-off plot use this
  calculation. Figure export is disabled by default.

Run the guide, the basic example and WiSEE in separate kernels with the command
below. Add `--write` to update the outputs stored in the notebooks.

```bash
python scripts/validate_notebooks.py --output-dir /tmp/bpsec-notebooks
```

## OJ-COMS · Connectivity and fairness in IP220

The [scenario](scenarios/ojcoms_120sats_80ground_internet/) spans 72 hours and
includes 120 satellites and 80 ground stations. The 40 stations with Internet
access form a single logical node, 220. Each of the other 40 stations requests
communication with node 220 in both directions, giving 80 ordered pairs.

1. [Model 6 · Connectivity and routes](scenarios/ojcoms_120sats_80ground_internet/model6_max_connectivity_then_routes_ip220_ion_yen.ipynb)
   maximizes the number of pairs with at least one route. It breaks ties by
   maximizing the total number of temporal routes.
2. [Model 7 · Minimum routes per pair and total routes](scenarios/ojcoms_120sats_80ground_internet/model7_max_min_then_routes_ip220_ion_yen.ipynb)
   takes the minimum over all 80 pairs. If any pair remains unserved, the
   minimum is zero and the secondary objective maximizes total routes.
   The notebook compares both models using the same catalogs and budgets.

### Reproduce the paper figures and tables

Run [Figures 4–8 and Tables 2–7](scenarios/ojcoms_120sats_80ground_internet/paper_figures_ip220.ipynb)
from top to bottom using the saved IP220 results and `topology.json`. The paper
calls M6 **Model 1** and M7 **Model 2**. After setup, you can rerun any figure
or table independently without Gurobi or the manuscript. Table 7 uses the
solver times recorded in the two `*_sweep.csv` files.

Both exports are off by default. Output paths are relative to the scenario.

- `GUARDAR_FIGURAS = True` writes the PDFs and the TikZ source for Figure 7 to `build/paper_figures/`.
- `GUARDAR_TABLAS = True` writes the LaTeX `tabular*` blocks to `build/paper_tables/`.

### Read the saved results

You can inspect the [reference results](scenarios/ojcoms_120sats_80ground_internet/results_models_6_7_ip220/)
without running Gurobi. Models 6 and 7 each have 484 solutions, one for each combination
of 11 gateway budgets, 11 key budgets and four candidate limits (K = 1, 5, 10, 20).

| Files for each model | Contents |
|---|---|
| `M6_sweep.csv` or `M7_sweep.csv` | Metrics, resource limits and usage, runtimes and solver status |
| `*_catalog.csv.gz` | Node path, contact sequence, gateways and key scopes for each candidate |
| `*_selection.csv.gz` | Selected route IDs for each combination of K and budgets |
| `*_summary_by_K.csv` | Model size and runtime statistics by K |

To reconstruct a selection, look up each ID in the catalog for the same model
and K. Contact indices start at zero in the logical IP220 plan. Rerunning
Model 6 or 7 updates only that model's four files. The combined tables
`model_size_and_runtime_by_K.csv`, `runtime_by_budget.csv` and
`rates_by_class.csv` summarize an earlier run. Use the per-model sweeps
for the timings in Table 7.

The fingerprint includes the source code. Runtimes and fingerprints can
change between runs even when the selected routes are identical.

### Repeat the optimization

Run Model 6 first, then Model 7. Each notebook reads `cpd_plan.json` and
`topology.json`. It generates the local logical plan if missing and checks its
contents if present. Model 7 reuses the Model 6 sweep when the fingerprints
match. Otherwise it solves Model 6 again for the comparison.

- [CGR–Yen](modules/network/cgr/ion_yen.py) follows ION's enumeration and
  excludes routes that revisit nodes. Two routes with the same node path and
  different contact sequences count as distinct temporal routes.
- The notebooks set `all_crossings=True` and `symmetric_keys=False`. They
  account for every entry into and exit from the satellite domain and use
  directional Edge-by-Edge key scopes. A shared resource counts once.
- The secondary term adds at most 0.1 to the objective. The notebooks count
  temporal twins after optimization. The retained plan contains the union of
  contacts on selected routes. The experiment does not simulate bundle delivery.

The optional [budget check](scenarios/ojcoms_120sats_80ground_internet/check_ip220_budgets.py)
uses the generated logical plan and the Model 6 catalog. It repeats the sweeps
for K = 10 and 5 with the earlier absolute resource limits and writes separate
files to `full_plan_results/`.

### Regenerate the physical plan (optional)

The repository includes the native geometric plan from
[CPD](https://gitlab.inria.fr/jfraire/contact-plan-designer) without FCP.
To regenerate it from `scenario.yaml`, use a CPD environment at revision
`e847f046d350dbf4cbbf4939282b740b279f2276` and run
[compute_contact_plan.py](scenarios/ojcoms_120sats_80ground_internet/compute_contact_plan.py).
This replaces `cpd_plan.json` and updates `validation.json`.
