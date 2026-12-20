package io.github.holodeckoverflow.curator

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.os.Process

/**
 * Restarts The Curator so newly downloaded code takes over (a code update, no new APK needed). It runs in a
 * process of its own: it ends the app's main process (the Python server with it), opens the app again, and
 * then ends itself. The new start picks the newest code (android_main.py).
 */
class RestartActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val pid = intent.getIntExtra(EXTRA_PID, -1)
        if (pid > 0) Process.killProcess(pid)
        Thread.sleep(400)
        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
        finish()
        Process.killProcess(Process.myPid())
    }

    companion object {
        private const val EXTRA_PID = "pid"
        fun restart(ctx: Context) {
            ctx.stopService(Intent(ctx, CuratorService::class.java))
            ctx.startActivity(Intent(ctx, RestartActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                .putExtra(EXTRA_PID, Process.myPid()))
        }
    }
}
