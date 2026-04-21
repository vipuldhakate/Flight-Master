from datetime import date, time, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Flight, Place, Ticket, Week
from .views import ensure_initial_data


class FlightFlowTests(TestCase):
    def setUp(self):
        self.week = Week.objects.create(number=0, name="Monday")
        self.origin = Place.objects.create(
            city="Delhi",
            airport="Indira Gandhi International",
            code="DEL",
            country="India",
        )
        self.destination = Place.objects.create(
            city="Mumbai",
            airport="Chhatrapati Shivaji Maharaj International",
            code="BOM",
            country="India",
        )
        self.flight = Flight.objects.create(
            origin=self.origin,
            destination=self.destination,
            depart_time=time(10, 30),
            duration=timedelta(hours=2, minutes=15),
            arrival_time=time(12, 45),
            plane="AI101",
            airline="Air India",
            economy_fare=5400,
            business_fare=9200,
            first_fare=14000,
        )
        self.flight.depart_day.add(self.week)

        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="vipul",
            email="vipul@example.com",
            password="strong-pass-123",
        )

    def test_public_pages_load(self):
        for path in ["/", "/login/", "/register/", "/contact/", "/about/"]:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)

    def test_index_post_redirects_to_search(self):
        response = self.client.post("/", {
            "Origin": "DEL",
            "Destination": "BOM",
            "DepartDate": "2026-04-20",
            "SeatClass": "economy",
            "TripType": "1",
        })
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("flight_search"), response["Location"])

    def test_booking_and_payment_flow(self):
        self.client.login(username="vipul", password="strong-pass-123")

        search_response = self.client.get(reverse("flight_search"), {
            "Origin": "DEL",
            "Destination": "BOM",
            "DepartDate": "2026-04-20",
            "SeatClass": "economy",
            "TripType": "1",
        })
        self.assertEqual(search_response.status_code, 200)
        self.assertContains(search_response, "Air India")

        review_response = self.client.get(reverse("review"), {
            "flight1Id": self.flight.id,
            "flight1Date": "20-04-2026",
            "seatClass": "Economy",
        })
        self.assertEqual(review_response.status_code, 200)

        book_response = self.client.post(reverse("book"), {
            "flight1": self.flight.id,
            "flight1Date": "20-04-2026",
            "flight1Class": "Economy",
            "passengersCount": "1",
            "passenger1FName": "Vipul",
            "passenger1LName": "Dhakate",
            "passenger1Gender": "male",
            "mobile": "9999999999",
            "email": "vipul@example.com",
        })
        self.assertEqual(book_response.status_code, 200)
        ticket = Ticket.objects.get()
        self.assertEqual(ticket.status, "PENDING")
        self.assertEqual(ticket.total_fare, 5500)

        payment_response = self.client.post(reverse("payment"), {
            "ticket": ticket.id,
            "fare": "5500",
            "cardNumber": "4111111111111111",
            "cardHolderName": "Vipul Dhakate",
            "expMonth": "12",
            "expYear": "2030",
            "cvv": "123",
        })
        ticket.refresh_from_db()
        self.assertEqual(payment_response.status_code, 200)
        self.assertEqual(ticket.status, "CONFIRMED")

        pdf_response = self.client.get(reverse("get_ticket"), {"ref": ticket.ref_no})
        self.assertEqual(pdf_response.status_code, 200)
        self.assertEqual(pdf_response["Content-Type"], "application/pdf")
        self.assertIn(f'ticket-{ticket.ref_no}.pdf', pdf_response["Content-Disposition"])
        self.assertTrue(pdf_response.content.startswith(b"%PDF-"))

    def test_multiple_passengers_can_be_booked_together(self):
        self.client.login(username="vipul", password="strong-pass-123")

        response = self.client.post(reverse("book"), {
            "flight1": self.flight.id,
            "flight1Date": "20-04-2026",
            "flight1Class": "Economy",
            "passengersCount": "2",
            "passenger1FName": "Vipul",
            "passenger1LName": "Dhakate",
            "passenger1Gender": "male",
            "passenger2FName": "Aditi",
            "passenger2LName": "Dhakate",
            "passenger2Gender": "female",
            "mobile": "9999999999",
            "email": "vipul@example.com",
        })

        self.assertEqual(response.status_code, 200)
        ticket = Ticket.objects.get()
        self.assertEqual(ticket.passengers.count(), 2)
        self.assertEqual(ticket.total_fare, 10900)

    def test_search_accepts_city_names(self):
        response = self.client.get(reverse("flight_search"), {
            "Origin": "Delhi",
            "Destination": "Mumbai",
            "DepartDate": "2026-04-20",
            "SeatClass": "economy",
            "TripType": "1",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Air India")

    def test_search_handles_unknown_places_without_crashing(self):
        response = self.client.get(reverse("flight_search"), {
            "Origin": "Nagpur",
            "Destination": "Pune",
            "DepartDate": "2026-04-22",
            "SeatClass": "economy",
            "TripType": "2",
            "ReturnDate": "2026-04-23",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "could not find one or both airports")


class CsvSeedTests(TestCase):
    def test_ensure_initial_data_imports_csv_dummy_data(self):
        self.assertEqual(Week.objects.count(), 0)
        self.assertEqual(Place.objects.count(), 0)
        self.assertEqual(Flight.objects.count(), 0)

        ensure_initial_data()

        self.assertGreater(Week.objects.count(), 0)
        self.assertGreater(Place.objects.count(), 0)
        self.assertGreater(Flight.objects.count(), 0)
        self.assertTrue(Place.objects.filter(code="PNQ").exists())
