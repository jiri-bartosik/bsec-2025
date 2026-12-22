"""Convert the CHMI daily weather workbook (station Brno-Tuřany) into a tidy CSV.

Every sheet of the workbook holds one variable as a year x month x day grid.
The output has one row per day and one column per variable.

Usage:
    python preprocess_weather.py [input.xlsx] [output.csv]
"""

import argparse
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
DEFAULT_INPUT = HERE / "weather_data.xlsx"
DEFAULT_OUTPUT = HERE / "weather_data.csv"

# Sheet name (stripped) -> output column
SHEETS = {
    "teplota průměrná": "temp_avg",
    "teplota maximální": "temp_max",
    "teplota minimální": "temp_min",
    "rychlost větru": "wind_speed",
    "tlak vzduchu": "pressure",
    "vlhkost vzduchu": "humidity",
    "úhrn srážek": "rain_cumulative",
    "celková výška sněhu": "snow_height",
    "sluneční svit": "sun",
}


def load_sheet(xlsx: pd.ExcelFile, sheet: str, column: str) -> pd.Series:
    df = pd.read_excel(xlsx, sheet_name=sheet, skiprows=3)
    df.columns = ["year", "month"] + [str(day) for day in range(1, 32)]
    # Only drop rows without a year/month. Dropping rows with *any* missing value
    # would throw away every month shorter than 31 days.
    df = df.dropna(subset=["year", "month"])
    df = df.melt(id_vars=["year", "month"], var_name="day", value_name=column)
    df = df.dropna(subset=[column])
    df["date"] = pd.to_datetime(df[["year", "month", "day"]].astype(int), errors="coerce")
    return df.dropna(subset=["date"]).set_index("date")[column].astype(float)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input", type=Path, nargs="?", default=DEFAULT_INPUT)
    parser.add_argument("output", type=Path, nargs="?", default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    xlsx = pd.ExcelFile(args.input)
    series = [load_sheet(xlsx, sheet, SHEETS[sheet.strip()]) for sheet in xlsx.sheet_names if sheet.strip() in SHEETS]
    weather = pd.concat(series, axis=1, sort=True)
    weather.index.name = "date"
    weather.to_csv(args.output)
    first, last = weather.index.min(), weather.index.max()
    print(f"Wrote {len(weather)} days ({first:%Y-%m-%d} – {last:%Y-%m-%d}) to {args.output}")


if __name__ == "__main__":
    main()
