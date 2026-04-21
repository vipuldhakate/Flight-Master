from django.urls import path
from . import views

urlpatterns = [
    path('', views.index, name='index'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('register/', views.register_view, name='register'),
    path('query/<str:q>/', views.query, name='query'),
    path('search/', views.flight, name='flight_search'),
    path('review/', views.review, name='review'),
    path('book/', views.book, name='book'),
    path('payment/', views.payment, name='payment'),
    path('ticket/', views.get_ticket, name='get_ticket'),
    path('ticket/<str:ref>/', views.ticket_data, name='ticket_data'),
    path('bookings/', views.bookings, name='bookings'),
    path('cancel-ticket/', views.cancel_ticket, name='cancel_ticket'),
    path('resume-booking/', views.resume_booking, name='resume_booking'),
    path('contact/', views.contact, name='contact'),
    path('about/', views.about_us, name='about'),
]
