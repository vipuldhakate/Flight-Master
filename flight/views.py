import math
from datetime import datetime
from urllib.parse import urlencode

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt

from flight.utils import (
    addDomesticFlights,
    addInternationalFlights,
    addPlaces,
    createWeekDays,
    syncWeekDays,
)

from .constant import FEE
from .models import *
from .utils import createticket, generate_ticket_pdf, render_to_pdf


def ensure_initial_data():
    """Populate lookup tables when an explicit setup step calls this helper."""
    try:
        if not Week.objects.exists():
            createWeekDays()
        else:
            syncWeekDays()

        if not Place.objects.exists():
            addPlaces()

        if not Flight.objects.exists():
            addDomesticFlights()
            addInternationalFlights()
    except Exception:
        pass


def _flight_week_number(date_value):
    # CSV and imported data use Sunday=0, Monday=1, ..., Saturday=6.
    return (date_value.weekday() + 1) % 7


def index(request):
    today = datetime.now().date()
    min_date = today.isoformat()
    max_month = today.month + 3
    max_year = today.year if max_month <= 12 else today.year + 1
    if max_month > 12:
        max_month -= 12
    max_date = f"{max_year}-{max_month:02d}-{today.day:02d}"

    if request.method == "GET":
        return render(request, "flight/index.html", {
            "min_date": min_date,
            "max_date": max_date,
        })

    if request.method == "POST":
        payload = {
            "Origin": request.POST.get("Origin"),
            "Destination": request.POST.get("Destination"),
            "DepartDate": request.POST.get("DepartDate"),
            "SeatClass": request.POST.get("SeatClass"),
            "TripType": request.POST.get("TripType"),
        }
        if payload["TripType"] == "2":
            payload["ReturnDate"] = request.POST.get("ReturnDate")
        return HttpResponseRedirect(f"{reverse('flight_search')}?{urlencode(payload)}")

    return render(request, "flight/index.html", {
        "min_date": min_date,
        "max_date": max_date,
    })


def login_view(request):
    if request.method == "POST":
        username = request.POST["username"]
        password = request.POST["password"]
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return HttpResponseRedirect(reverse("index"))

        return render(request, "flight/login.html", {
            "message": "Invalid username or password."
        })

    if request.user.is_authenticated:
        return HttpResponseRedirect(reverse("index"))
    return render(request, "flight/login.html")


def register_view(request):
    if request.method == "POST":
        fname = request.POST["firstname"]
        lname = request.POST["lastname"]
        username = request.POST["username"]
        email = request.POST["email"]

        password = request.POST["password"]
        confirmation = request.POST["confirmation"]
        if password != confirmation:
            return render(request, "flight/register.html", {
                "message": "Password must match."
            })

        try:
            User = get_user_model()
            user = User.objects.create_user(username, email, password)
            user.first_name = fname
            user.last_name = lname
            user.save()
        except Exception:
            return render(request, "flight/register.html", {
                "message": "Username already taken."
            })
        login(request, user)
        return HttpResponseRedirect(reverse("index"))

    return render(request, "flight/register.html")


def logout_view(request):
    logout(request)
    return HttpResponseRedirect(reverse("index"))


def query(request, q):
    ensure_initial_data()
    places = Place.objects.all()
    filters = []
    q = q.lower()
    for place in places:
        if (
            q in place.city.lower()
            or q in place.airport.lower()
            or q in place.code.lower()
            or q in place.country.lower()
        ):
            filters.append(place)
    return JsonResponse(
        [
            {
                "code": place.code,
                "city": place.city,
                "country": place.country,
            }
            for place in filters
        ],
        safe=False,
    )


def resolve_place(raw_value):
    if not raw_value:
        return None

    value = raw_value.strip()
    if not value:
        return None

    return Place.objects.filter(
        Q(code__iexact=value)
        | Q(city__iexact=value)
        | Q(airport__iexact=value)
    ).first()


@csrf_exempt
def flight(request):
    ensure_initial_data()
    o_place = request.GET.get("Origin")
    d_place = request.GET.get("Destination")
    trip_type = request.GET.get("TripType")
    departdate = request.GET.get("DepartDate")
    depart_date = datetime.strptime(departdate, "%Y-%m-%d")
    origin = resolve_place(o_place)
    destination = resolve_place(d_place)
    if origin is None or destination is None:
        return render(request, "flight/search.html", {
            "flights": [],
            "flights2": [],
            "origin": origin,
            "destination": destination,
            "origin_query": o_place,
            "destination_query": d_place,
            "seat": (request.GET.get("SeatClass") or "").capitalize(),
            "trip_type": trip_type,
            "depart_date": depart_date,
            "return_date": None,
            "max_price": 0,
            "min_price": 0,
            "max_price2": 0,
            "min_price2": 0,
            "message": "We could not find one or both airports. Please enter a valid city or airport code.",
        })

    return_date = None
    if trip_type == "2":
        returndate = request.GET.get("ReturnDate")
        return_date = datetime.strptime(returndate, "%Y-%m-%d")
        flightday2 = Week.objects.get(number=_flight_week_number(return_date))
        origin2 = destination
        destination2 = origin
    seat = request.GET.get("SeatClass")

    flightday = Week.objects.get(number=_flight_week_number(depart_date))
    if seat == "economy":
        flights = Flight.objects.filter(
            depart_day=flightday,
            origin=origin,
            destination=destination,
        ).exclude(economy_fare=0).order_by("economy_fare")
        try:
            max_price = flights.last().economy_fare
            min_price = flights.first().economy_fare
        except Exception:
            max_price = 0
            min_price = 0

        if trip_type == "2":
            flights2 = Flight.objects.filter(
                depart_day=flightday2,
                origin=origin2,
                destination=destination2,
            ).exclude(economy_fare=0).order_by("economy_fare")
            try:
                max_price2 = flights2.last().economy_fare
                min_price2 = flights2.first().economy_fare
            except Exception:
                max_price2 = 0
                min_price2 = 0

    elif seat == "business":
        flights = Flight.objects.filter(
            depart_day=flightday,
            origin=origin,
            destination=destination,
        ).exclude(business_fare=0).order_by("business_fare")
        try:
            max_price = flights.last().business_fare
            min_price = flights.first().business_fare
        except Exception:
            max_price = 0
            min_price = 0

        if trip_type == "2":
            flights2 = Flight.objects.filter(
                depart_day=flightday2,
                origin=origin2,
                destination=destination2,
            ).exclude(business_fare=0).order_by("business_fare")
            try:
                max_price2 = flights2.last().business_fare
                min_price2 = flights2.first().business_fare
            except Exception:
                max_price2 = 0
                min_price2 = 0

    elif seat == "first":
        flights = Flight.objects.filter(
            depart_day=flightday,
            origin=origin,
            destination=destination,
        ).exclude(first_fare=0).order_by("first_fare")
        try:
            max_price = flights.last().first_fare
            min_price = flights.first().first_fare
        except Exception:
            max_price = 0
            min_price = 0

        if trip_type == "2":
            flights2 = Flight.objects.filter(
                depart_day=flightday2,
                origin=origin2,
                destination=destination2,
            ).exclude(first_fare=0).order_by("first_fare")
            try:
                max_price2 = flights2.last().first_fare
                min_price2 = flights2.first().first_fare
            except Exception:
                max_price2 = 0
                min_price2 = 0
    else:
        flights = Flight.objects.none()
        max_price = 0
        min_price = 0

    if trip_type == "2":
        return render(request, "flight/search.html", {
            "flights": flights,
            "origin": origin,
            "destination": destination,
            "flights2": flights2,
            "origin2": origin2,
            "destination2": destination2,
            "seat": seat.capitalize(),
            "trip_type": trip_type,
            "depart_date": depart_date,
            "return_date": return_date,
            "max_price": math.ceil(max_price / 100) * 100,
            "min_price": math.floor(min_price / 100) * 100,
            "max_price2": math.ceil(max_price2 / 100) * 100,
            "min_price2": math.floor(min_price2 / 100) * 100,
        })
    return render(request, "flight/search.html", {
        "flights": flights,
        "origin": origin,
        "destination": destination,
        "seat": seat.capitalize(),
        "trip_type": trip_type,
        "depart_date": depart_date,
        "return_date": return_date,
        "max_price": math.ceil(max_price / 100) * 100,
        "min_price": math.floor(min_price / 100) * 100,
    })


def review(request):
    flight_1 = request.GET.get("flight1Id")
    date1 = request.GET.get("flight1Date")
    seat = request.GET.get("seatClass")
    round_trip = False
    if request.GET.get("flight2Id"):
        round_trip = True

    if round_trip:
        flight_2 = request.GET.get("flight2Id")
        date2 = request.GET.get("flight2Date")

    if request.user.is_authenticated:
        flight1 = Flight.objects.get(id=flight_1)
        flight1ddate = datetime(
            int(date1.split("-")[2]),
            int(date1.split("-")[1]),
            int(date1.split("-")[0]),
            flight1.depart_time.hour,
            flight1.depart_time.minute,
        )
        flight1adate = flight1ddate + flight1.duration
        flight2 = None
        flight2ddate = None
        flight2adate = None
        if round_trip:
            flight2 = Flight.objects.get(id=flight_2)
            flight2ddate = datetime(
                int(date2.split("-")[2]),
                int(date2.split("-")[1]),
                int(date2.split("-")[0]),
                flight2.depart_time.hour,
                flight2.depart_time.minute,
            )
            flight2adate = flight2ddate + flight2.duration
        if round_trip:
            return render(request, "flight/book.html", {
                "flight1": flight1,
                "flight2": flight2,
                "flight1ddate": flight1ddate,
                "flight1adate": flight1adate,
                "flight2ddate": flight2ddate,
                "flight2adate": flight2adate,
                "seat": seat,
                "fee": FEE,
            })
        return render(request, "flight/book.html", {
            "flight1": flight1,
            "flight1ddate": flight1ddate,
            "flight1adate": flight1adate,
            "seat": seat,
            "fee": FEE,
        })
    return HttpResponseRedirect(reverse("login"))


def book(request):
    if request.method == "POST":
        if request.user.is_authenticated:
            flight_1 = request.POST.get("flight1")
            flight_1date = request.POST.get("flight1Date")
            flight_1class = request.POST.get("flight1Class")
            f2 = False
            if request.POST.get("flight2"):
                flight_2 = request.POST.get("flight2")
                flight_2date = request.POST.get("flight2Date")
                flight_2class = request.POST.get("flight2Class")
                f2 = True
            countrycode = request.POST.get("countryCode", "")
            mobile = request.POST["mobile"]
            email = request.POST["email"]
            flight1 = Flight.objects.get(id=flight_1)
            if f2:
                flight2 = Flight.objects.get(id=flight_2)
            passengerscount = request.POST["passengersCount"]
            passengers = []
            for i in range(1, int(passengerscount) + 1):
                fname = request.POST[f"passenger{i}FName"]
                lname = request.POST[f"passenger{i}LName"]
                gender = request.POST[f"passenger{i}Gender"]
                passengers.append(
                    Passenger.objects.create(
                        first_name=fname,
                        last_name=lname,
                        gender=gender.lower(),
                    )
                )
            coupon = request.POST.get("coupon")

            try:
                ticket1 = createticket(
                    request.user,
                    passengers,
                    passengerscount,
                    flight1,
                    flight_1date,
                    flight_1class,
                    coupon,
                    countrycode,
                    email,
                    mobile,
                )
                if f2:
                    ticket2 = createticket(
                        request.user,
                        passengers,
                        passengerscount,
                        flight2,
                        flight_2date,
                        flight_2class,
                        coupon,
                        countrycode,
                        email,
                        mobile,
                    )

                if flight_1class == "Economy":
                    if f2:
                        fare = (
                            flight1.economy_fare * int(passengerscount)
                            + flight2.economy_fare * int(passengerscount)
                        )
                    else:
                        fare = flight1.economy_fare * int(passengerscount)
                elif flight_1class == "Business":
                    if f2:
                        fare = (
                            flight1.business_fare * int(passengerscount)
                            + flight2.business_fare * int(passengerscount)
                        )
                    else:
                        fare = flight1.business_fare * int(passengerscount)
                elif flight_1class == "First":
                    if f2:
                        fare = (
                            flight1.first_fare * int(passengerscount)
                            + flight2.first_fare * int(passengerscount)
                        )
                    else:
                        fare = flight1.first_fare * int(passengerscount)
                else:
                    fare = 0
            except Exception as e:
                return HttpResponse(str(e))

            if f2:
                return render(request, "flight/payment.html", {
                    "fare": fare + FEE,
                    "ticket": ticket1.id,
                    "ticket2": ticket2.id,
                })
            return render(request, "flight/payment.html", {
                "fare": fare + FEE,
                "ticket": ticket1.id,
            })
        return HttpResponseRedirect(reverse("login"))
    return HttpResponse("Method must be post.")


def payment(request):
    if request.user.is_authenticated:
        if request.method == "POST":
            ticket_id = request.POST["ticket"]
            t2 = False
            if request.POST.get("ticket2"):
                ticket2_id = request.POST["ticket2"]
                t2 = True

            try:
                ticket = Ticket.objects.get(id=ticket_id)
                ticket.status = "CONFIRMED"
                ticket.booking_date = timezone.now()
                ticket.save()
                if t2:
                    ticket2 = Ticket.objects.get(id=ticket2_id)
                    ticket2.status = "CONFIRMED"
                    ticket2.save()
                    return render(request, "flight/payment_process.html", {
                        "ticket1": ticket,
                        "ticket2": ticket2,
                    })
                return render(request, "flight/payment_process.html", {
                    "ticket1": ticket,
                    "ticket2": "",
                })
            except Exception as e:
                return HttpResponse(str(e))
        return HttpResponse("Method must be post.")
    return HttpResponseRedirect(reverse("login"))


def ticket_data(request, ref):
    ticket = Ticket.objects.get(ref_no=ref)
    return JsonResponse({
        "ref": ticket.ref_no,
        "from": ticket.flight.origin.code,
        "to": ticket.flight.destination.code,
        "flight_date": ticket.flight_ddate,
        "status": ticket.status,
    })


@csrf_exempt
def get_ticket(request):
    ref = request.GET.get("ref")
    ticket1 = Ticket.objects.get(ref_no=ref)
    pdf = generate_ticket_pdf(ticket1)
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="ticket-{ticket1.ref_no}.pdf"'
    return response


def bookings(request):
    if request.user.is_authenticated:
        tickets = Ticket.objects.filter(user=request.user).order_by("-booking_date")
        return render(request, "flight/bookings.html", {
            "page": "bookings",
            "tickets": tickets,
        })
    return HttpResponseRedirect(reverse("login"))


@csrf_exempt
def cancel_ticket(request):
    if request.method == "POST":
        if request.user.is_authenticated:
            ref = request.POST["ref"]
            try:
                ticket = Ticket.objects.get(ref_no=ref)
                if ticket.user == request.user:
                    ticket.status = "CANCELLED"
                    ticket.save()
                    return JsonResponse({"success": True})
                return JsonResponse({
                    "success": False,
                    "error": "User unauthorised",
                })
            except Exception as e:
                return JsonResponse({
                    "success": False,
                    "error": str(e),
                })
        return HttpResponse("User unauthorised")
    return HttpResponse("Method must be POST.")


def resume_booking(request):
    if request.method == "POST":
        if request.user.is_authenticated:
            ref = request.POST["ref"]
            ticket = Ticket.objects.get(ref_no=ref)
            if ticket.user == request.user:
                return render(request, "flight/payment.html", {
                    "fare": ticket.total_fare,
                    "ticket": ticket.id,
                })
            return HttpResponse("User unauthorised")
        return HttpResponseRedirect(reverse("login"))
    return HttpResponse("Method must be post.")


def contact(request):
    return render(request, "flight/contact.html")


def privacy_policy(request):
    return render(request, "flight/privacy-policy.html")


def terms_and_conditions(request):
    return render(request, "flight/terms.html")


def about_us(request):
    return render(request, "flight/about.html")
