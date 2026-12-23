# The Curator

A music player that learns your taste and generates **signals**: playlists that start from one song you love and
move outwards, close picks first, then further discoveries that still share something with it.

- **Album-art player**, with hearts, thumbs, comments, loops and a background that breathes with the music.
- **Signals** from any song, by three curators: the engine, the engine with threads (it follows what the songs
  you love have in common), or a local AI model.
- **Learns from how you listen**: hearts, skips, what you turn up and come back to.
- **Plays from your own copies**, downloaded with yt-dlp, so playlists work offline.
- **Profiles**, so a friend can grow their own taste from a single seed song.
- Playlists are plain Markdown notes: point a profile at an Obsidian vault and they show up there.

## Install (Windows)

Download **[TheCurator-Setup.exe](https://github.com/holodeck-overflow/the-curator/releases/latest/download/TheCurator-Setup.exe)** and run it. That's all: it brings its own Python and download tools, needs no admin rights, and puts The Curator in your Start menu (and on the desktop if you like). After that it keeps itself up to date.

Windows may say it "protected your PC", because the installer isn't signed: click **More info → Run anyway**.

It installs into `Music\Curator`. Installing over an older copy keeps your music, signals and settings, and so does uninstalling.

<details><summary>Running it from the source instead</summary>

Install [Python](https://www.python.org/downloads/) 3.11 or newer (tick **Add python.exe to PATH**), download this repository into your Music folder as `Curator`, and double-click **Start curator.bat**.
</details>

## Android

The same curator runs on the phone: signals, sources, the knowledge base and the player, with songs saved
on the phone so playlists play offline. Download **TheCurator-<version>.apk** from the
[latest release](https://github.com/holodeck-overflow/the-curator/releases/latest) and open it (Android asks
once to allow installs from your browser). The app checks for new releases and offers them in Settings.

The Android app is built by GitHub from this repository (`android/` and the shared code at the top level),
so the desktop and the phone always run the same curator.

## iPhone and iPad

The same Curator, running on the phone itself (iOS 16 or later). Apple doesn't let apps like this into the App Store, so
you sign it with your own Apple ID, using a free tool on your computer:

1. Install [AltStore](https://altstore.io) or [Sideloadly](https://sideloadly.io) on your PC or Mac, and connect the phone.
2. Download **TheCurator-<version>.ipa** from the [latest release](https://github.com/holodeck-overflow/the-curator/releases/latest)
   and open it with that tool. In AltStore you can add this source instead, so it offers new versions by itself:
   `https://github.com/holodeck-overflow/the-curator/releases/latest/download/altstore.json`
3. On the phone, allow it under Settings, General, VPN & Device Management, and turn on Developer Mode if iOS asks.

With a free Apple ID, Apple makes the signature run out after 7 days; AltStore can renew it over Wi-Fi while your computer
is on. With a paid developer account it lasts a year. Songs, playlists and settings stay when you renew or update.

Songs play straight from the player on iOS, so they carry on with the screen locked. The equaliser, crossfade and even
volume aren't available there. The app is built by GitHub from `ios/` and the shared code at the top level.

## Sharing and Wi-Fi sync

- **Share a playlist:** a short code (`curator2:…`, about 11 characters a song) or a QR code to scan. Your
  friend pastes it into *Import a shared playlist*.
- **Share a profile:** *Profile → Share this profile* saves one compressed `.curator` file with the playlists,
  hearts and (if you tick it) listening history. It opens as a new profile with *Import a profile file*.
- **Wi-Fi sync, no account:** turn on *Settings → Wi-Fi sync* on your PC and phone, tap *Pair a device* on
  one and type its 6-digit code on the other. While both are on the same Wi-Fi, playlists, hearts, listening
  and player settings stay the same on both; songs can copy too. Nothing listens on the network while it is
  off. It uses ports 8779 (TCP) and 8780 (UDP); Windows asks once to allow them.
- **Send to a nearby device:** any Curator on the same Wi-Fi with sync on can be sent a playlist or a profile;
  it is only added if they accept.

## Updates

The Curator checks this repository for new releases. **Settings → Update** puts the new code in place; your
playlists, listening history, keys and music are never touched, and the old code is kept in `backup/`.

## Sources

Song and artist facts come from MusicBrainz, Wikipedia, Wikidata, ListenBrainz and Deezer (no keys needed), plus
Last.fm and Discogs if you add your own free keys in Settings. Keys stay on your PC.

## Licence

MIT: free to use, change and share. See [LICENSE](LICENSE).
