package io.github.holodeckoverflow.curator

import android.app.Notification
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaMetadata
import android.media.session.MediaSession
import android.media.session.PlaybackState
import android.os.Handler
import android.os.Looper
import android.webkit.JavascriptInterface
import java.net.URL
import kotlin.concurrent.thread

/**
 * The lock screen, the notification and headphone buttons. The player page tells Android what's playing
 * (through CuratorNative); Android's buttons call back into the page (window.mediaAction).
 */
object Media {
    private var session: MediaSession? = null
    private val main = Handler(Looper.getMainLooper())
    @Volatile var title = ""; @Volatile var artist = ""; @Volatile var album = ""
    @Volatile var playing = false; @Volatile var pos = 0L; @Volatile var dur = 0L
    @Volatile var art: Bitmap? = null
    private var artUrl = ""
    var send: ((String, Long?) -> Unit)? = null      // set by MainActivity: runs window.mediaAction in the page
    @Volatile var headsetAt = 0L                     // when headphones last connected
    @Volatile var resumeOnHeadset = true             // the page's setting: may connecting headphones start the music?

    fun session(ctx: Context): MediaSession {
        session?.let { return it }
        val s = MediaSession(ctx, "TheCurator")
        s.setCallback(object : MediaSession.Callback() {
            override fun onPlay() {
                // headphones often send "play" as they connect; the setting decides whether that starts the music
                if (!resumeOnHeadset && System.currentTimeMillis() - headsetAt < 6000) return
                send?.invoke("play", null)
            }
            override fun onPause() { send?.invoke("pause", null) }
            override fun onSkipToNext() { send?.invoke("next", null) }
            override fun onSkipToPrevious() { send?.invoke("prev", null) }
            override fun onSeekTo(p: Long) { send?.invoke("seek", p) }
            override fun onStop() { send?.invoke("pause", null) }
        })
        s.isActive = true
        session = s
        watchHeadphones(ctx.applicationContext)
        return s
    }

    private fun watchHeadphones(ctx: Context) {
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as android.media.AudioManager
        val kinds = setOf(android.media.AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, android.media.AudioDeviceInfo.TYPE_WIRED_HEADPHONES,
            android.media.AudioDeviceInfo.TYPE_WIRED_HEADSET, android.media.AudioDeviceInfo.TYPE_USB_HEADSET)
        am.registerAudioDeviceCallback(object : android.media.AudioDeviceCallback() {
            override fun onAudioDevicesAdded(added: Array<out android.media.AudioDeviceInfo>) {
                if (added.any { it.isSink && it.type in kinds }) headsetAt = System.currentTimeMillis()
            }
        }, main)
        // unplugged or disconnected: pause rather than play out of the speaker
        ctx.registerReceiver(object : android.content.BroadcastReceiver() {
            override fun onReceive(c: Context, i: Intent) { if (playing) send?.invoke("unplugged", null) }
        }, android.content.IntentFilter(android.media.AudioManager.ACTION_AUDIO_BECOMING_NOISY))
    }

    /** Called by the page. */
    class Bridge(private val ctx: Context) {
        @JavascriptInterface
        fun nowPlaying(t: String, a: String, al: String, url: String, isPlaying: Boolean, posMs: Long, durMs: Long) {
            title = t; artist = a; album = al; playing = isPlaying; pos = posMs; dur = durMs
            if (url != artUrl) {
                artUrl = url; art = null
                if (url.isNotEmpty()) thread(name = "art") {
                    try { URL(url).openStream().use { art = BitmapFactory.decodeStream(it) } } catch (_: Exception) {}
                    main.post { refresh(ctx) }
                }
            }
            main.post { refresh(ctx) }
        }

        /** A profile file the curator saved, handed to the phone's share sheet (Messages, Drive, Nearby Share…). */
        @JavascriptInterface
        fun shareFile(path: String) {
            main.post {
                try {
                    val uri = androidx.core.content.FileProvider.getUriForFile(ctx, ctx.packageName + ".files", java.io.File(path))
                    val send = android.content.Intent(android.content.Intent.ACTION_SEND).apply {
                        type = if (path.endsWith(".html")) "text/html" else "application/octet-stream"
                        putExtra(android.content.Intent.EXTRA_STREAM, uri)
                        addFlags(android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    }
                    ctx.startActivity(android.content.Intent.createChooser(send, "Share")
                        .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK or android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION))
                } catch (_: Exception) {
                }
            }
        }

        @JavascriptInterface
        fun headsetResume(on: Boolean) { resumeOnHeadset = on }

        /** A code update has been downloaded: start again so it runs (only called when nothing is playing). */
        @JavascriptInterface
        fun restart() { main.post { RestartActivity.restart(ctx) } }

        /** What this app (the Kotlin part) can do, so the page knows which features it can count on. */
        @JavascriptInterface
        fun shell(): Int = 2

        @JavascriptInterface
        fun position(isPlaying: Boolean, posMs: Long, durMs: Long) {
            val changed = isPlaying != playing
            playing = isPlaying; pos = posMs; dur = durMs
            main.post { if (changed) refresh(ctx) else state(ctx) }
        }
    }

    private fun state(ctx: Context) {
        val actions = PlaybackState.ACTION_PLAY or PlaybackState.ACTION_PAUSE or PlaybackState.ACTION_PLAY_PAUSE or
            PlaybackState.ACTION_SKIP_TO_NEXT or PlaybackState.ACTION_SKIP_TO_PREVIOUS or PlaybackState.ACTION_SEEK_TO
        session(ctx).setPlaybackState(PlaybackState.Builder().setActions(actions)
            .setState(if (playing) PlaybackState.STATE_PLAYING else PlaybackState.STATE_PAUSED, pos, if (playing) 1f else 0f).build())
    }

    fun refresh(ctx: Context) {
        val s = session(ctx)
        val meta = MediaMetadata.Builder()
            .putString(MediaMetadata.METADATA_KEY_TITLE, title)
            .putString(MediaMetadata.METADATA_KEY_ARTIST, artist)
            .putString(MediaMetadata.METADATA_KEY_ALBUM, album)
            .putLong(MediaMetadata.METADATA_KEY_DURATION, dur)
        art?.let { meta.putBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART, it) }
        s.setMetadata(meta.build())
        state(ctx)
        CuratorService.instance?.showMedia()
    }

    /** The notification: art, title, and previous / play-pause / next. */
    fun notification(ctx: Context, channel: String, stop: PendingIntent): Notification {
        val act = { a: String, code: Int ->
            PendingIntent.getService(ctx, code, Intent(ctx, CuratorService::class.java).setAction(a),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        }
        val open = PendingIntent.getActivity(ctx, 0, Intent(ctx, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val b = Notification.Builder(ctx, channel)
            .setSmallIcon(R.drawable.ic_note)
            .setContentTitle(title.ifEmpty { "The Curator" })
            .setContentText(artist.ifEmpty { "Ready to play" })
            .setContentIntent(open)
            .setDeleteIntent(stop)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setOngoing(playing)
            .addAction(Notification.Action.Builder(android.R.drawable.ic_media_previous, "Previous", act(CuratorService.ACTION_PREV, 2)).build())
            .addAction(Notification.Action.Builder(if (playing) android.R.drawable.ic_media_pause else android.R.drawable.ic_media_play,
                if (playing) "Pause" else "Play", act(CuratorService.ACTION_TOGGLE, 3)).build())
            .addAction(Notification.Action.Builder(android.R.drawable.ic_media_next, "Next", act(CuratorService.ACTION_NEXT, 4)).build())
            .addAction(Notification.Action.Builder(null, "Stop", stop).build())
            .setStyle(Notification.MediaStyle().setMediaSession(session(ctx).sessionToken).setShowActionsInCompactView(0, 1, 2))
        art?.let { b.setLargeIcon(it) }
        return b.build()
    }
}
