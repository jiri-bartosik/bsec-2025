"""Load the CHMI daily weather workbook (station Brno-Tuřany) into the ``weather`` table."""

import pandas as pd
from psycopg2.extras import execute_values

SKIPPED_SHEETS = {"geografie stanice"}


def column_name(sheet_name: str) -> str:
    """'teplota průměrná' -> 'teplota_průměrná'."""
    return sheet_name.strip().lower().replace(" ", "_")


def read_sheet(df: pd.DataFrame, column: str) -> pd.Series:
    """Turn a year x month x day grid into a daily series indexed by date."""
    df = df.iloc[4:, :33]  # the first four rows hold the title, station and column header
    df.columns = ["year", "month"] + [str(day) for day in range(1, 32)]
    df = df.dropna(subset=["year", "month"])
    df = df.melt(id_vars=["year", "month"], var_name="day", value_name=column).dropna(subset=[column])
    df["datum"] = pd.to_datetime(df[["year", "month", "day"]].astype(int), errors="coerce")
    return df.dropna(subset=["datum"]).set_index("datum")[column].astype(float)


def read_xlsx(file_path) -> pd.DataFrame:
    xlsx = pd.ExcelFile(file_path)
    series = [
        read_sheet(pd.read_excel(xlsx, sheet_name=sheet, header=None), column_name(sheet))
        for sheet in xlsx.sheet_names
        if sheet.strip() not in SKIPPED_SHEETS
    ]
    return pd.concat(series, axis=1, sort=True)


def insert_weather_data(conn, data: pd.DataFrame) -> None:
    """Replace the weather table with the given daily values."""
    if data.empty:
        raise ValueError("The workbook has no daily values; the weather table was left unchanged.")
    columns = list(data.columns)
    column_definitions = ",\n".join(f'"{column}" DOUBLE PRECISION' for column in columns)
    rows = [
        (day.date(), *(None if pd.isna(value) else float(value) for value in values))
        for day, values in zip(data.index, data.itertuples(index=False), strict=True)
    ]
    quoted = ", ".join(f'"{column}"' for column in columns)
    with conn.cursor() as cur:
        cur.execute("DROP TABLE IF EXISTS weather")
        cur.execute(f"CREATE TABLE weather (datum DATE PRIMARY KEY, {column_definitions})")
        execute_values(cur, f"INSERT INTO weather (datum, {quoted}) VALUES %s", rows, page_size=1000)
        cur.execute("ANALYZE weather")
        cur.execute("SELECT COUNT(*) FROM weather")
        (count,) = cur.fetchone()
    conn.commit()
    print(f"weather now has {count} days.")
