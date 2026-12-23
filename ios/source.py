"""python3 ios/source.py file.ipa version short  (writes the AltStore source: add its address once and AltStore offers each update)"""
import datetime
import json
import os
import sys

ipa, version, short = sys.argv[1:4]
at = "https://github.com/holodeck-overflow/the-curator/releases"
raw = "https://raw.githubusercontent.com/holodeck-overflow/the-curator/main/ios/Curator/Assets.xcassets/AppIcon.appiconset/icon.png"
one = {"version": short, "buildVersion": short, "date": datetime.date.today().isoformat(), "localizedDescription": f"The Curator {version}. What's new: {at}/tag/v{version}",
       "downloadURL": f"{at}/download/v{version}/{os.path.basename(ipa)}", "size": os.path.getsize(ipa), "minOSVersion": "16.0"}
print(json.dumps({"name": "The Curator", "identifier": "io.github.holodeckoverflow.curator.source", "sourceURL": f"{at}/latest/download/altstore.json",
                  "apps": [{"name": "The Curator", "bundleIdentifier": "io.github.holodeckoverflow.curator", "developerName": "holodeck-overflow",
                            "subtitle": "A personal music player that finds what's next", "localizedDescription": "Playlists generated from the songs you love, on your own phone.",
                            "iconURL": raw, "tintColor": "#E2A54E", "versions": [one], "version": short, "versionDate": one["date"], "downloadURL": one["downloadURL"], "size": one["size"],
                            "appPermissions": {"entitlements": [], "privacy": {"NSLocalNetworkUsageDescription": "To sync with The Curator on your other devices."}}}], "news": []}, indent=1))
