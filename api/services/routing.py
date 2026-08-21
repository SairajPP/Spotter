import requests
import math
from typing import List, Dict, Any
from geopy.geocoders import Nominatim
from api.models import FuelStation
import json

MAX_RANGE_MILES = 500
MPG = 10
TANK_CAPACITY_GALLONS = MAX_RANGE_MILES / MPG

def haversine(lat1, lon1, lat2, lon2):
    R = 3958.8 # Earth radius in miles
    dLat = math.radians(lat2 - lat1)
    dLon = math.radians(lon2 - lon1)
    a = math.sin(dLat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dLon/2)**2
    c = 2 * math.asin(math.sqrt(a))
    return R * c

def get_coordinates(location_str: str):
    geolocator = Nominatim(user_agent="fuel_route_app")
    loc = geolocator.geocode(location_str)
    if loc:
        return loc.latitude, loc.longitude
    return None

def get_osrm_route(start_coords, finish_coords):
    url = f"http://router.project-osrm.org/route/v1/driving/{start_coords[1]},{start_coords[0]};{finish_coords[1]},{finish_coords[0]}?overview=full&geometries=geojson"
    resp = requests.get(url)
    if resp.status_code == 200:
        data = resp.json()
        if data.get("routes"):
            return data["routes"][0]
    return None

def find_stations_along_route(route: Dict[Any, Any], max_distance_miles=10):
    geometry = route["geometry"]
    coords = geometry["coordinates"] # List of [lon, lat]
    
    # Calculate cumulative distance along the route
    route_points = []
    cum_dist = 0.0
    for i in range(len(coords)):
        lat = coords[i][1]
        lon = coords[i][0]
        if i > 0:
            prev_lat = coords[i-1][1]
            prev_lon = coords[i-1][0]
            dist = haversine(prev_lat, prev_lon, lat, lon)
            cum_dist += dist
        route_points.append((lat, lon, cum_dist))
    
    total_route_distance = cum_dist
    
    # Bounding box for filtering
    lats = [p[0] for p in route_points]
    lons = [p[1] for p in route_points]
    min_lat, max_lat = min(lats) - 0.5, max(lats) + 0.5
    min_lon, max_lon = min(lons) - 0.5, max(lons) + 0.5

    # Filter stations in bounding box
    stations_in_bbox = FuelStation.objects.filter(
        lat__gte=min_lat, lat__lte=max_lat,
        lon__gte=min_lon, lon__lte=max_lon
    ).exclude(lat__isnull=True).exclude(lon__isnull=True)

    stations_on_route = []
    
    for station in stations_in_bbox:
        # Find closest point on route
        min_dist_to_route = float('inf')
        dist_along_route = 0
        for p in route_points:
            d = haversine(station.lat, station.lon, p[0], p[1])
            if d < min_dist_to_route:
                min_dist_to_route = d
                dist_along_route = p[2]
        
        if min_dist_to_route <= max_distance_miles:
            stations_on_route.append({
                "id": station.opis_id,
                "name": station.name,
                "city": station.city,
                "state": station.state,
                "lat": station.lat,
                "lon": station.lon,
                "price": station.price,
                "dist_along_route": dist_along_route
            })
            
    # Sort by distance along the route
    stations_on_route.sort(key=lambda x: x["dist_along_route"])
    
    # Remove duplicates at similar distances (e.g., within 1 mile)
    filtered = []
    for s in stations_on_route:
        if not filtered or (s["dist_along_route"] - filtered[-1]["dist_along_route"]) > 1.0:
            filtered.append(s)
        else:
            if s["price"] < filtered[-1]["price"]:
                filtered[-1] = s
                
    return filtered, total_route_distance

def calculate_optimal_fuel_stops(stations, total_distance):
    # stations: list of dicts sorted by distance
    stops = []
    total_cost = 0.0
    current_fuel_gallons = 0.0 # Assume start empty or just need to compute total fuel
    
    # To properly simulate, we need a start point (dist=0). 
    # Let's say we have to buy fuel at the start or first available station.
    # The greedy approach:
    # 1. At current position, find the next cheapest station within range (500 miles).
    # 2. If a cheaper station exists, fill just enough to reach it.
    # 3. If no cheaper station exists, fill to max (50 gallons) and go to the cheapest available within range.
    
    current_dist = 0.0
    
    # If the first station is farther than 500 miles, impossible.
    if not stations or stations[0]["dist_along_route"] > MAX_RANGE_MILES:
        return [], 0.0, "No stations within range from start."
        
    current_station_idx = 0
    # Buy enough fuel at start to reach the first station (using a generic price, or assume 0 cost for initial? 
    # Or assume the first station is where we start buying. Let's just teleport to the first station and start calculation).
    # Actually, standard assumption: we arrive at the first station with 0 fuel, and we need to fill up.
    current_dist = stations[0]["dist_along_route"]
    
    while current_dist < total_distance:
        current_station = stations[current_station_idx]
        
        # Look ahead
        cheaper_station_idx = -1
        cheapest_reachable_idx = -1
        min_price = float('inf')
        
        for i in range(current_station_idx + 1, len(stations)):
            st = stations[i]
            dist_to_st = st["dist_along_route"] - current_dist
            if dist_to_st > MAX_RANGE_MILES:
                break
            
            if st["price"] < current_station["price"] and cheaper_station_idx == -1:
                cheaper_station_idx = i
                
            if st["price"] < min_price:
                min_price = st["price"]
                cheapest_reachable_idx = i
                
        # What if destination is within range?
        dist_to_dest = total_distance - current_dist
        if dist_to_dest <= MAX_RANGE_MILES:
            # We can reach destination.
            # Do we have a cheaper station before destination?
            if cheaper_station_idx != -1 and stations[cheaper_station_idx]["dist_along_route"] - current_dist < dist_to_dest:
                # Yes, fill just enough to reach the cheaper station
                target_dist = stations[cheaper_station_idx]["dist_along_route"] - current_dist
                fuel_needed = (target_dist / MPG) - current_fuel_gallons
                if fuel_needed > 0:
                    cost = fuel_needed * current_station["price"]
                    total_cost += cost
                    stops.append({"station": current_station, "gallons": fuel_needed, "cost": cost})
                    current_fuel_gallons += fuel_needed
                
                # drive
                current_fuel_gallons -= (target_dist / MPG)
                current_dist = stations[cheaper_station_idx]["dist_along_route"]
                current_station_idx = cheaper_station_idx
                continue
            else:
                # No cheaper station before destination, just fill enough to reach destination
                fuel_needed = (dist_to_dest / MPG) - current_fuel_gallons
                if fuel_needed > 0:
                    cost = fuel_needed * current_station["price"]
                    total_cost += cost
                    stops.append({"station": current_station, "gallons": fuel_needed, "cost": cost})
                break
                
        # If destination is NOT in range
        if cheaper_station_idx != -1:
            # Fill just enough to reach the cheaper station
            target_dist = stations[cheaper_station_idx]["dist_along_route"] - current_dist
            fuel_needed = (target_dist / MPG) - current_fuel_gallons
            if fuel_needed > 0:
                cost = fuel_needed * current_station["price"]
                total_cost += cost
                stops.append({"station": current_station, "gallons": fuel_needed, "cost": cost})
                current_fuel_gallons += fuel_needed
                
            # drive
            current_fuel_gallons -= (target_dist / MPG)
            current_dist = stations[cheaper_station_idx]["dist_along_route"]
            current_station_idx = cheaper_station_idx
        else:
            # No cheaper station in range. Fill tank to full!
            if cheapest_reachable_idx == -1:
                return stops, total_cost, "Cannot reach destination or next station (gap > 500 miles)."
                
            fuel_needed = TANK_CAPACITY_GALLONS - current_fuel_gallons
            if fuel_needed > 0:
                cost = fuel_needed * current_station["price"]
                total_cost += cost
                stops.append({"station": current_station, "gallons": fuel_needed, "cost": cost})
                current_fuel_gallons = TANK_CAPACITY_GALLONS
                
            # drive to the cheapest reachable station
            target_dist = stations[cheapest_reachable_idx]["dist_along_route"] - current_dist
            current_fuel_gallons -= (target_dist / MPG)
            current_dist = stations[cheapest_reachable_idx]["dist_along_route"]
            current_station_idx = cheapest_reachable_idx

    return stops, total_cost, None
