"""Session-local UI state and simulation records."""

from collections import Counter, deque
from dataclasses import dataclass, field
from threading import RLock
from uuid import uuid4

from app.debug import event
from app.mock_flights import Flight

DEMO_PASSENGER = "SkyBot Demo Traveler"


@dataclass(frozen=True)
class PendingBooking:
    search_id: str
    offer: Flight
    token: str


@dataclass(frozen=True)
class Booking:
    reference: str
    offer: Flight
    passenger: str = DEMO_PASSENGER


@dataclass
class Session:
    search_id: str = ""
    flights: tuple[Flight, ...] = ()
    pending: PendingBooking | None = None
    bookings: dict[tuple[str, str], Booking] = field(default_factory=dict)
    preferences: dict[str, str] = field(default_factory=dict)
    messages: deque[tuple[str, str]] = field(default_factory=lambda: deque(maxlen=24))
    routes: Counter[str] = field(default_factory=Counter)
    lock: RLock = field(default_factory=RLock, repr=False, compare=False)

    def __post_init__(self) -> None:
        event("session_initialized")

    def start_search(self) -> str:
        with self.lock:
            self.search_id = uuid4().hex
            self.flights = ()
            self.pending = None
            return self.search_id

    def publish_search(self, search_id: str, flights: tuple[Flight, ...]) -> bool:
        with self.lock:
            if self.search_id != search_id:
                return False
            self.flights = flights
            return True

    def select(self, search_id: str, index: int) -> PendingBooking | None:
        with self.lock:
            if search_id != self.search_id:
                return None
            self.pending = None
            if type(index) is not int or not 1 <= index <= len(self.flights):
                return None
            self.pending = PendingBooking(search_id, self.flights[index - 1], uuid4().hex)
            event("confirmation_requested")
            return self.pending

    def confirm_simulated(self, token: str) -> Booking | None:
        """Called only by the UI click handler for the displayed confirmation."""
        with self.lock:
            pending = self.pending
            if (
                pending is None
                or token != pending.token
                or pending.search_id != self.search_id
                or pending.offer not in self.flights
            ):
                event("confirmation_rejected")
                return None
            key = (pending.search_id, pending.offer.id)
            if key in self.bookings:
                event("booking_reused")
                return self.bookings[key]
            booking = Booking(f"DEMO-{uuid4().hex.upper()}", pending.offer)
            self.bookings[key] = booking
            self.routes[f"{booking.offer.origin} → {booking.offer.destination}"] += 1
            event("booking_completed")
            return booking
