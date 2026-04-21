import csv
import textwrap
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.template.loader import get_template

from .constant import FEE
from .models import Flight, Place, Ticket, Week

try:
    from xhtml2pdf import pisa
except Exception:  # pragma: no cover - optional dependency at runtime
    pisa = None


def render_to_pdf(template_src, context_dict=None):
    context_dict = context_dict or {}
    template = get_template(template_src)
    html = template.render(context_dict)
    if pisa is None:
        return html.encode("utf-8")

    from io import BytesIO

    output = BytesIO()
    pdf = pisa.CreatePDF(html, dest=output)
    if pdf.err:
        return None
    return output.getvalue()


def _pdf_escape(value):
    return str(value).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _rgb(color):
    return " ".join(f"{component:.3f}" for component in color)


def _pdf_rect(x, y, width, height, fill=None, stroke=None, line_width=1):
    commands = []
    if fill is not None:
        commands.append(f"{_rgb(fill)} rg")
    if stroke is not None:
        commands.append(f"{_rgb(stroke)} RG")
        commands.append(f"{line_width:.2f} w")
    commands.append(f"{x:.2f} {y:.2f} {width:.2f} {height:.2f} re")
    if fill is not None and stroke is not None:
        commands.append("B")
    elif fill is not None:
        commands.append("f")
    else:
        commands.append("S")
    return commands


def _pdf_line(x1, y1, x2, y2, color, line_width=1, dash=None):
    commands = [f"{_rgb(color)} RG", f"{line_width:.2f} w"]
    if dash:
        commands.append(f"[{' '.join(str(part) for part in dash)}] 0 d")
    commands.append(f"{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S")
    if dash:
        commands.append("[] 0 d")
    return commands


def _pdf_text(x, y, text, font="F1", size=12, color=(0, 0, 0)):
    return [
        "BT",
        f"/{font} {size:.2f} Tf",
        f"{_rgb(color)} rg",
        f"1 0 0 1 {x:.2f} {y:.2f} Tm",
        f"({_pdf_escape(text)}) Tj",
        "ET",
    ]


def _pdf_multiline_text(x, y, lines, font="F1", size=12, color=(0, 0, 0), leading=None):
    if leading is None:
        leading = size + 4
    commands = ["BT", f"/{font} {size:.2f} Tf", f"{_rgb(color)} rg", f"{leading:.2f} TL", f"1 0 0 1 {x:.2f} {y:.2f} Tm"]
    for index, line in enumerate(lines):
        if index == 0:
            commands.append(f"({_pdf_escape(line)}) Tj")
        else:
            commands.append(f"T* ({_pdf_escape(line)}) Tj")
    commands.append("ET")
    return commands


def _build_pdf(stream_commands):
    stream = "\n".join(stream_commands).encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj",
        b"2 0 obj << /Type /Pages /Count 1 /Kids [3 0 R] >> endobj",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R /F3 7 0 R >> >> >> endobj",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1") + stream + b"\nendstream endobj",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj",
        b"6 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> endobj",
        b"7 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique >> endobj",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
        pdf.extend(b"\n")

    xref_start = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_start}\n%%EOF".encode(
            "latin-1"
        )
    )
    return bytes(pdf)


def generate_ticket_pdf(ticket):
    passengers = list(ticket.passengers.all())
    passenger_names = ", ".join(
        f"{passenger.first_name} {passenger.last_name}".strip() for passenger in passengers
    ) or "N/A"
    passenger_lines = textwrap.wrap(passenger_names, width=44)[:3]
    if len(passenger_lines) == 3 and len(passenger_names) > sum(len(line) for line in passenger_lines):
        passenger_lines[-1] = passenger_lines[-1][: max(0, len(passenger_lines[-1]) - 3)] + "..."

    route_from = ticket.flight.origin
    route_to = ticket.flight.destination
    depart_date = ticket.flight_ddate.strftime("%d %b %Y") if ticket.flight_ddate else "N/A"
    arrival_date = ticket.flight_adate.strftime("%d %b %Y") if ticket.flight_adate else "N/A"
    depart_time = ticket.flight.depart_time.strftime("%H:%M") if ticket.flight.depart_time else "--:--"
    arrive_time = ticket.flight.arrival_time.strftime("%H:%M") if ticket.flight.arrival_time else "--:--"
    booking_date = ticket.booking_date.strftime("%d %b %Y, %H:%M") if ticket.booking_date else "N/A"
    duration = str(ticket.flight.duration)[:-3] if ticket.flight.duration else "N/A"
    fare = f"INR {ticket.total_fare:.0f}" if ticket.total_fare is not None else "INR 0"
    base_fare = f"INR {ticket.flight_fare:.0f}" if ticket.flight_fare is not None else "INR 0"
    fee = f"INR {ticket.other_charges:.0f}" if ticket.other_charges is not None else "INR 0"

    navy = (0.07, 0.15, 0.32)
    blue = (0.16, 0.39, 0.82)
    sky = (0.90, 0.95, 1.00)
    slate = (0.30, 0.35, 0.43)
    gray = (0.53, 0.58, 0.66)
    light = (0.97, 0.98, 1.00)
    white = (1.0, 1.0, 1.0)
    green = (0.18, 0.60, 0.33)

    commands = []
    commands.extend(_pdf_rect(0, 0, 595, 842, fill=light))
    commands.extend(_pdf_rect(38, 86, 519, 670, fill=white, stroke=(0.85, 0.89, 0.96), line_width=1.2))
    commands.extend(_pdf_rect(38, 666, 519, 90, fill=navy))
    commands.extend(_pdf_rect(430, 688, 95, 34, fill=green))

    commands.extend(_pdf_text(58, 722, "FLIGHT E-TICKET", font="F2", size=24, color=white))
    commands.extend(_pdf_text(58, 698, "Passenger travel document", font="F3", size=11, color=(0.85, 0.90, 1.0)))
    commands.extend(_pdf_text(447, 700, ticket.status, font="F2", size=12, color=white))

    commands.extend(_pdf_text(58, 628, route_from.code, font="F2", size=36, color=navy))
    commands.extend(_pdf_text(235, 630, "TO", font="F2", size=13, color=gray))
    commands.extend(_pdf_line(195, 644, 232, 644, blue, line_width=2))
    commands.extend(_pdf_line(255, 644, 292, 644, blue, line_width=2))
    commands.extend(_pdf_text(320, 628, route_to.code, font="F2", size=36, color=navy))
    commands.extend(_pdf_text(58, 600, route_from.city.upper(), font="F2", size=14, color=slate))
    commands.extend(_pdf_text(320, 600, route_to.city.upper(), font="F2", size=14, color=slate))
    commands.extend(_pdf_text(58, 580, route_from.airport, font="F1", size=10, color=gray))
    commands.extend(_pdf_text(320, 580, route_to.airport, font="F1", size=10, color=gray))

    card_y = 500
    card_h = 64
    card_w = 140
    commands.extend(_pdf_rect(58, card_y, card_w, card_h, fill=sky))
    commands.extend(_pdf_rect(222, card_y, card_w, card_h, fill=sky))
    commands.extend(_pdf_rect(386, card_y, 111, card_h, fill=sky))

    commands.extend(_pdf_text(72, 545, "DEPARTURE", font="F2", size=10, color=gray))
    commands.extend(_pdf_text(72, 522, depart_time, font="F2", size=20, color=navy))
    commands.extend(_pdf_text(72, 506, depart_date, font="F1", size=10, color=slate))

    commands.extend(_pdf_text(236, 545, "ARRIVAL", font="F2", size=10, color=gray))
    commands.extend(_pdf_text(236, 522, arrive_time, font="F2", size=20, color=navy))
    commands.extend(_pdf_text(236, 506, arrival_date, font="F1", size=10, color=slate))

    commands.extend(_pdf_text(400, 545, "DURATION", font="F2", size=10, color=gray))
    commands.extend(_pdf_text(400, 522, duration, font="F2", size=20, color=navy))
    commands.extend(_pdf_text(400, 506, ticket.seat_class.title(), font="F1", size=10, color=slate))

    commands.extend(_pdf_line(58, 478, 537, 478, (0.82, 0.86, 0.93), line_width=1.2, dash=[4, 4]))

    commands.extend(_pdf_text(58, 448, "PASSENGER", font="F2", size=11, color=gray))
    commands.extend(_pdf_multiline_text(58, 424, passenger_lines, font="F2", size=16, color=navy, leading=20))
    commands.extend(_pdf_text(58, 352, f"{len(passengers)} traveler(s)", font="F1", size=10, color=gray))

    commands.extend(_pdf_text(320, 448, "BOOKING REFERENCE", font="F2", size=11, color=gray))
    commands.extend(_pdf_text(320, 422, ticket.ref_no, font="F2", size=22, color=navy))
    commands.extend(_pdf_text(320, 394, "BOOKED ON", font="F2", size=11, color=gray))
    commands.extend(_pdf_text(320, 376, booking_date, font="F1", size=11, color=slate))

    info_y = 246
    commands.extend(_pdf_rect(58, info_y, 226, 90, fill=(0.98, 0.99, 1.0), stroke=(0.88, 0.91, 0.96)))
    commands.extend(_pdf_rect(311, info_y, 186, 90, fill=(0.98, 0.99, 1.0), stroke=(0.88, 0.91, 0.96)))

    commands.extend(_pdf_text(74, 314, "FLIGHT DETAILS", font="F2", size=11, color=gray))
    commands.extend(_pdf_text(74, 290, f"Airline: {ticket.flight.airline}", font="F1", size=11, color=slate))
    commands.extend(_pdf_text(74, 270, f"Flight No: {ticket.flight.plane}", font="F1", size=11, color=slate))
    commands.extend(_pdf_text(74, 250, f"Contact: {ticket.mobile or 'N/A'}", font="F1", size=11, color=slate))

    commands.extend(_pdf_text(327, 314, "PAYMENT SUMMARY", font="F2", size=11, color=gray))
    commands.extend(_pdf_text(327, 290, f"Base Fare: {base_fare}", font="F1", size=11, color=slate))
    commands.extend(_pdf_text(327, 270, f"Fee & Charges: {fee}", font="F1", size=11, color=slate))
    commands.extend(_pdf_text(327, 250, f"Total Paid: {fare}", font="F2", size=12, color=navy))

    footer_y = 170
    commands.extend(_pdf_rect(58, footer_y, 439, 48, fill=navy))
    commands.extend(_pdf_text(74, 198, "Please carry a valid photo ID and arrive 2 hours before departure.", font="F1", size=11, color=white))
    commands.extend(_pdf_text(74, 180, f"Email: {ticket.email or 'N/A'}", font="F1", size=10, color=(0.84, 0.90, 1.0)))
    commands.extend(_pdf_text(412, 188, "BOARDING PASS", font="F2", size=12, color=white))

    return _build_pdf(commands)


def _generate_ref_no():
    while True:
        ref_no = uuid4().hex[:10].upper()
        if not Ticket.objects.filter(ref_no=ref_no).exists():
            return ref_no


def _seat_class_value(seat_class):
    return (seat_class or "").strip().lower()


def _fare_for_class(flight, seat_class):
    seat_class = _seat_class_value(seat_class)
    if seat_class == "business":
        return flight.business_fare or 0
    if seat_class == "first":
        return flight.first_fare or 0
    return flight.economy_fare or 0


def createticket(
    user,
    passengers,
    passengerscount,
    flight,
    flight_date,
    flight_class,
    coupon,
    countrycode,
    email,
    mobile,
):
    passenger_total = int(passengerscount)
    base_fare = _fare_for_class(flight, flight_class) * passenger_total
    departure = datetime.strptime(flight_date, "%d-%m-%Y").date()
    arrival = departure
    if flight.duration:
        arrival = (datetime.combine(departure, flight.depart_time) + flight.duration).date()

    ticket = Ticket.objects.create(
        user=user,
        ref_no=_generate_ref_no(),
        flight=flight,
        flight_ddate=departure,
        flight_adate=arrival,
        flight_fare=base_fare,
        other_charges=FEE,
        coupon_used=(coupon or "").strip(),
        coupon_discount=0.0,
        total_fare=base_fare + FEE,
        seat_class=_seat_class_value(flight_class),
        email=email,
        mobile=f"{countrycode}{mobile}".strip(),
        status="PENDING",
    )
    ticket.passengers.set(passengers)
    return ticket


def get_number_of_lines(file):
    with open(file, encoding="utf-8") as f:
        for i, _ in enumerate(f):
            pass
        return i + 1


def _data_path(filename):
    return Path(settings.BASE_DIR) / "Data" / filename


def createWeekDays():
    # Flight CSVs use Sunday=0, Monday=1, ..., Saturday=6.
    days = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    for i, day in enumerate(days):
        Week.objects.update_or_create(number=i, defaults={"name": day})


def syncWeekDays():
    days = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    for i, day in enumerate(days):
        Week.objects.update_or_create(number=i, defaults={"name": day})


def addPlaces():
    file_path = _data_path("airports.csv")
    with file_path.open("r", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        for row in reader:
            Place.objects.get_or_create(
                code=row["code"].strip(),
                defaults={
                    "city": row["city"].strip(),
                    "airport": row["airport"].strip(),
                    "country": row["country"].strip(),
                },
            )


def _fare(value):
    return float(value.strip()) if value and value.strip() else 0.0


def _import_flights(filename):
    file_path = _data_path(filename)
    with file_path.open("r", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        for row in reader:
            origin = Place.objects.filter(code=row["origin"].strip()).first()
            destination = Place.objects.filter(code=row["destination"].strip()).first()
            weekday = Week.objects.filter(number=int(row["depart_weekday"].strip())).first()
            if origin is None or destination is None or weekday is None:
                continue

            depart_time = datetime.strptime(row["depart_time"].strip(), "%H:%M:%S").time()
            duration = timedelta(
                hours=int(row["duration"].strip()[:2]),
                minutes=int(row["duration"].strip()[3:5]),
            )
            arrival_time = datetime.strptime(row["arrival_time"].strip(), "%H:%M:%S").time()
            flight_no = row["flight_no"].strip()

            new_flight, created = Flight.objects.get_or_create(
                origin=origin,
                destination=destination,
                depart_time=depart_time,
                arrival_time=arrival_time,
                plane=flight_no,
                airline=row["airline"].strip(),
                defaults={
                    "duration": duration,
                    "economy_fare": _fare(row.get("economy_fare")),
                    "business_fare": _fare(row.get("business_fare")),
                    "first_fare": _fare(row.get("first_fare")),
                },
            )
            if not created:
                new_flight.duration = duration
                new_flight.economy_fare = _fare(row.get("economy_fare"))
                new_flight.business_fare = _fare(row.get("business_fare"))
                new_flight.first_fare = _fare(row.get("first_fare"))
                new_flight.save()
            new_flight.depart_day.add(weekday)


def addDomesticFlights():
    _import_flights("domestic_flights.csv")


def addInternationalFlights():
    _import_flights("international_flights.csv")
