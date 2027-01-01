"""Newly authored fixture inventory. All carrier names and offers are fictional."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol

SIMULATED = "Synthetic demo data"
AIRPORTS = {
    "JFK": "New York",
    "LAX": "Los Angeles",
    "ORD": "Chicago",
    "MIA": "Miami",
    "SFO": "San Francisco",
    "SEA": "Seattle",
    "ATL": "Atlanta",
    "DFW": "Dallas",
    "BOS": "Boston",
    "DEN": "Denver",
}
ROUTES = (("JFK", "LAX"), ("ORD", "MIA"), ("SFO", "SEA"), ("ATL", "DFW"), ("BOS", "DEN"))


@dataclass(frozen=True)
class Flight:
    id: str
    airline: str
    flight_number: str
    origin: str
    destination: str
    date: str
    departure_time: str
    arrival_time: str
    price_cents: int
    seats_available: int
    source: str = SIMULATED

    def display(self, index: int) -> str:
        return (
            f"{index}. {self.airline} {self.flight_number} · "
            f"{self.departure_time}–{self.arrival_time} local · "
            f"USD {self.price_cents / 100:,.2f} · {self.seats_available} demo seats"
        )


class FlightSearch(Protocol):
    def search_flights(self, origin: str, destination: str, departure: date) -> Sequence[Flight]:
        """Return normalized offers for a validated request."""


# One fixture per direction. The second offer uses a distinct schedule and carrier.
_BASE_FARES = {
    ("JFK", "LAX"): (21900, 26800),
    ("LAX", "JFK"): (22800, 27500),
    ("ORD", "MIA"): (13200, 15800),
    ("MIA", "ORD"): (14000, 16400),
    ("SFO", "SEA"): (10400, 12700),
    ("SEA", "SFO"): (10800, 13500),
    ("ATL", "DFW"): (14900, 18000),
    ("DFW", "ATL"): (15500, 18300),
    ("BOS", "DEN"): (18800, 21900),
    ("DEN", "BOS"): (19500, 22500),
}
_SCHEDULES = {
    ("JFK", "LAX"): (("08:10", "11:25"), ("16:05", "19:25")),
    ("LAX", "JFK"): (("07:40", "16:05"), ("13:15", "21:40")),
    ("ORD", "MIA"): (("09:15", "13:20"), ("16:20", "20:30")),
    ("MIA", "ORD"): (("08:35", "10:50"), ("15:50", "18:00")),
    ("SFO", "SEA"): (("07:20", "09:30"), ("17:40", "19:55")),
    ("SEA", "SFO"): (("08:05", "10:15"), ("18:25", "20:30")),
    ("ATL", "DFW"): (("08:15", "09:45"), ("15:35", "17:05")),
    ("DFW", "ATL"): (("07:30", "10:55"), ("14:20", "17:45")),
    ("BOS", "DEN"): (("08:25", "11:05"), ("15:15", "17:50")),
    ("DEN", "BOS"): (("08:40", "14:25"), ("14:00", "19:45")),
}


class SyntheticFlights:
    def search_flights(self, origin: str, destination: str, departure: date) -> tuple[Flight, ...]:
        route = (origin, destination)
        if route not in _BASE_FARES:
            return ()
        offers = []
        for index, (fare, schedule) in enumerate(
            zip(_BASE_FARES[route], _SCHEDULES[route], strict=True)
        ):
            airline, number, seats = (("Demo Meridian", "DM101", 4), ("Demo Cirrus", "DC202", 7))[
                index
            ]
            offers.append(
                Flight(
                    id=f"{origin}-{destination}-{departure}-{number}",
                    airline=airline,
                    flight_number=number,
                    origin=origin,
                    destination=destination,
                    date=departure.isoformat(),
                    departure_time=schedule[0],
                    arrival_time=schedule[1],
                    price_cents=fare,
                    seats_available=seats,
                )
            )
        return tuple(offers)
