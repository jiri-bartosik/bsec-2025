# Risk locations on Brno's roads

[![CI](https://github.com/jiri-bartosik/bsec-2025/actions/workflows/ci.yml/badge.svg)](https://github.com/jiri-bartosik/bsec-2025/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB)
![Vue 3](https://img.shields.io/badge/vue-3-42b883)

**You are going to drive through Brno on a given day: where should you be careful, and of what?** The app detects and
predicts risk locations from 34,802 road accidents of 2010–2023. Pick the date of travel, look at the heatmap and
click a place to see what typically happens there. It does not predict individual accidents.

Built by team *Kachničky* (Jiří Bartošík, Robert Blažek, Jan Šik, Martin Kmeť), FIT VUT Brno, at the BSEC 2025
hackathon (category "Analyse it"), where we won first place, then reworked into a tested end-to-end system.
Slides from the hackathon: [`docs/presentation.pdf`](docs/presentation.pdf).

<p align="center">
  <img src="assets/app.png" alt="Heatmap of accidents with an injury in Brno for a chosen date of travel" width="49%">
  <img src="assets/app-place.png" alt="Detail of a clicked place: rank, typical collisions, causes and busiest hours" width="49%">
</p>
<p align="center"><sub>The app (in Czech): the heatmap for a chosen day and the detail of a clicked place.</sub></p>

## What it does

- **Heatmap of risk locations.** It shows accidents in which someone was injured or killed. 37% of all accidents are
  scratches on parked cars, which hide the places that matter to a driver.
- **Date of travel.** The heat grows or fades with the weekday and month, on the same scale for every date. One
  sentence says how the day compares with an average one; the weather forecast is shown as information.
- **What to watch for.** A clicked place shows its rank in the city, typical collisions and causes, pedestrians hit, and
  the hours when most of these accidents happen.

Separate from the app, `analysis/` ranks road segments by accident severity per kilometre driven, and holds a notebook with
statistics.

## Results

Everything is fitted on 2010–2019 and tested on the 2,543 accidents with an injury of 2020–2023
(`python analysis/evaluate_risk_locations.py`).

**Where: past accidents predict risk locations.** The city is divided into 150 m squares, ranked by past accidents:

| Top squares | Area | Later accidents inside | Random squares* | Best possible** |
| --- | --- | --- | --- | --- |
| 50 | 1.1 km² | 14.0% | 2.1% | 17.7% |
| 100 | 2.3 km² | 22.1% | 4.2% | 27.8% |
| 250 | 5.6 km² | 36.8% | 10.6% | 47.7% |
| 500 | 11.3 km² | **52.5%** | 21.2% | 68.1% |

\* the same number of squares picked at random among those with any such accident in 2010–2019.<br>
\*\* squares chosen with knowledge of the 2020–2023 accidents.

**When: weekday and month tell calm days from busy ones.** Days predicted as busy had 2.5 accidents with an injury,
calm ones 1.1. Public holidays count as Sundays.

**What did not help, and is therefore not in the app:**

- **Different places for different dates.** Weekend, seasonal and hourly profiles of places and districts did not rank
  later accidents better, so the date changes the level of risk, not the places.
- **Rain.** It added no accuracy on 2020–2022.

**What else the data shows** (all accidents):

- **Weekday matters most.** 7.7 accidents per working day, 4.6 per weekend day (−41%).
- **Rain matters little.** 3% more accidents on days with any rain than on dry days.
- **June is the worst month** (7.8 a day); January to March are the calmest (6.0–6.2).
- **The most dangerous segments for their traffic** are mostly short streets in the city centre. 514 of 589
  segments are ranked; the rest are too short or have too few accidents.

## How it works

```mermaid
flowchart LR
    A[Accidents and traffic<br/>data.brno.cz] --> D[data/download.py]
    D --> L[db/load.py<br/>k-means clusters] --> P[(PostGIS)]
    P --> API[FastAPI] --> F[Vue map]
    O[Open-Meteo<br/>forecast] --> API
    P --> E[export] --> N[Evaluation<br/>and notebook]
    D --> R[dangerous_roads.py] --> M[Map of dangerous roads]
    subgraph docker [One Docker image]
        API
        F
    end
```

- **Place:** accidents are grouped into 1,000 areas (k-means in metres), ranked by accidents with an injury.
- **Day:** accidents with an injury per calendar day of that weekday and month, relative to the average day.
  Public holidays count as Sundays.

**The danger index** of a road segment (`analysis/dangerous_roads.py`) is the severity of its accidents (death 10,
serious injury 5, light injury 1, damage only 0.1, plus up to 1 for damage) per million vehicle-kilometres driven in
2010–2023. Each accident counts once, for the nearest segment within 50 m.

<p align="center"><img src="assets/dangerous-roads.png" alt="Map of the most dangerous road segments in Brno" width="60%"></p>

## Quick start

Requires Docker and Python 3.12+ (for loading the data).

```bash
cp .env.example .env                        # local defaults; optional key for Mapy.com base maps
docker compose up -d --build                # database and app

python -m venv .venv && . .venv/bin/activate
pip install -r db/requirements.txt
python data/download.py                     # source data into data/, about 1 minute
python db/load.py traffic   data/intenzita.geojson
python db/load.py accidents data/nehody.geojson
python db/load.py weather   analysis/weather_data.xlsx
python db/load.py clusters                  # run again after every reload of the accidents
```

The app is at **http://localhost:8000**, the API documentation at http://localhost:8000/docs.

<details>
<summary><b>Development and analysis</b></summary>

```bash
cd api && pip install -r requirements.txt && uvicorn main:app --reload     # API on :8000
cd frontend/app && npm ci && npm run dev                                   # map on :5173, needs Node 20+
```

```bash
pip install -r analysis/requirements.txt
python analysis/evaluate_risk_locations.py  # the results above
python analysis/dangerous_roads.py          # map, CSV and GeoJSON in analysis/output/
python db/export_cleaned_data.py            # -> analysis/cleaned_data.csv.gz, needs the loaded database
jupyter lab analysis/accident_statistics.ipynb
```

</details>

## API

| Endpoint | Returns |
| --- | --- |
| `GET /heatmap` | Accidents with an injury as points, aggregated to 50 m |
| `GET /clusters` | Areas as GeoJSON polygons with counts and rank |
| `GET /clusters/{id}` | What typically happens in an area |
| `GET /day?date=YYYY-MM-DD` | The day compared with an average one, and its weather |
| `GET /health` | Whether the database is reachable |

## Tests

```bash
pip install -r requirements-dev.txt -r api/requirements.txt -r db/requirements.txt \
            -r analysis/requirements.txt
pytest                                      # database tests are skipped when PostGIS is not running
ruff check --no-fix . && ruff format --check .
(cd frontend/app && npm run build)
```

89 tests cover the loaders and the API on a real PostGIS, the day model, the place detail and the analysis formulas.
CI runs them all, plus the frontend build and the Docker image build.

## Data notes

- **One row per person.** The source has 74,099 rows for 34,802 accidents and repeats the injury counts on each
  row. Everything here counts each accident once.
- **Traffic units.** `car_YYYY` is thousands of vehicles per 24 hours, `truc_YYYY` the percentage of trucks and
  buses.
- **Traffic is known only on main roads.** 80% of accidents are within 100 m of a counted road; the others have no
  traffic value.
- **Unknown hour.** 26% of accidents have none; the busiest hours are computed from the others.

## Limitations and next steps

- **Counts, not risk per car.** Busy roads stand out partly because of traffic. Only the danger index corrects for it, and
  only on roads with traffic counts.
- **Reported accidents only,** and only until 2023.
- **Coarse traffic data.** Counts are rounded to thousands, so the danger index is uncertain on quiet streets, as are
  ranks based on little more than 10 accidents.
- **Not deployed.** Everything runs locally.

## Project structure

| Folder | Contents |
| --- | --- |
| `frontend/app/` | Vue 3 + MapLibre map |
| `api/` | FastAPI: risk locations, day, place detail; serves the built map |
| `db/` | Loaders, clustering and the export for the analysis |
| `analysis/` | Evaluation, dangerous roads, weather preparation, notebook |
| `data/` | `download.py` fetches the source GeoJSON files here |
| `docs/` | Decision log and slides |

## Licence and data sources

The code is under the [MIT License](LICENSE). The licence does not cover the data:

| What | Source | Terms |
| --- | --- | --- |
| Accidents (*Dopravní nehody*, Police of the Czech Republic) | [data.brno.cz](https://data.brno.cz) | CC BY |
| Traffic intensity (*Intenzita dopravy*, Brněnské komunikace a.s.) | [data.brno.cz](https://data.brno.cz) | CC BY-SA |
| Daily weather, station Brno-Tuřany | [ČHMÚ](https://www.chmi.cz/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Weather forecast | [Open-Meteo.com](https://open-meteo.com/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the free API is for non-commercial use |
| Base maps | [Mapy.com](https://developer.mapy.com/), [OpenStreetMap](https://www.openstreetmap.org/copyright) | Their own terms; the attribution must stay visible |

Changes made to the data: cleaning, joining by place and date, and clustering. The files that contain traffic data
(`analysis/cleaned_data.csv.gz`, `analysis/output/`) are shared under CC BY-SA.
