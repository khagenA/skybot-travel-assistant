"""Validated tool contracts shared by offline rules and provider adapters."""

import re
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any

from app.debug import event
from app.memory import Session
from app.mock_flights import AIRPORTS, SIMULATED, FlightSearch

PREFERENCES = {
    "seat": ("window", "aisle", "middle"),
    "departure_time": ("morning", "afternoon", "evening"),
    "budget": (),
}
STORES = ("reviews", "deals", "bookings")
REVIEWS = {
    "Chicago": "Demo review: The fictional Lakeside Terminal has a quiet reading room.",
    "Miami": "Demo review: Fictional South Bay concourse has signs in two languages.",
    "Seattle": "Demo review: The fictional Cloud Pier has covered waiting areas.",
    "New York": "Demo review: The fictional Hudson concourse has a good train connection.",
}
DEALS = (
    ("JFK", "LAX", 20500),
    ("ORD", "MIA", 11900),
    ("SFO", "SEA", 9900),
    ("BOS", "DEN", 16500),
)

TOOL_DEFINITIONS = {
    "search_flights": (
        "Find simulated flights for a requested airport pair and date.",
        {
            "origin": "Three-letter airport code",
            "destination": "Three-letter airport code",
            "departure_date": "ISO date YYYY-MM-DD",
        },
    ),
    "query_data_store": (
        "Read synthetic reviews, static demo deals, or this session's simulated bookings.",
        {"store_type": "One of reviews, deals, bookings", "query": "City, route, or brief topic"},
    ),
    "memory_store": (
        "Save a preference explicitly stated in the current user message.",
        {"key": "seat, departure_time, or budget", "value": "The requested preference value"},
    ),
    "memory_recall": (
        "Read a preference from this session.",
        {"key": "seat, departure_time, or budget"},
    ),
}


def tool_schema(name: str) -> dict[str, Any]:
    _, parameters = TOOL_DEFINITIONS[name]
    return {
        "type": "object",
        "properties": {
            key: {"type": "string", "description": description}
            for key, description in parameters.items()
        },
        "required": list(parameters),
        "additionalProperties": False,
    }


@dataclass(frozen=True)
class ToolResult:
    status: str
    message: str
    data: dict[str, Any] = field(default_factory=dict)


def err(message: str) -> ToolResult:
    return ToolResult("invalid", message)


def airport(value: str) -> str:
    code = value.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise ValueError("Use three-letter airport codes, such as JFK and LAX.")
    if code not in AIRPORTS:
        raise ValueError("That airport is outside the SkyBot demo inventory.")
    return code


def search_flights(
    session: Session,
    flights: FlightSearch,
    origin: str,
    destination: str,
    departure_date: str,
    today: date,
) -> ToolResult:
    search_id = session.start_search()
    event("search_started")
    try:
        origin, destination = airport(origin), airport(destination)
        if origin == destination:
            raise ValueError("Choose different departure and arrival airports.")
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", departure_date):
            raise ValueError("Enter a valid date in YYYY-MM-DD format.")
        try:
            departure = date.fromisoformat(departure_date)
        except ValueError:
            raise ValueError("Enter a valid date in YYYY-MM-DD format.") from None
        if not today <= departure <= today + timedelta(days=365):
            raise ValueError("Choose a date from today through the next 365 days.")
    except ValueError as error:
        event("search_completed", status="invalid")
        return err(str(error))

    try:
        offers = tuple(
            sorted(
                flights.search_flights(origin, destination, departure), key=lambda f: f.price_cents
            )
        )
    except Exception:
        event("application_error", status="unavailable")
        event("search_completed", status="unavailable")
        return ToolResult("unavailable", "Flight search is unavailable. Try again.")
    if not session.publish_search(search_id, offers):
        event("search_completed", status="rejected")
        return ToolResult("rejected", "A newer search replaced those results.")
    if not offers:
        event("search_completed", status="empty")
        return ToolResult(
            "empty", f"No synthetic offers for {origin} → {destination} on {departure}."
        )
    event("search_completed", status="ok", count=len(offers))
    return ToolResult(
        "ok",
        f"Found {len(offers)} synthetic offers for {origin} → {destination} on {departure}.",
        {"source": SIMULATED, "flights": [asdict(offer) for offer in offers]},
    )


def query_data_store(session: Session, store_type: str, query: str) -> ToolResult:
    query = query.casefold().strip()
    if store_type == "reviews":
        reviews = [
            review
            for city, review in REVIEWS.items()
            if not query
            or re.search(rf"\b{re.escape(city.casefold())}\b", query)
            or any(
                label == city and re.search(rf"\b{code.lower()}\b", query)
                for code, label in AIRPORTS.items()
            )
        ]
        if not reviews:
            return ToolResult("empty", "No synthetic reviews match that request.")
        return ToolResult("ok", "\n".join(reviews), {"source": SIMULATED, "items": reviews})
    if store_type == "deals":
        tokens = set(re.findall(r"[a-z]+", query))
        airports = {
            code
            for code, city in AIRPORTS.items()
            if code.lower() in tokens or re.search(rf"\b{re.escape(city.casefold())}\b", query)
        }
        deals = [
            f"{origin} → {dest} · USD {price / 100:,.2f}"
            for origin, dest, price in DEALS
            if airports <= {origin, dest}
        ]
        if not deals:
            return ToolResult("empty", "No synthetic deals match that route.")
        return ToolResult(
            "ok", "Static demo deals\n" + "\n".join(deals), {"source": SIMULATED, "items": deals}
        )
    if store_type == "bookings":
        bookings = list(session.bookings.values())
        if not bookings:
            return ToolResult("empty", "This session has no simulated bookings.")
        total = sum(b.offer.price_cents for b in bookings)
        return ToolResult(
            "ok",
            f"This session has {len(bookings)} simulated booking(s) "
            f"totaling USD {total / 100:,.2f}.",
            {"source": SIMULATED, "count": len(bookings), "total_cents": total},
        )
    return err("Choose reviews, deals, or bookings.")


def normalize_preference(key: str, value: str) -> tuple[str, str] | None:
    key, value = key.strip().lower(), value.strip().lower()
    if key == "budget":
        if not re.fullmatch(r"[0-9]{1,4}", value) or not 1 <= int(value) <= 5000:
            return None
        value = str(int(value))
    elif key not in PREFERENCES or value not in PREFERENCES[key]:
        return None
    return key, value


def memory_store(session: Session, key: str, value: str) -> ToolResult:
    normalized = normalize_preference(key, value)
    if normalized is None:
        return err("Choose a supported seat, departure time, or budget in USD (1–5000).")
    key, value = normalized
    session.preferences[key] = value
    return ToolResult(
        "ok", f"Saved {key.replace('_', ' ')}: {value}.", {"key": key, "value": value}
    )


def memory_recall(session: Session, key: str) -> ToolResult:
    if key not in PREFERENCES:
        return err("Choose seat, departure_time, or budget.")
    if key not in session.preferences:
        return ToolResult("empty", f"No {key.replace('_', ' ')} preference in this session.")
    value = session.preferences[key]
    return ToolResult(
        "ok", f"Your {key.replace('_', ' ')} preference is {value}.", {"key": key, "value": value}
    )


@dataclass
class ToolDispatcher:
    session: Session
    flights: FlightSearch
    today: Callable[[], date] = date.today

    def run(
        self,
        name: str,
        args: object,
        *,
        search_allowed: bool = False,
        authorized_preference: tuple[str, str] | None = None,
    ) -> ToolResult:
        event("tool_selected", tool=name)
        if name not in TOOL_DEFINITIONS:
            result = ToolResult(
                "rejected", "Unknown or unauthorized tool. Confirm bookings in the UI."
            )
        elif (
            not isinstance(args, Mapping)
            or set(args) != set(TOOL_DEFINITIONS[name][1])
            or any(type(value) is not str or len(value) > 140 for value in args.values())
        ):
            if name == "search_flights" and search_allowed:
                self.session.start_search()
            event("invalid_arguments", tool=name)
            result = err("The tool arguments are invalid.")
        elif name == "search_flights":
            result = (
                search_flights(self.session, self.flights, today=self.today(), **args)
                if search_allowed
                else ToolResult("rejected", "A flight search was not requested.")
            )
        elif name == "query_data_store":
            result = query_data_store(self.session, **args)
        elif name == "memory_store":
            requested = normalize_preference(args["key"], args["value"])
            result = (
                memory_store(self.session, *requested)
                if requested is not None and requested == authorized_preference
                else ToolResult("rejected", "The user did not request that preference change.")
            )
        else:
            result = memory_recall(self.session, **args)
        event("tool_completed", tool=name, status=result.status)
        return result
