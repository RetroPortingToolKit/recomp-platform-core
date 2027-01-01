#include "backend.h"
#include <jni.h>

// UI callbacks publish requests only. Guest state belongs to the SDL thread.
static SDL_atomic_t buttons, slot;

JNIEXPORT void JNICALL
Java_org_retroporting_platform_PlatformActivity_nativeButtons(JNIEnv *env, jclass cls, jint value)
{
    (void)env; (void)cls;
    SDL_AtomicSet(&buttons, value);
}

JNIEXPORT void JNICALL
Java_org_retroporting_platform_PlatformActivity_nativeSlot(JNIEnv *env, jclass cls, jboolean save)
{
    (void)env; (void)cls;
    SDL_AtomicSet(&slot, save ? 1 : -1);
}

void rp_prepare(void)
{
    SDL_AtomicSet(&buttons, 0);
    SDL_AtomicSet(&slot, 0);
}

Uint32 rp_touch_buttons(void) { return (Uint32)SDL_AtomicGet(&buttons); }

void rp_update(RpHost *host)
{
    if (host->suspended) return;
    int request = SDL_AtomicSet(&slot, 0);
    if (request && host->callbacks.quick_slot)
        host->callbacks.quick_slot(host->callbacks.user, request > 0);
}
RpDisplay rp_mode(void) { return RP_MOBILE; }
unsigned rp_window_flags(unsigned flags)
{
    return (flags & ~SDL_WINDOW_FULLSCREEN_DESKTOP) | SDL_WINDOW_FULLSCREEN_DESKTOP;
}
bool rp_controller_connected(int index)
{
    return index >= 0 && index < SDL_NumJoysticks() &&
           SDL_JoystickGetDeviceInstanceID(index) >= 0;
}
const char *rp_data_root(void) { return SDL_AndroidGetInternalStoragePath(); }

static JNIEnv *begin_call(void)
{
    JNIEnv *env = SDL_AndroidGetJNIEnv();
    if (!env) return NULL;
    if ((*env)->PushLocalFrame(env, 12) == 0) return env;
    (*env)->ExceptionClear(env);
    return NULL;
}

static int end_call(JNIEnv *env, int result)
{
    if ((*env)->ExceptionCheck(env)) {
        (*env)->ExceptionClear(env);
        result = -1;
    }
    (*env)->PopLocalFrame(env, NULL);
    return result;
}

void rp_touch(bool active)
{
    if (!active) SDL_AtomicSet(&buttons, 0);
    JNIEnv *env = begin_call();
    if (!env) return;
    jobject activity = SDL_AndroidGetActivity();
    jclass cls = activity ? (*env)->GetObjectClass(env, activity) : NULL;
    jmethodID set = cls ? (*env)->GetMethodID(env, cls, "setTouchControlsAvailable", "(Z)V") : NULL;
    if (set) (*env)->CallVoidMethod(env, activity, set, active ? JNI_TRUE : JNI_FALSE);
    if (end_call(env, set ? 0 : -1) < 0)
        SDL_LogWarn(SDL_LOG_CATEGORY_INPUT, "Touch controls unavailable");
}

int rp_pick_file(const char *title, const char *const *patterns, int count,
                 char *out, size_t capacity)
{
    if (!out || !capacity || count < 0 || (count && !patterns)) return -1;
    out[0] = 0;
    JNIEnv *env = begin_call();
    if (!env) return -1;
    jobject activity = SDL_AndroidGetActivity();
    jclass cls = activity ? (*env)->GetObjectClass(env, activity) : NULL;
    jmethodID pick = cls ? (*env)->GetMethodID(env, cls, "openDocument",
        "(Ljava/lang/String;[Ljava/lang/String;)[B") : NULL;
    if (!pick) return end_call(env, -1);
    jstring label = (*env)->NewStringUTF(env, title ? title : "Select file");
    if (!label) return end_call(env, -1);
    jclass string = (*env)->FindClass(env, "java/lang/String");
    if (!string) return end_call(env, -1);
    jobjectArray filters = (*env)->NewObjectArray(env, count, string, NULL);
    if (!filters) return end_call(env, -1);
    for (int i = 0; i < count; ++i) {
        if (!patterns[i]) continue;
        jstring pattern = (*env)->NewStringUTF(env, patterns[i]);
        if (!pattern) return end_call(env, -1);
        (*env)->SetObjectArrayElement(env, filters, i, pattern);
        (*env)->DeleteLocalRef(env, pattern);
        if ((*env)->ExceptionCheck(env)) return end_call(env, -1);
    }
    jbyteArray path = (*env)->CallObjectMethod(env, activity, pick, label, filters);
    if (!path || (*env)->ExceptionCheck(env)) return end_call(env, 0);
    jsize length = (*env)->GetArrayLength(env, path);
    if (length <= 0 || (size_t)length >= capacity) return end_call(env, -1);
    (*env)->GetByteArrayRegion(env, path, 0, length, (jbyte *)out);
    out[length] = 0;
    return end_call(env, 1);
}
