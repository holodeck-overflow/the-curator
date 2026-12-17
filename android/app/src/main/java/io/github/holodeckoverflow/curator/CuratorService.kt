package io.github.holodeckoverflow.curator

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File

/**
 * Runs the curator (the same Python server as on the desktop) for as long as the app is in use, as a
 * foreground service so the music keeps playing with the screen off or the app in the background.
 */
class CuratorService : Service() {
    private var wakeLock: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            android.os.Process.killProcess(android.os.Process.myPid())   // the Python server stops with it
            return START_NOT_STICKY
        }
        startForegroundCompat()
        if (wakeLock == null) {
            wakeLock = (getSystemService(Context.POWER_SERVICE) as PowerManager)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "Curator:playback").apply { acquire() }
        }
        startCurator(this)
        return START_STICKY
    }

    override fun onDestroy() {
        wakeLock?.let { if (it.isHeld) it.release() }
        super.onDestroy()
    }

    private fun startForegroundCompat() {
        val nm = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= 26) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "Playing", NotificationManager.IMPORTANCE_LOW))
        }
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val stop = PendingIntent.getService(this, 1, Intent(this, CuratorService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n: Notification = Notification.Builder(this, CHANNEL)
            .setContentTitle("The Curator")
            .setContentText("Playing in the background")
            .setSmallIcon(R.drawable.ic_note)
            .setContentIntent(open)
            .addAction(Notification.Action.Builder(null, "Stop", stop).build())
            .setOngoing(true)
            .build()
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
        } else {
            startForeground(1, n)
        }
    }

    companion object {
        const val CHANNEL = "playback"
        const val ACTION_STOP = "io.github.holodeckoverflow.curator.STOP"
        @Volatile private var started = false

        /** Copy the shared code out of the app (first run and after each update), then start server.py. */
        @Synchronized
        fun startCurator(ctx: Context) {
            if (started) return
            started = true
            val code = File(ctx.filesDir, "code")
            val stamp = File(code, ".version")
            val version = ctx.packageManager.getPackageInfo(ctx.packageName, 0).let {
                if (Build.VERSION.SDK_INT >= 28) it.longVersionCode.toString() else @Suppress("DEPRECATION") it.versionCode.toString()
            }
            if (!stamp.exists() || stamp.readText() != version) {
                code.deleteRecursively()
                copyAssets(ctx, "curator", code)
                stamp.writeText(version)
            }
            val data = File(ctx.filesDir, "data").apply { mkdirs() }
            val music = File(ctx.getExternalFilesDir(null) ?: ctx.filesDir, "Library").apply { mkdirs() }
            if (!Python.isStarted()) Python.start(AndroidPlatform(ctx))
            Python.getInstance().getModule("android_main")
                .callAttr("start", code.absolutePath, data.absolutePath, music.absolutePath)
        }

        private fun copyAssets(ctx: Context, path: String, dest: File) {
            val names = ctx.assets.list(path) ?: emptyArray()
            if (names.isEmpty()) {                       // a file
                dest.parentFile?.mkdirs()
                ctx.assets.open(path).use { input -> dest.outputStream().use { input.copyTo(it) } }
                return
            }
            dest.mkdirs()
            for (n in names) copyAssets(ctx, "$path/$n", File(dest, n))
        }
    }
}
