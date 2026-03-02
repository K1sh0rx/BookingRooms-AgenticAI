from mcp.server.fastmcp import FastMCP
from pathlib import Path
from pydantic import BaseModel, field_validator
from datetime import datetime
import json
import logging


logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(levelname)s - %(message)s"
)


BASE_DIR = Path(__file__).parent
DB_FILE = BASE_DIR / "booking_db.json"


def load_room_db():
    """Load the booking database from disk."""
    if not DB_FILE.exists():
        logging.debug("DB not found. Creating new DB.")
        DB_FILE.write_text("{}")

    try:
        with open(DB_FILE, "r") as f:
            content = f.read().strip()

            if not content:
                logging.debug("DB empty. Initializing.")
                return {}

            data = json.loads(content)
            logging.debug(f"Loaded DB: {data}")
            return data

    except json.JSONDecodeError:
        logging.error("Corrupted DB detected. Resetting.")
        DB_FILE.write_text("{}")
        return {}


def save_room_db(data):
    """Save the booking database to disk."""
    with open(DB_FILE, "w") as f:
        json.dump(data, f, indent=4)
        logging.debug(f"Saved DB: {data}")


def parse_time(time_str: str) -> datetime:
    """Parse time string in ISO format (YYYY-MM-DD HH:MM)."""
    try:
        return datetime.strptime(time_str, "%Y-%m-%d %H:%M")
    except ValueError:
        raise ValueError(f"Invalid time format: {time_str}. Use 'YYYY-MM-DD HH:MM'")


def check_time_conflict(start1: str, end1: str, start2: str, end2: str) -> bool:
    """Check if two time ranges overlap."""
    s1 = parse_time(start1)
    e1 = parse_time(end1)
    s2 = parse_time(start2)
    e2 = parse_time(end2)
    
    # Check for overlap: starts before other ends AND ends after other starts
    return s1 < e2 and e1 > s2


class BookingRequest(BaseModel):
    username: str
    room_number: str
    start_time: str  # Format: "YYYY-MM-DD HH:MM"
    end_time: str    # Format: "YYYY-MM-DD HH:MM"
    
    @field_validator('start_time', 'end_time')
    @classmethod
    def validate_time_format(cls, v):
        """Validate time format."""
        try:
            parse_time(v)
            return v
        except ValueError as e:
            raise ValueError(str(e))
    
    @field_validator('end_time')
    @classmethod
    def validate_end_after_start(cls, v, info):
        """Ensure end_time is after start_time."""
        if 'start_time' in info.data:
            start = parse_time(info.data['start_time'])
            end = parse_time(v)
            if end <= start:
                raise ValueError("end_time must be after start_time")
        return v


class CancelRequest(BaseModel):
    username: str
    room_number: str
    booking_id: str  # Unique identifier for the specific booking


class AvailabilityRequest(BaseModel):
    room_number: str
    start_time: str
    end_time: str
    
    @field_validator('start_time', 'end_time')
    @classmethod
    def validate_time_format(cls, v):
        """Validate time format."""
        try:
            parse_time(v)
            return v
        except ValueError as e:
            raise ValueError(str(e))


class BookingInfo(BaseModel):
    booking_id: str
    username: str
    start_time: str
    end_time: str


class StatusResponse(BaseModel):
    status: str
    message: str | None = None
    booking_id: str | None = None
    conflicting_bookings: list[BookingInfo] | None = None


mcp = FastMCP(
    "Meeting Room Booking Server",
    stateless_http=True,
    json_response=True
)


@mcp.tool(
    description="""
Check whether a meeting room is available for a specific time period.

Provide room_number, start_time, and end_time (format: 'YYYY-MM-DD HH:MM').
Returns availability status and any conflicting bookings if the room is occupied.

Example: room_number="101", start_time="2024-03-15 09:00", end_time="2024-03-15 10:00"
"""
)
def check_availability(request: AvailabilityRequest) -> StatusResponse:
    """Check if a room is available for the requested time period."""
    logging.debug(f"Checking availability for {request.room_number} from {request.start_time} to {request.end_time}")

    data = load_room_db()
    
    # Get all bookings for this room
    room_bookings = data.get(request.room_number, [])
    
    # Check for conflicts
    conflicts = []
    for booking in room_bookings:
        if check_time_conflict(
            request.start_time, 
            request.end_time,
            booking["start_time"],
            booking["end_time"]
        ):
            conflicts.append(BookingInfo(
                booking_id=booking["booking_id"],
                username=booking["username"],
                start_time=booking["start_time"],
                end_time=booking["end_time"]
            ))
    
    if conflicts:
        return StatusResponse(
            status="unavailable",
            message=f"Room has {len(conflicts)} conflicting booking(s)",
            conflicting_bookings=conflicts
        )
    
    return StatusResponse(
        status="available",
        message="Room is available for the requested time"
    )


@mcp.tool(
    description="""
Book a meeting room for a specific user and time period.

Provide username, room_number, start_time, and end_time (format: 'YYYY-MM-DD HH:MM').
The system will check for conflicts automatically and reject overlapping bookings.
Returns a unique booking_id on success.

Example: username="alice", room_number="101", start_time="2024-03-15 09:00", end_time="2024-03-15 10:00"
"""
)
def book_room(request: BookingRequest) -> StatusResponse:
    """Book a meeting room if available."""
    logging.debug(f"Booking request received: {request}")

    data = load_room_db()
    
    # Initialize room bookings list if it doesn't exist
    if request.room_number not in data:
        data[request.room_number] = []
    
    # Check for time conflicts
    for booking in data[request.room_number]:
        if check_time_conflict(
            request.start_time,
            request.end_time,
            booking["start_time"],
            booking["end_time"]
        ):
            logging.debug("Time conflict detected")
            return StatusResponse(
                status="conflict",
                message=f"Room is already booked by {booking['username']} from {booking['start_time']} to {booking['end_time']}"
            )
    
    # Generate unique booking ID
    booking_id = f"{request.room_number}_{request.username}_{request.start_time.replace(' ', '_')}"
    
    # Add the new booking
    new_booking = {
        "booking_id": booking_id,
        "username": request.username,
        "start_time": request.start_time,
        "end_time": request.end_time
    }
    data[request.room_number].append(new_booking)
    
    save_room_db(data)
    
    logging.debug(f"Room booked successfully with ID: {booking_id}")
    return StatusResponse(
        status="success",
        message=f"Room {request.room_number} booked successfully",
        booking_id=booking_id
    )


@mcp.tool(
    description="""
Cancel an existing meeting room booking.

Provide username, room_number, and booking_id.
Only the user who originally booked the room can cancel it.
Use list_bookings to get the booking_id if you don't have it.

Example: username="alice", room_number="101", booking_id="101_alice_2024-03-15_09:00"
"""
)
def cancel_room(request: CancelRequest) -> StatusResponse:
    """Cancel a specific booking."""
    logging.debug(f"Cancel request received: {request}")

    data = load_room_db()

    if request.room_number not in data:
        return StatusResponse(
            status="not_found",
            message="No bookings found for this room"
        )
    
    # Find the booking
    room_bookings = data[request.room_number]
    booking_to_cancel = None
    
    for booking in room_bookings:
        if booking["booking_id"] == request.booking_id:
            booking_to_cancel = booking
            break
    
    if not booking_to_cancel:
        return StatusResponse(
            status="not_found",
            message="Booking ID not found"
        )
    
    # Check authorization
    if booking_to_cancel["username"] != request.username:
        logging.debug("Unauthorized cancel attempt")
        return StatusResponse(
            status="unauthorized",
            message="Only the booking owner can cancel this reservation"
        )
    
    # Remove the booking
    room_bookings.remove(booking_to_cancel)
    
    # Clean up empty room entries
    if not room_bookings:
        del data[request.room_number]
    
    save_room_db(data)
    
    logging.debug("Booking cancelled successfully")
    return StatusResponse(
        status="cancelled",
        message=f"Booking {request.booking_id} cancelled successfully"
    )


@mcp.tool(
    description="""
List all bookings for a specific room.

Provide room_number to see all current and future bookings.
Returns a list of all bookings with their details (booking_id, username, time range).
Useful for seeing who has booked a room and when.

Example: room_number="101"
"""
)
def list_bookings(room_number: str) -> dict:
    """List all bookings for a specific room."""
    logging.debug(f"Listing bookings for room {room_number}")

    data = load_room_db()
    
    if room_number not in data or not data[room_number]:
        return {
            "room_number": room_number,
            "bookings": [],
            "message": "No bookings found for this room"
        }
    
    return {
        "room_number": room_number,
        "bookings": data[room_number],
        "total_bookings": len(data[room_number])
    }


@mcp.tool(
    description="""
List all bookings made by a specific user across all rooms.

Provide username to see all their current and future bookings.
Returns a list of all bookings with room numbers, booking IDs, and time ranges.
Useful for users to see their own reservations.

Example: username="alice"
"""
)
def list_user_bookings(username: str) -> dict:
    """List all bookings for a specific user."""
    logging.debug(f"Listing bookings for user {username}")

    data = load_room_db()
    
    user_bookings = []
    for room_number, bookings in data.items():
        for booking in bookings:
            if booking["username"] == username:
                user_bookings.append({
                    "room_number": room_number,
                    **booking
                })
    
    if not user_bookings:
        return {
            "username": username,
            "bookings": [],
            "message": "No bookings found for this user"
        }
    
    return {
        "username": username,
        "bookings": user_bookings,
        "total_bookings": len(user_bookings)
    }


if __name__ == "__main__":
    logging.debug("Starting MCP Booking Server...")
    mcp.run(transport="streamable-http")
