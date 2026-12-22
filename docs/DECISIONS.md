# Design decisions

The goal of the project is to **detect and predict risk locations** in Brno, not to predict individual accidents.
This file explains why the main parts work the way they do.

## Data, analysis and services

| Area | Decision | Why |
| --- | --- | --- |
| Data | `data/download.py` fetches both GeoJSON files; all prepared datasets were regenerated from them | The committed ones came from the old, buggy pipeline |
| Data | Prepared files are `.csv.gz` with only the needed columns | Two CSV files of 107 MB became one of 1.4 MB, with less personal data |
| Data | Traffic units: `car_YYYY` = thousands of vehicles per 24 h, `truc_YYYY` = percentage of trucks | Dataset description. The danger index had added the two |
| Data | No traffic value for accidents over 100 m from a counted road | They got the traffic of a road they did not happen on |
| Data | `data/dopravni_nehody.csv` removed | No code read it; the download has the same accidents and injury counts |
| Danger index | Severity per million vehicle-km over 2010–2023, each accident assigned once, ranking only segments of at least 100 m with 10 accidents | It divided 14 years of accidents by one year of traffic and counted accidents on several segments. One of the old top 10 remains |
| Export | Nearest road searched in metres (EPSG:5514) | Degrees gave 5.9% of rows another road |
| Database | Loaders replace the whole table in one transaction | Reloading duplicated roads and ignored changed records |
| Database | Clusters live in their own `clusters` table and are computed from accidents, not persons | `/clusters` takes about 0.12 s instead of 0.68 s |
| API | 503 with CORS headers on database errors, timeouts, gzip, bounded parameters, `/health` | Errors were bare 500s and an unreachable database hung requests |
| Compose | Ports bound to 127.0.0.1, `DB_PASSWORD` required | The database was open to the network with a known password |
| Database | Clustering with PostGIS `ST_ClusterKMeans` on the stock `postgis/postgis` image, k = 1000, in S-JTSK (EPSG:5514) | Built in, nothing to compile; a degree east is 1.5 times shorter than a degree north in Brno |
| Database | Loaders are a CLI (`traffic`, `accidents`, `weather`, `clusters`) reading `DB_*` variables | Runs on any machine, each step can be repeated on its own |
| API | `/clusters` returns finished polygons padded by 20 m | The browser would otherwise need every accident and a hull algorithm |
| API | Plain `def` endpoints | The database driver blocks, so `async` gains nothing |
| Analysis | The statistics notebook keeps its outputs | Readable on GitHub without running it |
| Security | Keys only in environment variables; git history not rewritten | Rewriting changes every clone |

## One app instead of two

The hackathon left two web apps with two maps of the same places: a Vue map on FastAPI and a Flask predictor. They are
merged into one, served by FastAPI from one Docker image. Its question: *I drive through Brno on a given day; where
should I be careful, and of what?*

| Decision | Why |
| --- | --- |
| The Flask app, its injury model, score and dataset are removed | Same purpose twice; the model was weak (ROC AUC 0.64) and the score mixed data with guessed weather points |
| The map shows accidents with an injury or death | 37% of accidents are hits on parked cars, with an injury in 1.8% of them. Ranking by injuries finds later injury accidents better: 22.1% instead of 17.7% in the top 100 squares |
| Heatmap with one input, the date of travel | The place is chosen by clicking the map |
| The date changes the level (weekday x month), not the places | Weekend, seasonal and hourly profiles per place and district did not improve the ranking of the accidents of 2020–2023. Predicted busy days had 2.2 times the injury accidents of calm ones |
| Public holidays count as Sundays | 1.15 injury accidents a day on holidays that fall on a weekday; the plain weekday factor expected 2.13 |
| Rain is information only | No gain on 2020–2022 (deviance skill 0.136 with and without rain) |
| A place shows typical collisions, causes, pedestrians and busiest hours, not road surface, night or alcohol | The former are stable between 2010–2016 and 2017–2023, the latter are not (correlation 0.25 or less) |
| Forecast from Open-Meteo, OpenStreetMap when there is no Mapy.com key | The app works without any key |

## Open items

| Priority | Item | How |
| --- | --- | --- |
| Medium | Rotate the Mapy.com and OpenWeatherMap keys, readable in the public git history | New keys in the providers' consoles, into `.env` files |
| Medium | Check the base map with a real Mapy.com key | Only tested with a stand-in; without a key the map uses OpenStreetMap |
| Low | Extend the weather data past 2022 | Newer ČHMÚ data into `weather_data.xlsx`, then regenerate |
| Low | Purge large files and keys from git history | `git filter-repo`, agreed with everyone who has a clone |
| Low | Upgrade to Vite 8, MapLibre 6 and plugin-vue 6 | One at a time |
