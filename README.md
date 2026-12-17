# FloodSmart: Flood-Risk Review on Miami-Dade Open Data

**Question:** Which code violations and building permits sit in high-risk FEMA flood zones?

**Result:** In the Brownsville study area, **1,581 of 2,727 violations (58%)** were in high-risk zones (AE 1,415; AH 166).

A hands-on project built to learn the tools used for county GIS application development: ArcGIS Online, QGIS, Python, SQL, C# and Azure DevOps.

![QGIS flood zones and violations](images/FloodSmart_1_qgis_flood_zones_violations.png)

## What I built

| Step | Tool | What I did |
|---|---|---|
| Map | ArcGIS Online | Added county flood zone and violation services by URL; styled by risk, filtered, configured pop-ups |
| Analysis | QGIS | Projected to Florida State Plane East (EPSG 2236), repaired invalid geometry, spatial joins, buffers, a coded review field |
| Automation | Python (requests, geopandas) | Pulled 4 layers from the county's ArcGIS REST services, paging past the 2,000-record limit; joined permits to parcels by folio |
| Querying | SQL (SQLite) | Counts by zone and permit types in high-risk areas; found and fixed a folio padding bug |
| Cross-check | C# / .NET | HttpClient, async/await and LINQ against the same REST service: same 2,727 violations |
| Delivery | Azure DevOps | User stories and bugs, branch policies, pull requests, a YAML pipeline with tests and an approved deploy to a test environment |

## Data flow

County ArcGIS REST services → `floodsmart.py` (page, repair geometry, spatial join, flag high risk) → SQLite → SQL analysis

## Bug worth mentioning

A join from violations to permits returned **0 rows**. Violation folio values were padded to 15 characters, while permits used 13. Fixed by stripping whitespace on load (Bug 7), and later restored a line the fix had overwritten (Bug 9). Lesson: always read the full diff.

![SQL violations by zone](images/FloodSmart_5_sql_violations_by_zone.png)

## Azure DevOps workflow

Story or bug → branch → pull request (linked work item, reviewer, passing build) → merge → pipeline: Build (pytest, artifact) → Deploy to Test (approval).

![Azure Boards](images/FloodSmart_2_azure_boards.png)
![Pull request for Bug 7](images/FloodSmart_3_pull_request_bug7.png)
![Pipeline](images/FloodSmart_4_pipeline_build_deploy.png)

## Run it

```
pip install -r requirements.txt
python floodsmart.py
pytest
```

## Files

- `floodsmart.py`: download, clean, join and save
- `test_floodsmart.py`: unit tests
- `azure-pipelines.yml`: multi-stage CI/CD pipeline
- `requirements.txt`: dependencies

*Data: Miami-Dade County Open Data Hub. Independent learning project, not production work.*

Author: Sanika Prashant Deshmukh
