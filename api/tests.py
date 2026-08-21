from django.test import TestCase
from api.services.routing import calculate_optimal_fuel_stops
from api.models import FuelStation

class RoutingServiceTests(TestCase):
    def test_calculate_optimal_fuel_stops(self):
        stations = [
            {"id": "1", "price": 3.0, "dist_along_route": 10},
            {"id": "2", "price": 2.5, "dist_along_route": 200},
            {"id": "3", "price": 3.5, "dist_along_route": 600},
            {"id": "4", "price": 2.0, "dist_along_route": 1000},
        ]
        total_distance = 1200
        
        stops, cost, error = calculate_optimal_fuel_stops(stations, total_distance)
        self.assertIsNone(error)
        self.assertTrue(len(stops) > 0)
        self.assertTrue(cost > 0)

    def test_unreachable_destination(self):
        stations = [
            {"id": "1", "price": 3.0, "dist_along_route": 10},
            {"id": "2", "price": 2.5, "dist_along_route": 600}, # Gap > 500
        ]
        total_distance = 1000
        stops, cost, error = calculate_optimal_fuel_stops(stations, total_distance)
        self.assertIsNotNone(error)

