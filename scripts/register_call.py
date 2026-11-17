"""Register a call for a rider through the console's API, outside the browser (FR-CS-02).

The script uses the same endpoints as the Calls page: it logs in like the browser (session
cookie and CSRF token), finds the rider by passenger ID and the stops by their codes, shows
the estimated wait, then registers the call in the user's default region. Standard library
only, so any Python 3.12 runs it; the password is read from ORRERY_PASSWORD or asked for.

    python scripts/register_call.py --username demo.counselor --passenger DJ000001 \
        --pickup DJ1 --dropoff DJ5
    python scripts/register_call.py ... --reserve-in 90     (a reservation in 90 minutes)
    python scripts/register_call.py --url http://localhost:5173 ...   (the dev server)
"""

import argparse
import getpass
import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from typing import Any

API = "/api/v1"


class Console:
    """A logged-in session with the console's API."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.csrf = ""
        cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cookies)
        )

    def request(self, method: str, path: str, body: Any = None, **params: Any) -> Any:
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(
            f"{self.base_url}{API}{path}{query}", data=data, method=method
        )
        request.add_header("Accept", "application/json")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if self.csrf and method != "GET":
            request.add_header("X-CSRF-Token", self.csrf)
        try:
            with self.opener.open(request) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            problem = json.loads(error.read() or b"{}")
            details = [
                f"{e.get('field')}: {e.get('code')}" for e in problem.get("errors", [])
            ]
            raise SystemExit(
                f"{method} {path} failed: {error.code} {problem.get('title', '')} {details}"
            ) from None

    def login(self, username: str, password: str) -> dict[str, Any]:
        session = self.request(
            "POST", "/auth/login", {"username": username, "password": password}
        )
        self.csrf = session["csrf_token"]
        return dict(session["user"])


def find_one(
    items: list[dict[str, Any]], key: str, value: str, what: str
) -> dict[str, Any]:
    for item in items:
        if str(item[key]).lower() == value.lower():
            return item
    raise SystemExit(f"No {what} {value!r} in this region")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--url", default="http://localhost:8080", help="the console's address"
    )
    parser.add_argument("--username", required=True)
    parser.add_argument(
        "--passenger", required=True, help="passenger ID, e.g. DJ000001"
    )
    parser.add_argument("--pickup", required=True, help="stop code, e.g. DJ1")
    parser.add_argument("--dropoff", required=True, help="stop code, e.g. DJ5")
    parser.add_argument("--party", type=int, default=1, help="riders (1-4)")
    parser.add_argument(
        "--reserve-in", type=int, help="minutes from now: make a reservation"
    )
    args = parser.parse_args()

    password = os.environ.get("ORRERY_PASSWORD") or getpass.getpass("Password: ")
    console = Console(args.url)
    user = console.login(args.username, password)
    region = user["default_region_id"] or (user["region_ids"] or [None])[0]
    if region is None:
        raise SystemExit("This account has no region")

    riders = console.request(
        "GET", "/passengers", region_id=region, q=args.passenger, q_field="public_id"
    )["items"]
    rider = find_one(riders, "public_id", args.passenger, "passenger")
    stops = console.request("GET", "/stops", region_id=region, page_size=100)["items"]
    pickup = find_one(stops, "code", args.pickup, "stop")
    dropoff = find_one(stops, "code", args.dropoff, "stop")
    call: dict[str, Any] = {
        "passenger_id": rider["id"],
        "booking_type": "reservation" if args.reserve_in else "on_demand",
        "channel": "phone",
        "pickup_stop_id": pickup["id"],
        "dropoff_stop_id": dropoff["id"],
        "party_size": args.party,
    }
    if args.reserve_in:
        call["reserved_for"] = (
            datetime.now(UTC) + timedelta(minutes=args.reserve_in)
        ).isoformat()

    estimate = console.request("POST", "/calls/estimate", call, region_id=region)
    if call["booking_type"] == "reservation":
        print("Reservation: a vehicle is chosen shortly before the time.")
    elif estimate["available"]:
        minutes = round((estimate["est_wait_s"] or 0) / 60)
        print(f"Estimated wait: about {minutes} min ({estimate['vehicle_name']})")
    else:
        print("No vehicle can take the call right now; it will wait for one.")
    created = console.request("POST", "/calls", call, region_id=region)
    print(
        f"Registered call {created['id']} for {rider['public_id']}: {created['status']}"
    )


if __name__ == "__main__":
    sys.exit(main())
