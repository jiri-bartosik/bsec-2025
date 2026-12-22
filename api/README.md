# Risk locations API (BSEC 2025)

FastAPI service that answers "I drive through Brno on a given day: where should I be careful, and of what?"
from the PostGIS database filled by `db/load.py`. In Docker it also serves the map (`frontend/app/`) at `/`.
See the [main README](../README.md) for setup.

```bash
pip install -r requirements.txt
uvicorn main:app --reload   # reads DB_* from ../.env, docs at http://localhost:8000/docs
```

| Endpoint | Returns |
| --- | --- |
| `/heatmap` | GeoJSON points: `injury_accidents` summed on a 50 m grid |
| `/clusters` | GeoJSON polygons with accident and injury counts and `rank_percent`; filters `cluster_id`, `min_accidents` |
| `/clusters/{cluster_id}` | What to look out for there: causes, types of collision, busiest hours, weekend share |
| `/day?date=YYYY-MM-DD` | `factor`: injury accidents on such a day relative to the average day, and the weather; from 2010-01-01 to a year ahead |
| `/health` | 200 when the database answers, 503 otherwise |

- Risk is measured by **injury accidents** (at least one injury or death). `accidents` counts all of them.
- `rank_percent` 2.0 means among the top 2% of clusters; null for clusters without an injury accident.
- `factor` is weekday × month for the whole city. It says how careful to be that day, not where.
- Causes and collisions need at least 5 injury accidents (otherwise empty), the times at least 20 (otherwise null).
- The forecast comes from [Open-Meteo](https://open-meteo.com/) (CC BY 4.0, no key, 16 days). Without it the
  weather is `unknown` and everything else works.

Parameters out of range return 422, an unknown cluster 404. When the database is down, too slow or not loaded,
the endpoints return 503 with a JSON `detail`.

Tests and linting (`requirements-dev.txt` and `db/requirements.txt` are needed too; the tests create and
drop their own temporary database on the `DB_*` server):

```bash
pytest
ruff check . && ruff format --check .
```
