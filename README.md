# The Curator

A music player that learns your taste and grows **signals**: playlists that start from one song you love and
move outwards, close picks first, then further discoveries that still share something with it.

- **Album-art player**, with hearts, thumbs, comments, loops and a background that breathes with the music.
- **Signals** from any song, by three curators: the engine, the engine with threads (it follows what the songs
  you love have in common), or a local AI model.
- **Learns from how you listen**: hearts, skips, what you turn up and come back to.
- **Plays from your own copies**, downloaded with yt-dlp, so playlists work offline.
- **Profiles**, so a friend can grow their own taste from a single seed song.
- Playlists are plain Markdown notes: point a profile at an Obsidian vault and they show up there.

## Install (Windows)

1. Install [Python](https://www.python.org/downloads/) 3.11 or newer, ticking **Add python.exe to PATH**.
2. Download this repository (Code → Download ZIP) and unzip it into your Music folder as `Curator`.
3. Double-click **Start curator.bat**. To get a Start-menu app, run `app\Build Curator app.bat` once.

## Android

The same curator runs on the phone: signals, sources, the knowledge base and the player, with songs saved
on the phone so playlists play offline. Download **TheCurator-<version>.apk** from the
[latest release](https://github.com/holodeck-overflow/the-curator/releases/latest) and open it (Android asks
once to allow installs from your browser). The app checks for new releases and offers them in Settings.

The Android app is built by GitHub from this repository (`android/` and the shared code at the top level),
so the desktop and the phone always run the same curator.

## Updates

The Curator checks this repository for new releases. **Settings → Update** puts the new code in place; your
playlists, listening history, keys and music are never touched, and the old code is kept in `backup/`.

## Sources

Song and artist facts come from MusicBrainz, Wikipedia, Wikidata, ListenBrainz and Deezer (no keys needed), plus
Last.fm and Discogs if you add your own free keys in Settings. Keys stay on your PC.

## Licence

MIT: free to use, change and share. See [LICENSE](LICENSE).
