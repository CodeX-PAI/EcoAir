
import os
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests
from dotenv import load_dotenv

# Load the API key from the .env file.
load_dotenv()
API_KEY = os.getenv("OPENAQ_API_KEY")

BASE_URL = "https://api.openaq.org/v3"

# Lahore monitoring stations we have already checked.
LOCATIONS = {
    6125629: "ARC",
    4565933: "IEEE - Punjab University",
    4554729: "Sandha Road",
    4618814: "Gulberg III",
    1894641: "Lahore - PM10 Station",
}

# Retrieve measurements from the last 48 hours.
now = datetime.now(timezone.utc)
start_time = now - timedelta(hours=48)

headers = {"X-API-Key": API_KEY}


def get_results(url, params=None):
    """Send a request to OpenAQ and return its results."""
    response = requests.get(
        url,
        headers=headers,
        params=params,
        timeout=30,
    )
    response.raise_for_status()
    return response.json().get("results", [])


def main():
    if not API_KEY:
        raise ValueError(
            "OPENAQ_API_KEY was not found. Check your .env file."
        )

    all_rows = []

    for location_id, location_name in LOCATIONS.items():
        print(f"\nChecking {location_name}...")

        try:
            # Step A: discover the sensors at this station.
            sensors_url = (
                f"{BASE_URL}/locations/{location_id}/sensors"
            )
            sensors = get_results(sensors_url)

            if not sensors:
                print("  No sensors were returned.")
                continue

            # Step B: request recent readings from each sensor.
            for sensor in sensors:
                sensor_id = sensor.get("id")
                parameter_info = sensor.get("parameter") or {}

                parameter = parameter_info.get("name", "unknown")
                unit = parameter_info.get("units", "")

                measurements_url = (
                    f"{BASE_URL}/sensors/{sensor_id}/measurements"
                )

                try:
                    measurements = get_results(
                        measurements_url,
                        params={
                            "datetime_from": start_time.isoformat(),
                            "limit": 100,
                            "page": 1,
                        },
                    )

                    added = 0

                    for item in measurements:
                        value = item.get("value")
                        period = item.get("period") or {}
                        time_info = period.get("datetimeFrom") or {}

                        timestamp_utc = time_info.get("utc")
                        timestamp_local = time_info.get("local")

                        # Ignore missing or invalid measurements.
                        if value is None or value < 0:
                            continue

                        if not timestamp_utc:
                            continue

                        # Parse the timestamp and reject old readings.
                        reading_time = datetime.fromisoformat(
                            timestamp_utc.replace("Z", "+00:00")
                        )

                        if reading_time < start_time:
                            continue

                        all_rows.append(
                            {
                                "location_name": location_name,
                                "location_id": location_id,
                                "sensor_id": sensor_id,
                                "parameter": parameter,
                                "unit": unit,
                                "value": value,
                                "datetime_utc": timestamp_utc,
                                "datetime_local": timestamp_local,
                                "fetched_at_utc": now.isoformat(),
                            }
                        )
                        added += 1

                    print(f"  {parameter}: {added} recent readings")

                except requests.RequestException as error:
                    print(
                        f"  Could not fetch {parameter} "
                        f"(sensor {sensor_id}): {error}"
                    )

        except requests.RequestException as error:
            print(f"  Could not access this station: {error}")

    if not all_rows:
        print(
            "\nNo valid readings from the last 48 hours were found. "
            "Check your API key, connection, or sensor availability."
        )
        return

    # Combine readings from all stations into one table.
    df = pd.DataFrame(all_rows)

    # Remove duplicate records, if the API returned any.
    df = df.drop_duplicates(
        subset=["location_id", "sensor_id", "datetime_utc"]
    )

    # Save the new dataset.
    output_file = "air_quality_multi_station_raw.csv"
    df.to_csv(output_file, index=False)

    print("\nExtraction completed!")
    print(f"Total readings saved: {len(df)}")
    print(f"Stations with readings: {df['location_name'].nunique()}")
    print(f"Parameters found: {sorted(df['parameter'].unique())}")
    print(f"Saved to: {output_file}")

    print("\nLatest reading time by station:")
    print(
        df.groupby("location_name")["datetime_utc"]
        .max()
        .to_string()
    )


if __name__ == "__main__":
    main()
