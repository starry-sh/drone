"""CSV v1. Invalid fixes have empty UTC and coordinate fields."""

COLUMNS = ("elapsed_ms", "timestamp_utc", "latitude", "longitude", "gps_valid")
HEADER = ",".join(COLUMNS) + "\n"
