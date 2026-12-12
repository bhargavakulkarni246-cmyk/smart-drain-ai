# Multi-waypoint Bengaluru Raja Kaluve Stormwater Valley Geometry
# Follows authentic drainage corridors across Vrishabhavathi, K&C (Koramangala-Challaghatta), and Hebbal valleys.

RAJAKALUVE_SEGMENTS = {
    "BSG-01->BSG-02": {
        "valley": "Vrishabhavathi–Basavanagudi Sub-Valley",
        "waypoints": [
            [12.9415, 77.5659],  # BMSCE Main Gate
            [12.9426, 77.5681],  # Bull Temple bend
            [12.9432, 77.5706],  # Bugle Rock / Ramakrishna Ashram
            [12.9435, 77.5732],  # Gandhi Bazaar
        ],
    },
    "BSG-02->BSG-03": {
        "valley": "Basavanagudi–Lalbagh Feeder",
        "waypoints": [
            [12.9435, 77.5732],  # Gandhi Bazaar
            [12.9446, 77.5762],  # DVG / Tagore Underpass bend
            [12.9455, 77.5784],  # Mavalli / Lalbagh West approach
            [12.9462, 77.5802],  # Lalbagh West Gate
        ],
    },
    "BSG-03->BLR-05": {
        "valley": "Lalbagh–Shantinagar Valley",
        "waypoints": [
            [12.9462, 77.5802],  # Lalbagh West Gate
            [12.9488, 77.5858],  # Lalbagh Lake North edge
            [12.9522, 77.5912],  # Double Road / Wilson Garden
            [12.9550, 77.5960],  # Shantinagar Valley
        ],
    },
    "BLR-06->BLR-04": {
        "valley": "Sankey–Majestic Raja Kaluve",
        "waypoints": [
            [13.0068, 77.5692],  # Malleshwaram 18th Cross
            [12.9942, 77.5718],  # Malleshwaram / Mantri bend
            [12.9785, 77.5732],  # Anand Rao / Chickpet valley
            [12.9634, 77.5756],  # Majestic / KR Market
        ],
    },
    "BLR-04->BLR-05": {
        "valley": "Central–K&C Ridge Connector",
        "waypoints": [
            [12.9634, 77.5756],  # Majestic / KR Market
            [12.9612, 77.5842],  # Town Hall / Sampangi Tank basin
            [12.9582, 77.5905],  # Richmond / Kanteerava corridor
            [12.9550, 77.5960],  # Shantinagar Valley
        ],
    },
    "BLR-05->BLR-07": {
        "valley": "Koramangala Main Raja Kaluve",
        "waypoints": [
            [12.9550, 77.5960],  # Shantinagar Valley
            [12.9475, 77.6065],  # Adugodi / Langford valley
            [12.9408, 77.6152],  # Ejipura / NGV canal
            [12.9352, 77.6245],  # Koramangala 4th Block
        ],
    },
    "BLR-07->BLR-08": {
        "valley": "Koramangala–Silk Board Spillway",
        "waypoints": [
            [12.9352, 77.6245],  # Koramangala 4th Block
            [12.9278, 77.6258],  # Madiwala Lake west channel
            [12.9218, 77.6249],  # BTM–Silk Board approach
            [12.9177, 77.6238],  # Silk Board Junction
        ],
    },
    "BLR-08->BLR-09": {
        "valley": "Agara–Bellandur K&C Trunk",
        "waypoints": [
            [12.9177, 77.6238],  # Silk Board Junction
            [12.9215, 77.6388],  # Agara Lake feeder
            [12.9248, 77.6552],  # Iblur / ORR canal
            [12.9279, 77.6762],  # Bellandur / Ecospace ORR
        ],
    },
    "BLR-10->BLR-09": {
        "valley": "Challaghatta–Bellandur Valley",
        "waypoints": [
            [12.9784, 77.6408],  # Indiranagar 100ft Rd
            [12.9628, 77.6485],  # Domlur / EGL Golf Link canal
            [12.9455, 77.6618],  # Challaghatta–Bellandur north inlet
            [12.9279, 77.6762],  # Bellandur / Ecospace ORR
        ],
    },
    "BLR-13->BLR-14": {
        "valley": "Jayanagar–Madiwala Feeder",
        "waypoints": [
            [12.9298, 77.5835],  # Jayanagar 4th Block
            [12.9242, 77.5935],  # East End Circle
            [12.9195, 77.6028],  # BTM 2nd Stage
            [12.9166, 77.6101],  # Madiwala Channel
        ],
    },
    "BLR-14->BLR-08": {
        "valley": "Madiwala–Silk Board Overflow Canal",
        "waypoints": [
            [12.9166, 77.6101],  # BTM & Madiwala
            [12.9168, 77.6168],  # Madiwala Lake Weir
            [12.9177, 77.6238],  # Silk Board Junction
        ],
    },
    "BLR-15->BLR-05": {
        "valley": "Cubbon–Sampangi–Shantinagar Drain",
        "waypoints": [
            [12.9794, 77.5912],  # Vidhana Soudha
            [12.9718, 77.5940],  # Cubbon Park / Kasturba Rd
            [12.9635, 77.5948],  # Hudson Circle / Kanteerava
            [12.9550, 77.5960],  # Shantinagar Valley
        ],
    },
    "BLR-16->BLR-10": {
        "valley": "Shivajinagar–Ulsoor–Indiranagar Canal",
        "waypoints": [
            [12.9838, 77.6145],  # Shivajinagar / Ulsoor West
            [12.9825, 77.6255],  # Ulsoor Lake North Weir
            [12.9784, 77.6408],  # Indiranagar 100ft Rd
        ],
    },
    "BLR-17->BLR-09": {
        "valley": "Marathahalli–Bellandur–Varthur Valley",
        "waypoints": [
            [12.9569, 77.7011],  # Marathahalli Bridge
            [12.9468, 77.6922],  # Kadubeesanahalli ORR
            [12.9365, 77.6845],  # Ecoworld / Devarabeesanahalli
            [12.9279, 77.6762],  # Bellandur / Ecospace
        ],
    },
    "BLR-18->BLR-12": {
        "valley": "Hebbal–Nagawara High-Risk Valley",
        "waypoints": [
            [13.0456, 77.6203],  # Manyata Tech Park / Nagawara
            [13.0422, 77.6122],  # Nagawara Lake Outfall
            [13.0385, 77.6042],  # Veerannapalya ORR
            [13.0358, 77.5970],  # Hebbal Flyover Valley
        ],
    },
    "BLR-19->BLR-12": {
        "valley": "Yelahanka–Jakkur–Hebbal Trunk",
        "waypoints": [
            [13.1007, 77.5963],  # Yelahanka / Kogilu
            [13.0762, 77.5968],  # Jakkur Lake Weir
            [13.0558, 77.5972],  # Sahakaranagar / Hebbal North
            [13.0358, 77.5970],  # Hebbal Flyover
        ],
    },
}


def get_rajakaluve_waypoints(from_code: str, to_code: str, fallback_coords: list[list[float]]) -> dict:
    key = f"{from_code}->{to_code}"
    if key in RAJAKALUVE_SEGMENTS:
        return RAJAKALUVE_SEGMENTS[key]
    return {"valley": "Municipal Storm Drain", "waypoints": fallback_coords}
