"""Approximate Bengaluru geography used to make synthetic fallbacks plausible.

Coordinates are approximate (±200 m). They shape synthetic layers only; real
downloads replace them. Lost-lake entries come from public reporting.
"""

# name, lon, lat, radius_m
LAKES = [
    ("Bellandur Lake", 77.665, 12.935, 1100), ("Varthur Lake", 77.742, 12.946, 700),
    ("Hebbal Lake", 77.588, 13.045, 450), ("Ulsoor Lake", 77.620, 12.983, 400),
    ("Madiwala Lake", 77.616, 12.905, 500), ("Sankey Tank", 77.574, 13.010, 250),
    ("Agara Lake", 77.640, 12.922, 350), ("Lalbagh Lake", 77.586, 12.947, 150),
    ("Yediyur Lake", 77.576, 12.930, 150), ("Puttenahalli Lake", 77.583, 12.890, 180),
    ("Hulimavu Lake", 77.606, 12.876, 400), ("Kaikondrahalli Lake", 77.710, 12.912, 250),
    ("Nagavara Lake", 77.619, 13.040, 300), ("Yelahanka Lake", 77.590, 13.098, 450),
    ("Jakkur Lake", 77.611, 13.071, 450), ("Kengeri Lake", 77.488, 12.913, 300),
    ("Doddanekundi Lake", 77.693, 12.973, 350), ("Kalkere Lake", 77.680, 13.040, 350),
    ("Bhattarahalli Lake", 77.712, 13.018, 200), ("Kundalahalli Lake", 77.717, 12.963, 200),
]

# name, now occupied by, lon, lat, radius_m
LOST_LAKES = [
    ("Dharmambudhi Tank", "Kempegowda Bus Station (Majestic)", 77.572, 12.977, 450),
    ("Sampangi Tank", "Sree Kanteerava Stadium", 77.593, 12.969, 300),
    ("Akkithimmanahalli Tank", "Hockey stadium, Shanthinagar", 77.600, 12.957, 250),
    ("Shoolay Tank", "Football stadium, Ashok Nagar", 77.606, 12.968, 200),
    ("Koramangala Tank", "National Dairy Research Institute", 77.626, 12.940, 350),
    ("Chellaghatta Tank", "Karnataka Golf Association course", 77.655, 12.957, 500),
    ("Siddapura Lake", "Jayanagar 1st Block", 77.587, 12.940, 250),
    ("Domlur Lake", "Domlur 2nd Stage", 77.640, 12.960, 250),
    ("Parangipalya Lake", "HSR Layout", 77.645, 12.912, 350),
    ("Chinnagara Lake", "Ejipura", 77.630, 12.943, 250),
    ("Sonnenahalli Lake", "Austin Town", 77.617, 12.960, 200),
]

# Main valleys (Koramangala–Challaghatta, Hebbal, Vrishabhavathi) as polylines, upstream -> downstream.
VALLEYS = [
    [(77.600, 13.000), (77.625, 12.960), (77.660, 12.935), (77.742, 12.946), (77.790, 12.930)],
    [(77.570, 13.010), (77.588, 13.045), (77.619, 13.040), (77.680, 13.060), (77.790, 13.100)],
    [(77.570, 12.980), (77.540, 12.950), (77.520, 12.920), (77.470, 12.880)],
    [(77.598, 12.970), (77.615, 12.935), (77.640, 12.922), (77.660, 12.935)],
]
RIDGE = [(77.520, 13.120), (77.585, 13.000), (77.590, 12.930), (77.580, 12.850)]

PARKS = [  # tree cover hotspots: lon, lat, radius_m
    (77.593, 12.976, 650), (77.585, 12.950, 500), (77.567, 13.020, 650), (77.575, 13.075, 1000),
    (77.520, 12.885, 1000), (77.640, 13.000, 400), (77.665, 12.957, 450),
]

# Aerodromes for the simplified height-limit rule: name, lon, lat, elevation_m
AERODROMES = [
    ("HAL Airport", 77.6682, 12.9499, 888),
    ("Yelahanka Air Force Station", 77.6060, 13.1355, 887),
    ("Kempegowda International Airport", 77.7066, 13.1986, 915),
]
