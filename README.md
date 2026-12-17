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

## Updates

The Curator checks this repository for new releases. **Settings → Update** puts the new code in place; your
playlists, listening history, keys and music are never touched, and the old code is kept in `backup/`.

## Sources

Song and artist facts come from MusicBrainz, Wikipedia, Wikidata, ListenBrainz and Deezer (no keys needed), plus
Last.fm and Discogs if you add your own free keys in Settings. Keys stay on your PC.

## Licence

MIT: free to use, change and share. See [LICENSE](LICENSE).
