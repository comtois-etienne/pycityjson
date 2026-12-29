"""
Attribute types and measurement units. Factors convert displayed values to metric storage values.
"""

ATTRIBUTE_TYPES = (
    'Text', 'Integer', 'Number', 'Length', 'Distance', 'Speed', 'Volume', 'Time',
    'Cost per Area', 'Area', 'Angle', 'Slope', 'Currency', 'Mass Density', 'URL',
    'Image', 'Boolean', 'Multiline Text', 'Date', 'Object Reference',
)

# Attribute types renamed since older projects were saved.
LEGACY_ATTRIBUTE_TYPES = {'Object': 'Object Reference', 'Yes/No': 'Boolean'}

UNIT_OPTIONS = {
    'Length': {'metric': {'m': 1, 'mm': 0.001, 'cm': 0.01, 'km': 1000},
               'imperial': {'ft': 0.3048, 'in': 0.0254, 'yd': 0.9144, 'mi': 1609.344}},
    'Distance': {'metric': {'m': 1, 'mm': 0.001, 'cm': 0.01, 'km': 1000},
                 'imperial': {'ft': 0.3048, 'in': 0.0254, 'yd': 0.9144, 'mi': 1609.344}},
    'Speed': {'metric': {'m/s': 1, 'km/h': 1 / 3.6},
              'imperial': {'ft/s': 0.3048, 'mph': 0.44704}},
    'Volume': {'metric': {'m³': 1, 'L': 0.001}, 'imperial': {'ft³': 0.028316846592, 'in³': 0.000016387064}},
    'Time': {'metric': {'s': 1, 'min': 60, 'h': 3600}},
    'Cost per Area': {'metric': {'/m²': 1}, 'imperial': {'/ft²': 1 / 0.09290304}},
    'Area': {'metric': {'m²': 1, 'mm²': 0.000001, 'cm²': 0.0001},
             'imperial': {'ft²': 0.09290304, 'in²': 0.00064516}},
    'Angle': {'metric': {'°': 1, 'rad': 180 / 3.141592653589793}},
    'Slope': {'metric': {'%': 1, 'ratio': 100}},
    'Mass Density': {'metric': {'kg/m³': 1}, 'imperial': {'lb/ft³': 16.01846337396014}},
    'Date': {'format': {'YYYY-MM-DD': 1, 'DD/MM/YYYY': 1, 'MM/DD/YYYY': 1, 'YYYY/MM/DD': 1}},
}

# One 1/1024 inch is exactly 0.0000248046875 m, so 13 decimals store every multiple of it without loss.
STORED_DECIMALS = 13
# Conversions between units are only meaningful to this many digits; the rest is floating-point noise.
DISPLAY_DIGITS = 12

NUMERIC_TYPES = ('Integer', 'Number', 'Length', 'Distance', 'Speed', 'Volume', 'Time',
                 'Cost per Area', 'Area', 'Angle', 'Slope', 'Currency', 'Mass Density')
PRECISION_TYPES = tuple(kind for kind in NUMERIC_TYPES if kind != 'Integer')
