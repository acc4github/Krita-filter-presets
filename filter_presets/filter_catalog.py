# Filter catalog: internal names, categories, and display labels.
# No Krita/Qt imports — pure data and string helpers.

def polish_filter_name(raw_name: str) -> str:
    specials = {
        "gradientmap": "Gradient Map",
        "hsvadjustment": "HSV Adjustment",
        "brightnesscontrast": "Brightness/Contrast",
        "colorbalance": "Color Balance",
        "colortoalpha": "Color to Alpha",
        "colortransfer": "Color Transfer",
        "gaussian blur": "Gaussian Blur",
        "gaussiannoisereducer": "Gaussian Noise Reducer",
        "waveletnoisereducer": "Wavelet Noise Reducer",
        "phongbumpmap": "Phong Bumpmap",
        "indexcolors": "Index Colors",
        "oilpaint": "Oil Paint",
        "perchannel": "Color Adjustment Curves",
        "smalltiles": "Small Tiles",
        "roundcorners": "Round Corners",
        "raindrops": "Raindrops",
        "randompick": "Random Pick",
    }
    if raw_name in specials:
        return specials[raw_name]
    name = raw_name.replace("_", " ").replace("-", " ")
    return " ".join(w.capitalize() for w in name.split())


# Static category map, aligned with the official Filters manual.
# Python API does not expose a filter's category, so unknown names fall under Other.
# https://docs.krita.org/en/reference_manual/filters.html
FILTER_CATEGORIES = {
    "Adjust": [
        "autocontrast", "brightnesscontrast", "burn", "colorbalance",
        "crosschannel", "desaturate", "dodge", "hsvadjustment", "invert",
        "levels", "perchannel", "threshold", "asc-cdl",
    ],
    "Artistic": [
        "halftone", "indexcolors", "oilpaint", "pixelize", "posterize",
        "raindrops", "roundcorners", "smalltiles",
    ],
    "Blur": [
        "blur", "gaussian blur", "lens blur", "motion blur",
    ],
    "Colors": [
        "colortoalpha", "colortransfer", "maximize", "minimize",
    ],
    "Edge Detection": [
        "edge detection", "gaussianhighpass", "height to normal",
        "bottom edge detections", "left edge detections",
        "right edge detections", "top edge detections", "sobel",
    ],
    "Emboss": [
        "emboss", "emboss all directions", "emboss horizontal and vertical",
        "emboss horizontal only", "emboss laplascian", "emboss vertical only",
    ],
    "Enhance": [
        "gaussiannoisereducer", "mean removal", "sharpen", "unsharp",
        "waveletnoisereducer",
    ],
    "Map": [
        "gradientmap", "normalize", "palettize", "phongbumpmap",
    ],
}


def category_for(internal: str) -> str:
    for cat, names in FILTER_CATEGORIES.items():
        if internal in names:
            return cat
    return "Other"