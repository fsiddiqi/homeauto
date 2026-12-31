"""Read a birthday calendar without contacting any devices."""
import datetime as dt
import os
import sys

import yaml


def matches(config, today):
    if config.get("enabled", True) is not True:
        return False
    return any(entry.get("enabled", True) is True and entry.get("date") == today
               for entry in config.get("entries") or [])


if __name__ == "__main__":
    today = dt.date.today().strftime("%m-%d")
    if os.getenv("DRY_RUN") == "1":
        today = os.getenv("BIRTHDAY_TODAY", today)
    with open(sys.argv[1]) as file:
        print("yes" if matches(yaml.safe_load(file) or {}, today) else "no")
