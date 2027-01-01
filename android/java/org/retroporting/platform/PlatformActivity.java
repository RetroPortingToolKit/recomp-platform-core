package org.retroporting.platform;

import android.annotation.TargetApi;
import android.os.Build;
import android.os.Bundle;
import android.view.KeyEvent;
import android.view.View;
import android.content.pm.PackageManager;
import android.widget.FrameLayout;
import org.json.JSONArray;
import org.json.JSONException;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

/** SDL handles physical controllers, display surfaces and audio. The native
 * launcher decides when the optional touch pad owns gameplay input. */
public class PlatformActivity extends DocumentActivity {
    private TouchPad pad;
    private volatile boolean gameplay;
    private Runnable unregisterBack;

    private String config(String key, String fallback) {
        try {
            Bundle metadata = getPackageManager().getApplicationInfo(
                getPackageName(), PackageManager.GET_META_DATA).metaData;
            return metadata == null ? fallback : metadata.getString(key, fallback);
        } catch (PackageManager.NameNotFoundException error) {
            throw new IllegalStateException(error);
        }
    }

    @Override protected String[] getLibraries() {
        return new String[]{"c++_shared", "SDL2", config("recomp.library", "main")};
    }

    protected String padAsset() {
        String name = config("recomp.pad", "none");
        return "none".equals(name) ? null : name;
    }

    /** Override for an engine-owned button mask instead of SDL key events. */
    protected void onButtonsChanged(int mask) { nativeButtons(mask); }
    private static native void nativeButtons(int mask);

    /** Engines that offer quick slots can call this from their Android menu. */
    protected static native void nativeSlot(boolean save);

    /** The default is the same Escape action used by the desktop runner. */
    protected void onMenu() {
        onNativeKeyDown(KeyEvent.KEYCODE_ESCAPE);
        onNativeKeyUp(KeyEvent.KEYCODE_ESCAPE);
    }

    private void menu() {
        releasePad();
        onMenu();
    }

    @Override public void onBackPressed() { menu(); }

    @TargetApi(33)
    private static final class Back {
        static Runnable register(PlatformActivity activity) {
            android.window.OnBackInvokedDispatcher dispatcher = activity.getOnBackInvokedDispatcher();
            android.window.OnBackInvokedCallback callback = activity::menu;
            dispatcher.registerOnBackInvokedCallback(
                android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, callback);
            return () -> dispatcher.unregisterOnBackInvokedCallback(callback);
        }
    }

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (mLayout == null) return; // SDL reported a library load error.
        if (Build.VERSION.SDK_INT >= 33) unregisterBack = Back.register(this);
        String asset = padAsset();
        if (asset == null) return;
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                getAssets().open(asset), StandardCharsets.UTF_8))) {
            StringBuilder layout = new StringBuilder();
            for (String line; (line = reader.readLine()) != null;) layout.append(line);
            pad = new TouchPad(this, new JSONArray(layout.toString()), this::menu);
        } catch (IOException | JSONException error) {
            throw new IllegalStateException("Invalid control layout " + asset, error);
        }
        pad.setVisibility(gameplay ? View.VISIBLE : View.GONE);
        pad.setOnApplyWindowInsetsListener((view, insets) -> {
            int left = insets.getSystemWindowInsetLeft(), top = insets.getSystemWindowInsetTop();
            int right = insets.getSystemWindowInsetRight(), bottom = insets.getSystemWindowInsetBottom();
            if (Build.VERSION.SDK_INT >= 28 && insets.getDisplayCutout() != null) {
                android.view.DisplayCutout cutout = insets.getDisplayCutout();
                left = Math.max(left, cutout.getSafeInsetLeft());
                right = Math.max(right, cutout.getSafeInsetRight());
                top = Math.max(top, cutout.getSafeInsetTop());
                bottom = Math.max(bottom, cutout.getSafeInsetBottom());
            }
            view.setPadding(left, top, right, bottom);
            view.invalidate();
            return insets;
        });
        addContentView(pad, new FrameLayout.LayoutParams(-1, -1));
    }

    /** Called from SDL's native thread. */
    public final void setTouchControlsAvailable(boolean available) {
        gameplay = available;
        runOnUiThread(() -> {
            if (pad == null) return;
            if (!available) releasePad();
            pad.setVisibility(gameplay ? View.VISIBLE : View.GONE);
        });
    }

    private void releasePad() { if (pad != null) pad.release(); }

    @Override public void onWindowFocusChanged(boolean focused) {
        if (!focused) releasePad();
        super.onWindowFocusChanged(focused);
    }

    @Override protected void onPause() {
        releasePad();
        super.onPause();
    }

    @Override protected void onDestroy() {
        releasePad();
        pad = null;
        if (unregisterBack != null) unregisterBack.run();
        super.onDestroy();
    }
}
