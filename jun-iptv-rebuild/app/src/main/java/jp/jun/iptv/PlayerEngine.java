package jp.jun.iptv;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;

import androidx.media3.common.MediaItem;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.datasource.DefaultDataSource;
import androidx.media3.datasource.DefaultHttpDataSource;
import androidx.media3.exoplayer.DefaultLoadControl;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.analytics.AnalyticsListener;
import androidx.media3.exoplayer.audio.AudioSink;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.ui.AspectRatioFrameLayout;
import androidx.media3.ui.PlayerView;

public final class PlayerEngine {
    private static final String TAG = "JunIPTV-Audio";
    private static final long AUDIO_RECOVERY_COOLDOWN_MS = 2000L;

    public interface Listener {
        void onReady();
        void onBuffering();
        void onError(String message);
    }

    private final ExoPlayer player;
    private final PlayerView view;
    private final Listener listener;
    private final Handler main = new Handler(Looper.getMainLooper());
    private long lastAudioRecoveryAtMs = 0L;

    public PlayerEngine(Context c, PlayerView view, Listener listener) {
        this.view = view;
        this.listener = listener;

        DefaultHttpDataSource.Factory http = new DefaultHttpDataSource.Factory()
            .setUserAgent(Net.UA)
            .setAllowCrossProtocolRedirects(true)
            .setConnectTimeoutMs(12000)
            .setReadTimeoutMs(25000);

        DefaultDataSource.Factory data = new DefaultDataSource.Factory(c, http);

        // IPTV is live-first. Keep the queue shorter than ExoPlayer defaults so a bad
        // timestamp/segment cannot leave a long stale audio tail waiting to be played.
        DefaultLoadControl loadControl = new DefaultLoadControl.Builder()
            .setBufferDurationsMs(
                3000,   // min buffer
                12000,  // max buffer
                500,    // start after user action
                1000    // resume after rebuffer
            )
            .build();

        player = new ExoPlayer.Builder(c)
            .setMediaSourceFactory(new DefaultMediaSourceFactory(data))
            .setLoadControl(loadControl)
            .build();

        view.setPlayer(player);
        view.setUseController(false);

        player.addListener(new Player.Listener() {
            @Override public void onPlaybackStateChanged(int state) {
                if (state == Player.STATE_BUFFERING && listener != null) listener.onBuffering();
                if (state == Player.STATE_READY && listener != null) listener.onReady();
            }

            @Override public void onPlayerError(PlaybackException error) {
                if (listener != null) listener.onError(error.getErrorCodeName());
            }
        });

        player.addAnalyticsListener(new AnalyticsListener() {
            @Override
            public void onAudioSinkError(EventTime eventTime, Exception audioSinkError) {
                Log.w(TAG, "Audio sink error", audioSinkError);

                if (!(audioSinkError instanceof AudioSink.UnexpectedDiscontinuityException)) {
                    return;
                }

                AudioSink.UnexpectedDiscontinuityException d =
                    (AudioSink.UnexpectedDiscontinuityException) audioSinkError;

                Log.w(
                    TAG,
                    "Audio timestamp discontinuity expectedUs="
                        + d.expectedPresentationTimeUs
                        + " actualUs="
                        + d.actualPresentationTimeUs
                );

                // The audible "こん・こんにちは" symptom corresponds to audio time moving
                // backwards. Flush that stale audio instead of letting it catch up by replaying.
                if (d.actualPresentationTimeUs < d.expectedPresentationTimeUs) {
                    recoverFromBackwardAudioTimestamp();
                }
            }

            @Override
            public void onAudioUnderrun(
                EventTime eventTime,
                int bufferSize,
                long bufferSizeMs,
                long elapsedSinceLastFeedMs
            ) {
                Log.w(
                    TAG,
                    "Audio underrun bufferMs="
                        + bufferSizeMs
                        + " sinceFeedMs="
                        + elapsedSinceLastFeedMs
                );
            }
        });
    }

    private void recoverFromBackwardAudioTimestamp() {
        long now = SystemClock.elapsedRealtime();
        if (now - lastAudioRecoveryAtMs < AUDIO_RECOVERY_COOLDOWN_MS) return;
        lastAudioRecoveryAtMs = now;

        main.post(() -> {
            float previousVolume = player.getVolume();
            player.setVolume(0f);

            try {
                if (player.isCurrentMediaItemLive()) {
                    // For live TV, return to the current live position. This intentionally
                    // prefers a short omission over replaying already-heard audio.
                    player.seekToDefaultPosition();
                } else if (player.isCurrentMediaItemSeekable()) {
                    // A tiny forward step forces the renderer/audio sink to flush.
                    player.seekTo(player.getCurrentPosition() + 300L);
                } else {
                    // Progressive/non-seekable live sources need a hard renderer reset.
                    player.stop();
                    player.prepare();
                }
                player.play();
            } catch (RuntimeException e) {
                Log.w(TAG, "Audio resync fallback", e);
                player.stop();
                player.prepare();
                player.play();
            }

            main.postDelayed(() -> {
                try {
                    player.setVolume(previousVolume);
                } catch (RuntimeException ignored) {
                    // Activity/player may have been released while recovery was pending.
                }
            }, 450L);
        });
    }

    public void play(String url) {
        player.setMediaItem(MediaItem.fromUri(url));
        player.prepare();
        player.play();
    }

    public void retry() {
        player.prepare();
        player.play();
    }

    public void toggleAspect() {
        int m = view.getResizeMode();
        if (m == AspectRatioFrameLayout.RESIZE_MODE_FIT) {
            view.setResizeMode(AspectRatioFrameLayout.RESIZE_MODE_ZOOM);
        } else if (m == AspectRatioFrameLayout.RESIZE_MODE_ZOOM) {
            view.setResizeMode(AspectRatioFrameLayout.RESIZE_MODE_FILL);
        } else {
            view.setResizeMode(AspectRatioFrameLayout.RESIZE_MODE_FIT);
        }
    }

    public void release() {
        main.removeCallbacksAndMessages(null);
        player.release();
    }
}
