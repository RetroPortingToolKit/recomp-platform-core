package org.retroporting.platform;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.libsdl.app.SDLActivity;

/** Recompute held controls from all pointers, including slides between
 * directions. Layout coordinates are relative to the safe drawing area. */
final class TouchPad extends View {
    private final PlatformActivity owner;
    private final Runnable menu;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Control[] controls;
    private int mask;
    private boolean hidden;

    private static final class Control {
        final RectF rect = new RectF();
        final float x, y, width, height;
        final int key, bits;
        final String label;
        final boolean menu, toggle;
        boolean held;

        Control(JSONObject item) throws JSONException {
            label = item.getString("label");
            x = (float)item.getDouble("x");
            y = (float)item.getDouble("y");
            width = (float)item.optDouble("width", 1);
            height = (float)item.optDouble("height", 1);
            menu = item.optBoolean("menu");
            toggle = item.optBoolean("toggle");
            bits = item.optInt("mask");
            key = KeyEvent.keyCodeFromString(item.optString("key", "KEYCODE_UNKNOWN"));
            if ((menu ? 1 : 0) + (toggle ? 1 : 0) + (key != 0 ? 1 : 0) + (bits != 0 ? 1 : 0) != 1 ||
                    !(x >= 0 && x <= 1 && y >= 0 && y <= 1 && width > 0 && height > 0))
                throw new JSONException("Invalid control " + label);
        }
    }

    TouchPad(PlatformActivity owner, JSONArray spec, Runnable menu) throws JSONException {
        super(owner);
        this.owner = owner;
        this.menu = menu;
        controls = new Control[spec.length()];
        paint.setTextAlign(Paint.Align.CENTER);
        for (int i = 0; i < controls.length; ++i) {
            Control c = controls[i] = new Control(spec.getJSONObject(i));
            for (int j = 0; j < i; ++j)
                if (c.key != 0 && controls[j].key == c.key)
                    throw new JSONException("Repeated key " + c.label);
        }
        setContentDescription("Game controls");
    }

    @Override protected void onDraw(Canvas canvas) {
        int w = getWidth() - getPaddingLeft() - getPaddingRight();
        int h = getHeight() - getPaddingTop() - getPaddingBottom();
        if (w <= 0 || h <= 0) return;
        float unit = Math.min(58 * getResources().getDisplayMetrics().density,
                              Math.min(w / 11f, h / 5.5f));
        for (Control c : controls) {
            if (hidden && !c.toggle && !c.menu) continue;
            float x = getPaddingLeft() + Math.max(unit*c.width/2, Math.min(w-unit*c.width/2, w*c.x));
            float y = getPaddingTop() + Math.max(unit*c.height/2, Math.min(h-unit*c.height/2, h*c.y));
            c.rect.set(x-unit*c.width/2, y-unit*c.height/2, x+unit*c.width/2, y+unit*c.height/2);
            paint.setColor(c.held ? 0xc86ce1e9 : 0x80203c50);
            canvas.drawRoundRect(c.rect, unit/4, unit/4, paint);
            paint.setColor(c.held ? 0xff091421 : 0xfff0fcff);
            paint.setTextSize(unit * .38f);
            if (paint.measureText(c.label) > c.rect.width()*.85f)
                paint.setTextSize(paint.getTextSize()*c.rect.width()*.85f/paint.measureText(c.label));
            canvas.drawText(c.label, x, y-(paint.ascent()+paint.descent())/2, paint);
        }
    }

    void release() { update(null); }

    private void update(MotionEvent event) {
        int next = 0;
        for (Control c : controls) {
            if (c.menu || c.toggle) continue;
            boolean down = false;
            if (event != null && !hidden) {
                for (int j = 0; j < event.getPointerCount(); ++j) {
                    if (event.getActionMasked() == MotionEvent.ACTION_POINTER_UP &&
                        j == event.getActionIndex()) continue;
                    if (c.rect.contains(event.getX(j), event.getY(j))) down = true;
                }
            }
            if (c.held != down && c.key != 0) {
                if (down) SDLActivity.onNativeKeyDown(c.key);
                else SDLActivity.onNativeKeyUp(c.key);
            }
            c.held = down;
            if (down) next |= c.bits;
        }
        if (mask != next) owner.onButtonsChanged(mask = next);
        invalidate();
    }

    @Override public boolean onTouchEvent(MotionEvent event) {
        int action = event.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN || action == MotionEvent.ACTION_POINTER_DOWN) {
            int index = event.getActionIndex();
            boolean hit = false;
            for (Control c : controls) {
                if (!c.rect.contains(event.getX(index), event.getY(index))) continue;
                if (c.menu) { menu.run(); return true; }
                if (c.toggle) { release(); hidden = !hidden; return true; }
                hit = !hidden;
            }
            if (!hit && action == MotionEvent.ACTION_DOWN) return false;
        }
        if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) release();
        else update(event);
        return true;
    }
}
