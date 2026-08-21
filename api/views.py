from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from api.services.routing import get_coordinates, get_osrm_route, find_stations_along_route, calculate_optimal_fuel_stops

class RouteAPIView(APIView):
    def get(self, request):
        start_location = request.query_params.get('start')
        finish_location = request.query_params.get('finish')

        if not start_location or not finish_location:
            return Response({"error": "Please provide 'start' and 'finish' locations."}, status=status.HTTP_400_BAD_REQUEST)

        # Geocode
        start_coords = get_coordinates(start_location)
        finish_coords = get_coordinates(finish_location)

        if not start_coords:
            return Response({"error": f"Could not geocode start location: {start_location}"}, status=status.HTTP_400_BAD_REQUEST)
        
        if not finish_coords:
            return Response({"error": f"Could not geocode finish location: {finish_location}"}, status=status.HTTP_400_BAD_REQUEST)

        # Get Route
        route = get_osrm_route(start_coords, finish_coords)
        if not route:
            return Response({"error": "Could not find a route between the locations."}, status=status.HTTP_400_BAD_REQUEST)

        # Find stations and calculate optimal stops
        stations, total_distance = find_stations_along_route(route, max_distance_miles=5)
        
        stops, total_cost, error = calculate_optimal_fuel_stops(stations, total_distance)

        if error:
            return Response({"error": error, "route_geometry": route["geometry"]}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            "route_geometry": route["geometry"],
            "total_distance_miles": round(total_distance, 2),
            "total_cost": round(total_cost, 2),
            "fuel_stops": [
                {
                    "station_id": stop["station"]["id"],
                    "station_name": stop["station"]["name"],
                    "city": stop["station"]["city"],
                    "state": stop["station"]["state"],
                    "lat": stop["station"]["lat"],
                    "lon": stop["station"]["lon"],
                    "price_per_gallon": stop["station"]["price"],
                    "gallons_filled": round(stop["gallons"], 2),
                    "cost": round(stop["cost"], 2),
                    "distance_along_route": round(stop["station"]["dist_along_route"], 2)
                } for stop in stops
            ]
        }, status=status.HTTP_200_OK)

