"""Deterministic conversation rules for the keyless demonstration."""

import re
from datetime import timedelta

from app.mock_flights import AIRPORTS
from app.tools import ToolDispatcher, normalize_preference

HELP = (
    "Try “Find flights from New York to Los Angeles tomorrow”, “Any deals to Miami?”, "
    "“Show Seattle reviews”, “I prefer a window seat”, or “Show my bookings”."
)
CITY_CODES = {city.casefold(): code for code, city in AIRPORTS.items()}
CITY_CODES.update({"nyc": "JFK", "la": "LAX", "sf": "SFO"})
ROUTE = re.compile(
    r"\b(?:from\s+)?(?P<origin>[a-z][a-z ]{1,24}?)\s+to\s+"
    r"(?P<destination>[a-z][a-z ]{1,24}?)(?=\s+on\b|\s+for\b|\s+today\b|"
    r"\s+tomorrow\b|\s+next\b|\s+\d|[,.?!]|$)",
    re.IGNORECASE,
)
DATE_TOKEN = re.compile(r"(?<!\w)\d{4}[-/]\d{1,2}[-/]\d{1,2}(?!\w)")
DATE_WORD = re.compile(r"\b(?:on|for)\s+(?!flights?\b)([^,.?!]+)", re.IGNORECASE)
FLIGHT_REQUEST = re.compile(r"\b(?:flights?|fly)\b", re.IGNORECASE)
RELATIVE_FOLLOWUP = re.compile(r"^(?:make that|what about|how about)\s+", re.IGNORECASE)


def airport_code(phrase: str) -> str:
    phrase = phrase.strip().casefold()
    return CITY_CODES.get(phrase, phrase.upper())


def route_match(message: str) -> re.Match[str] | None:
    # Drop only familiar search lead-ins so an unknown code still reaches validation.
    query = re.sub(
        r"^.*?\b(?:from\s+|flights?\s+(?:from\s+)?|fly\s+(?:from\s+)?)",
        "",
        message,
        count=1,
        flags=re.IGNORECASE,
    )
    return ROUTE.search(query)


def is_search_request(message: str) -> bool:
    has_date = DATE_TOKEN.search(message) or re.search(r"\b(today|tomorrow)\b", message, re.I)
    is_deals = re.search(r"\b(deals?|sales?|promotions?)\b", message, re.I)
    route = route_match(message)
    if route is None and re.match(r"\s*(?:book|confirm|select)\b", message, re.I):
        return False
    return bool(
        not is_deals
        and (
            FLIGHT_REQUEST.search(message)
            or route
            or (RELATIVE_FOLLOWUP.search(message) and has_date)
        )
    )


def requested_preference(message: str) -> tuple[str, str] | None:
    text = message.lower().strip().rstrip(".!?")
    match = re.fullmatch(
        r"(?:i prefer|remember i prefer|prefer)\s+(?:a\s+|an\s+)?"
        r"(window|aisle|middle)\s+seat",
        text,
    )
    if match:
        return normalize_preference("seat", match[1])
    match = re.fullmatch(
        r"(?:i prefer|remember i prefer|prefer)\s+(morning|afternoon|evening)(?: flights?)?",
        text,
    )
    if match:
        return normalize_preference("departure_time", match[1])
    match = re.fullmatch(r"(?:my budget is|set (?:my )?budget to)\s+\$?([0-9]+)(?: usd)?", text)
    return normalize_preference("budget", match[1]) if match else None


def offline_reply(message: str, tools: ToolDispatcher) -> str:
    lower = message.lower()
    preference = requested_preference(message)
    if preference:
        key, value = preference
        return tools.run(
            "memory_store", {"key": key, "value": value}, authorized_preference=preference
        ).message
    if re.search(r"\b(?:book|confirm|select)\b", lower) and not is_search_request(message):
        return "Select a listed flight and use the confirmation button in the demo booking panel."
    if re.search(r"\b(bookings?|spent|history)\b", lower):
        return tools.run("query_data_store", {"store_type": "bookings", "query": ""}).message
    if re.search(r"\b(?:prefer|preference|remember|budget)\b", lower) and (
        re.search(r"\b(?:my|recall|stored|saved)\b", lower)
    ):
        key = "budget" if "budget" in lower else "seat" if "seat" in lower else "departure_time"
        return tools.run("memory_recall", {"key": key}).message
    if re.search(r"\b(deals?|sales?|promotions?)\b", lower):
        return tools.run("query_data_store", {"store_type": "deals", "query": message}).message
    if re.search(r"\b(review[s]?|about|like)\b", lower) and not is_search_request(message):
        return tools.run("query_data_store", {"store_type": "reviews", "query": message}).message
    if is_search_request(message):
        route = route_match(message)
        prior = tools.session.flights[0] if tools.session.flights else None
        if route:
            origin, destination = airport_code(route["origin"]), airport_code(route["destination"])
        elif RELATIVE_FOLLOWUP.search(message) and prior:
            origin, destination = prior.origin, prior.destination
        else:
            tools.session.start_search()
            return "Include both airports, for example “flights from JFK to LAX tomorrow”."
        today = tools.today()
        token = DATE_TOKEN.search(message)
        if token:
            selected_date = token[0]
        elif re.search(r"\btoday\b", lower):
            selected_date = today.isoformat()
        elif re.search(r"\btomorrow\b", lower):
            selected_date = (today + timedelta(days=1)).isoformat()
        elif DATE_WORD.search(message) or re.search(r"\bnext\b", lower) or re.search(r"\d", lower):
            selected_date = ""
        else:
            selected_date = (today + timedelta(days=1)).isoformat()
        return tools.run(
            "search_flights",
            {"origin": origin, "destination": destination, "departure_date": selected_date},
            search_allowed=True,
        ).message
    return HELP
