import csv
import io
import os
import urllib.request
import zipfile
from django.core.management.base import BaseCommand
from api.models import FuelStation

class Command(BaseCommand):
    help = 'Load fuel stations data and geocode them using simplemaps uscities database'

    def handle(self, *args, **options):
        self.stdout.write('Downloading simplemaps uscities database...')
        url = 'https://simplemaps.com/static/data/us-cities/1.78/basic/simplemaps_uscities_basicv1.78.zip'
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        
        city_coords = {}
        try:
            with urllib.request.urlopen(req) as response:
                with zipfile.ZipFile(io.BytesIO(response.read())) as z:
                    with z.open('uscities.csv') as f:
                        reader = csv.DictReader(io.TextIOWrapper(f, 'utf-8'))
                        for row in reader:
                            city = row['city'].lower().strip()
                            state_id = row['state_id'].lower().strip()
                            city_coords[(city, state_id)] = (float(row['lat']), float(row['lng']))
            self.stdout.write(self.style.SUCCESS(f'Successfully loaded {len(city_coords)} cities coordinates.'))
        except Exception as e:
            self.stderr.write(self.style.ERROR(f'Failed to download/parse simplemaps data: {e}'))
            return

        self.stdout.write('Loading fuel prices data...')
        csv_file_path = os.path.join(os.getcwd(), 'fuel-prices-for-be-assessment.csv')
        
        if not os.path.exists(csv_file_path):
            self.stderr.write(self.style.ERROR(f'File not found: {csv_file_path}'))
            return

        added = 0
        skipped = 0

        # We will bulk create for faster insertion, or update if exists
        stations_to_create = []
        existing_opis_ids = set(FuelStation.objects.values_list('opis_id', flat=True))

        with open(csv_file_path, mode='r', encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader) # Skip header
            for row in reader:
                if len(row) < 7:
                    continue
                opis_id = row[0].strip()
                name = row[1].strip()
                address = row[2].strip()
                city = row[3].strip()
                state = row[4].strip()
                rack_id = row[5].strip()
                try:
                    price = float(row[6].strip())
                except ValueError:
                    continue
                
                # Match coordinates
                coords = city_coords.get((city.lower(), state.lower()))
                lat = coords[0] if coords else None
                lon = coords[1] if coords else None
                
                if coords:
                    added += 1
                else:
                    skipped += 1
                
                if opis_id not in existing_opis_ids:
                    stations_to_create.append(FuelStation(
                        opis_id=opis_id,
                        name=name,
                        address=address,
                        city=city,
                        state=state,
                        rack_id=rack_id,
                        price=price,
                        lat=lat,
                        lon=lon
                    ))
                    existing_opis_ids.add(opis_id)
        
        if stations_to_create:
            FuelStation.objects.bulk_create(stations_to_create, batch_size=1000)
            
        self.stdout.write(self.style.SUCCESS(f'Successfully processed fuel stations. Added coordinates to {added} stations, missing coordinates for {skipped} stations. Created {len(stations_to_create)} new records.'))
