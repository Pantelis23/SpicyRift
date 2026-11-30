// src/platform.c -- Native Linux Platform Shim for Spicy MP3 Player
// Clean swappable seams for Option 2 migration to pure KernRift:
//   Seam 1: MP3 Decoder   (libmpg123 via dlopen -> future mp3_decoder.kr)
//   Seam 2: Audio Output  (libpulse-simple via dlopen -> future alsa.kr)
//   Seam 3: Window & GPU  (X11 + OpenGL 2.1 GLSL Spicy-Lyrics fluid backdrop + ApexSans ARF1 atlas)
//
// All queue logic, infinite circular loop, shuffle, LRC/TXT parsing, scroll physics,
// and ambient color transitions live in src/player_core.kr (compiled via krc --emit=obj).

#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <stdbool.h>
#include <math.h>
#include <time.h>
#include <dirent.h>
#include <sys/stat.h>
#include <unistd.h>
#include <pthread.h>
#include <dlfcn.h>

#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/keysym.h>
#include <X11/XF86keysym.h>
#include <X11/Xatom.h>
#include <GL/gl.h>
#include <GL/glx.h>
#include <GL/glext.h>

// ---------------------------------------------------------------------------
// KernRift Core FFI Declarations (src/player_core.kr)
// Pure W^X: all mutable state lives in g_kr_state (256 KiB in RW .bss)
// ---------------------------------------------------------------------------
static uint8_t g_kr_state[512 * 1024] __attribute__((aligned(64)));
#define ST ((uint64_t)(uintptr_t)g_kr_state)

extern uint64_t kr_font_blob(uint64_t px);
extern uint64_t kr_font_len(uint64_t px);

extern void     kr_queue_clear(uint64_t st);
extern uint64_t kr_queue_add(uint64_t st, uint64_t title_ptr, uint64_t path_ptr, uint64_t lrc_ptr, uint64_t dur_ms);
extern uint64_t kr_queue_count(uint64_t st);
extern uint64_t kr_queue_cur_slot(uint64_t st);
extern uint64_t kr_queue_is_shuffle(uint64_t st);
extern uint64_t kr_queue_slot_track(uint64_t st, uint64_t slot);
extern uint64_t kr_queue_title(uint64_t st, uint64_t tid);
extern uint64_t kr_queue_path(uint64_t st, uint64_t tid);
extern uint64_t kr_queue_lrc_path(uint64_t st, uint64_t tid);
extern void     kr_queue_set_dur(uint64_t st, uint64_t tid, uint64_t dur_ms);
extern uint64_t kr_queue_get_dur(uint64_t st, uint64_t tid);
extern uint64_t kr_queue_next(uint64_t st);
extern uint64_t kr_queue_prev(uint64_t st);
extern uint64_t kr_queue_jump(uint64_t st, uint64_t slot);
extern uint64_t kr_queue_move(uint64_t st, uint64_t slot, uint64_t dir);
extern uint64_t kr_queue_remove(uint64_t st, uint64_t slot);
extern uint64_t kr_queue_toggle_shuffle(uint64_t st, uint64_t seed);

extern void     kr_lyrics_clear(uint64_t st);
extern uint64_t kr_lyrics_parse(uint64_t st, uint64_t buf, uint64_t len, uint64_t dur_ms);
extern uint64_t kr_lyrics_count(uint64_t st);
extern uint64_t kr_lyrics_text(uint64_t st, uint64_t idx);
extern uint64_t kr_lyrics_time_ms(uint64_t st, uint64_t idx);
extern void     kr_lyrics_set_time_ms(uint64_t st, uint64_t idx, uint64_t t_ms);
extern uint64_t kr_lyrics_flag(uint64_t st, uint64_t idx);
extern uint64_t kr_lyrics_word_count(uint64_t st, uint64_t idx);
extern uint64_t kr_lyrics_word_progress_fp(uint64_t st, uint64_t idx, uint64_t widx, uint64_t pos_ms);
extern uint64_t kr_lyrics_line_progress_fp(uint64_t st, uint64_t idx, uint64_t pos_ms, uint64_t dur_ms);

extern void     kr_anim_tick(uint64_t st, uint64_t dt_ms, uint64_t pos_ms);
extern int64_t  kr_anim_scroll_fp(uint64_t st);
extern int64_t  kr_anim_active_line(uint64_t st);
extern uint64_t kr_palette_rgb(uint64_t st, uint64_t which);

// ---------------------------------------------------------------------------
// Seam 1: MP3 Decoder (dlopen libmpg123.so.0)
// ---------------------------------------------------------------------------
typedef struct mpg123_handle_struct mpg123_handle;
#define MPG123_OK 0
#define MPG123_DONE -12
#define MPG123_NEW_FORMAT -11
#define MPG123_ENC_SIGNED_16 0xd0

static int  (*p_mpg123_init)(void);
static mpg123_handle *(*p_mpg123_new)(const char *, int *);
static int  (*p_mpg123_open)(mpg123_handle *, const char *);
static int  (*p_mpg123_getformat)(mpg123_handle *, long *, int *, int *);
static int  (*p_mpg123_format_none)(mpg123_handle *);
static int  (*p_mpg123_format)(mpg123_handle *, long, int, int);
static int  (*p_mpg123_read)(mpg123_handle *, unsigned char *, size_t, size_t *);
static int  (*p_mpg123_close)(mpg123_handle *);
static void (*p_mpg123_delete)(mpg123_handle *);
static void (*p_mpg123_exit)(void);

static bool init_mpg123(void) {
    void *h = dlopen("libmpg123.so.0", RTLD_LAZY);
    if (!h) h = dlopen("libmpg123.so", RTLD_LAZY);
    if (!h) { fprintf(stderr, "Error: libmpg123.so.0 not found\n"); return false; }
    p_mpg123_init        = dlsym(h, "mpg123_init");
    p_mpg123_new         = dlsym(h, "mpg123_new");
    p_mpg123_open        = dlsym(h, "mpg123_open");
    p_mpg123_getformat   = dlsym(h, "mpg123_getformat");
    p_mpg123_format_none = dlsym(h, "mpg123_format_none");
    p_mpg123_format      = dlsym(h, "mpg123_format");
    p_mpg123_read        = dlsym(h, "mpg123_read");
    p_mpg123_close       = dlsym(h, "mpg123_close");
    p_mpg123_delete      = dlsym(h, "mpg123_delete");
    p_mpg123_exit        = dlsym(h, "mpg123_exit");
    if (!p_mpg123_init || !p_mpg123_new || !p_mpg123_open || !p_mpg123_read) return false;
    return p_mpg123_init() == MPG123_OK;
}

typedef struct {
    int16_t *pcm;       // Interleaved stereo S16LE
    size_t   frames;    // Total stereo frames
    uint32_t rate;      // Sample rate (Hz)
    uint64_t dur_ms;
} DecodedAudio;

// Clean decoder seam: swap this single function with mp3_decoder.kr in Option 2
static bool decode_mp3_file(const char *path, DecodedAudio *out) {
    memset(out, 0, sizeof(*out));
    int err = 0;
    mpg123_handle *mh = p_mpg123_new(NULL, &err);
    if (!mh) return false;
    if (p_mpg123_open(mh, path) != MPG123_OK) { p_mpg123_delete(mh); return false; }

    long rate = 44100;
    int channels = 2, encoding = 0;
    if (p_mpg123_getformat(mh, &rate, &channels, &encoding) != MPG123_OK) {
        p_mpg123_close(mh); p_mpg123_delete(mh); return false;
    }
    p_mpg123_format_none(mh);
    p_mpg123_format(mh, rate, 2, MPG123_ENC_SIGNED_16); // Always stereo S16LE

    size_t cap = (size_t)rate * 2 * 60; // initial 60s
    int16_t *buf = malloc(cap * sizeof(int16_t));
    size_t count = 0;
    unsigned char chunk[16384];
    size_t done = 0;
    while (1) {
        int r = p_mpg123_read(mh, chunk, sizeof(chunk), &done);
        if (done > 0) {
            size_t samples = done / 2;
            if (count + samples > cap) {
                cap = (cap * 2) + samples;
                buf = realloc(buf, cap * sizeof(int16_t));
            }
            memcpy(buf + count, chunk, samples * 2);
            count += samples;
        }
        if (r == MPG123_DONE || (r != MPG123_OK && r != MPG123_NEW_FORMAT)) break;
    }
    p_mpg123_close(mh);
    p_mpg123_delete(mh);

    out->pcm = buf;
    out->frames = count / 2;
    out->rate = (uint32_t)rate;
    out->dur_ms = (rate > 0) ? (uint64_t)((out->frames * 1000ULL) / (uint64_t)rate) : 0;
    return out->frames > 0;
}

// ---------------------------------------------------------------------------
// Seam 2: Audio Output (dlopen libpulse-simple.so.0)
// ---------------------------------------------------------------------------
typedef struct pa_simple pa_simple;
typedef struct { int format; uint32_t rate; uint8_t channels; } pa_sample_spec;
#define PA_STREAM_PLAYBACK 1
#define PA_SAMPLE_S16LE    3

static pa_simple *(*p_pa_simple_new)(const char*, const char*, int, const char*, const char*,
                                     const pa_sample_spec*, const void*, const void*, int*);
static int  (*p_pa_simple_write)(pa_simple*, const void*, size_t, int*);
static void (*p_pa_simple_free)(pa_simple*);

static bool init_pulse(void) {
    void *h = dlopen("libpulse-simple.so.0", RTLD_LAZY);
    if (!h) h = dlopen("libpulse-simple.so", RTLD_LAZY);
    if (!h) { fprintf(stderr, "Error: libpulse-simple.so.0 not found\n"); return false; }
    p_pa_simple_new   = dlsym(h, "pa_simple_new");
    p_pa_simple_write = dlsym(h, "pa_simple_write");
    p_pa_simple_free  = dlsym(h, "pa_simple_free");
    return p_pa_simple_new && p_pa_simple_write && p_pa_simple_free;
}

// Shared Audio Playback State
static pthread_mutex_t g_audio_mtx = PTHREAD_MUTEX_INITIALIZER;
static DecodedAudio    g_audio = {0};
static size_t          g_play_frame = 0;
static bool            g_playing = true;
static bool            g_quit = false;
static bool            g_track_ended = false;
static float           g_volume = 0.85f;
static float           g_rms_energy = 0.0f;
static uint32_t        g_stream_rate = 0;
static pa_simple      *g_pa = NULL;

static void *audio_thread_fn(void *arg) {
    (void)arg;
    int16_t out_buf[2048]; // 1024 stereo frames (~23ms)
    while (!g_quit) {
        pthread_mutex_lock(&g_audio_mtx);
        if (!g_playing || !g_audio.pcm || g_audio.frames == 0) {
            g_rms_energy *= 0.85f;
            pthread_mutex_unlock(&g_audio_mtx);
            usleep(12000);
            continue;
        }
        if (g_play_frame >= g_audio.frames) {
            g_track_ended = true;
            g_rms_energy *= 0.8f;
            pthread_mutex_unlock(&g_audio_mtx);
            usleep(12000);
            continue;
        }

        if (!g_pa || g_stream_rate != g_audio.rate) {
            if (g_pa) { p_pa_simple_free(g_pa); g_pa = NULL; }
            pa_sample_spec ss = { PA_SAMPLE_S16LE, g_audio.rate, 2 };
            int err = 0;
            g_pa = p_pa_simple_new(NULL, "SpicyRift", PA_STREAM_PLAYBACK, NULL, "Music", &ss, NULL, NULL, &err);
            g_stream_rate = g_audio.rate;
        }

        size_t avail = g_audio.frames - g_play_frame;
        size_t chunk_frames = avail < 1024 ? avail : 1024;
        float vol = g_volume;
        double sum_sq = 0.0;
        for (size_t i = 0; i < chunk_frames * 2; i++) {
            float s = (float)g_audio.pcm[g_play_frame * 2 + i] * vol;
            if (s > 32767.0f) s = 32767.0f;
            if (s < -32768.0f) s = -32768.0f;
            out_buf[i] = (int16_t)s;
            double n = s / 32768.0;
            sum_sq += n * n;
        }
        g_play_frame += chunk_frames;
        float rms = (float)sqrt(sum_sq / (double)(chunk_frames * 2));
        g_rms_energy = g_rms_energy * 0.65f + rms * 0.35f;
        pa_simple *pa = g_pa;
        pthread_mutex_unlock(&g_audio_mtx);

        if (pa) {
            int err = 0;
            p_pa_simple_write(pa, out_buf, chunk_frames * 4, &err);
        } else {
            usleep(20000);
        }
    }
    if (g_pa) p_pa_simple_free(g_pa);
    return NULL;
}

// ---------------------------------------------------------------------------
// Seam 2b: MPRIS2 D-Bus Media Keys (Wayland/GNOME global Play/Pause/Next/Prev)
// Loaded via dlopen("libdbus-1.so.3") — zero extra dev headers needed
// ---------------------------------------------------------------------------
typedef struct DBusConnection DBusConnection;
typedef struct DBusMessage    DBusMessage;
typedef uint32_t dbus_bool_t;
typedef struct {
    const char *name;
    const char *message;
    unsigned int dummy1 : 1; unsigned int dummy2 : 1; unsigned int dummy3 : 1;
    unsigned int dummy4 : 1; unsigned int dummy5 : 1;
    void *padding1;
} DBusError;
typedef struct {
    void *dummy1, *dummy2; uint32_t dummy3; int dummy4, dummy5, dummy6, dummy7, dummy8, dummy9, dummy10, dummy11, pad1;
    void *pad2, *pad3;
} DBusMessageIter;

#define DBUS_BUS_SESSION 0
#define DBUS_TYPE_BOOLEAN 'b'
#define DBUS_TYPE_STRING  's'
#define DBUS_TYPE_VARIANT 'v'
#define DBUS_TYPE_ARRAY   'a'
#define DBUS_TYPE_DICT_ENTRY 'e'

static void (*p_dbus_error_init)(DBusError *);
static DBusConnection *(*p_dbus_bus_get)(int, DBusError *);
static int (*p_dbus_bus_request_name)(DBusConnection *, const char *, unsigned int, DBusError *);
static dbus_bool_t (*p_dbus_connection_read_write)(DBusConnection *, int);
static DBusMessage *(*p_dbus_connection_pop_message)(DBusConnection *);
static dbus_bool_t (*p_dbus_message_is_method_call)(DBusMessage *, const char *, const char *);
static DBusMessage *(*p_dbus_message_new_method_return)(DBusMessage *);
static DBusMessage *(*p_dbus_message_new_error)(DBusMessage *, const char *, const char *);
static int (*p_dbus_message_get_type)(DBusMessage *);
static DBusMessage *(*p_dbus_message_new_signal)(const char *, const char *, const char *);
static dbus_bool_t (*p_dbus_connection_send)(DBusConnection *, DBusMessage *, uint32_t *);
static void (*p_dbus_connection_flush)(DBusConnection *);
static void (*p_dbus_message_unref)(DBusMessage *);
static dbus_bool_t (*p_dbus_message_get_args)(DBusMessage *, DBusError *, int, ...);
static void (*p_dbus_message_iter_init_append)(DBusMessage *, DBusMessageIter *);
static dbus_bool_t (*p_dbus_message_iter_open_container)(DBusMessageIter *, int, const char *, DBusMessageIter *);
static dbus_bool_t (*p_dbus_message_iter_close_container)(DBusMessageIter *, DBusMessageIter *);
static dbus_bool_t (*p_dbus_message_iter_append_basic)(DBusMessageIter *, int, const void *);

enum { MPRIS_NONE = 0, MPRIS_PLAYPAUSE = 1, MPRIS_PLAY = 2, MPRIS_PAUSE = 3, MPRIS_STOP = 4, MPRIS_NEXT = 5, MPRIS_PREV = 6 };
static volatile int g_mpris_cmd = MPRIS_NONE;

static void dbus_append_dict_str(DBusMessageIter *arr, const char *k, const char *v) {
    DBusMessageIter ent, var;
    p_dbus_message_iter_open_container(arr, DBUS_TYPE_DICT_ENTRY, NULL, &ent);
    p_dbus_message_iter_append_basic(&ent, DBUS_TYPE_STRING, &k);
    p_dbus_message_iter_open_container(&ent, DBUS_TYPE_VARIANT, "s", &var);
    p_dbus_message_iter_append_basic(&var, DBUS_TYPE_STRING, &v);
    p_dbus_message_iter_close_container(&ent, &var);
    p_dbus_message_iter_close_container(arr, &ent);
}

static void dbus_append_dict_bool(DBusMessageIter *arr, const char *k, dbus_bool_t v) {
    DBusMessageIter ent, var;
    p_dbus_message_iter_open_container(arr, DBUS_TYPE_DICT_ENTRY, NULL, &ent);
    p_dbus_message_iter_append_basic(&ent, DBUS_TYPE_STRING, &k);
    p_dbus_message_iter_open_container(&ent, DBUS_TYPE_VARIANT, "b", &var);
    p_dbus_message_iter_append_basic(&var, DBUS_TYPE_BOOLEAN, &v);
    p_dbus_message_iter_close_container(&ent, &var);
    p_dbus_message_iter_close_container(arr, &ent);
}

static const char *MPRIS_INTROSPECT_XML =
    "<!DOCTYPE node PUBLIC \"-//freedesktop//DTD D-BUS Object Introspection 1.0//EN\"\n"
    "\"http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd\">\n"
    "<node>\n"
    "  <interface name=\"org.freedesktop.DBus.Introspectable\">\n"
    "    <method name=\"Introspect\"><arg name=\"data\" direction=\"out\" type=\"s\"/></method>\n"
    "  </interface>\n"
    "  <interface name=\"org.freedesktop.DBus.Properties\">\n"
    "    <method name=\"Get\"><arg direction=\"in\" type=\"s\"/><arg direction=\"in\" type=\"s\"/><arg direction=\"out\" type=\"v\"/></method>\n"
    "    <method name=\"GetAll\"><arg direction=\"in\" type=\"s\"/><arg direction=\"out\" type=\"a{sv}\"/></method>\n"
    "    <signal name=\"PropertiesChanged\"><arg type=\"s\"/><arg type=\"a{sv}\"/><arg type=\"as\"/></signal>\n"
    "  </interface>\n"
    "  <interface name=\"org.mpris.MediaPlayer2\">\n"
    "    <property name=\"CanQuit\" type=\"b\" access=\"read\"/>\n"
    "    <property name=\"CanRaise\" type=\"b\" access=\"read\"/>\n"
    "    <property name=\"Identity\" type=\"s\" access=\"read\"/>\n"
    "  </interface>\n"
    "  <interface name=\"org.mpris.MediaPlayer2.Player\">\n"
    "    <method name=\"Next\"/>\n"
    "    <method name=\"Previous\"/>\n"
    "    <method name=\"Pause\"/>\n"
    "    <method name=\"PlayPause\"/>\n"
    "    <method name=\"Stop\"/>\n"
    "    <method name=\"Play\"/>\n"
    "    <property name=\"PlaybackStatus\" type=\"s\" access=\"read\"/>\n"
    "    <property name=\"CanGoNext\" type=\"b\" access=\"read\"/>\n"
    "    <property name=\"CanGoPrevious\" type=\"b\" access=\"read\"/>\n"
    "    <property name=\"CanPlay\" type=\"b\" access=\"read\"/>\n"
    "    <property name=\"CanPause\" type=\"b\" access=\"read\"/>\n"
    "    <property name=\"CanControl\" type=\"b\" access=\"read\"/>\n"
    "  </interface>\n"
    "</node>\n";

static void mpris_emit_status(DBusConnection *conn, bool playing) {
    if (!p_dbus_message_new_signal) return;
    DBusMessage *sig = p_dbus_message_new_signal("/org/mpris/MediaPlayer2",
                                                 "org.freedesktop.DBus.Properties",
                                                 "PropertiesChanged");
    if (!sig) return;
    DBusMessageIter it, arr, inv;
    p_dbus_message_iter_init_append(sig, &it);
    const char *iface = "org.mpris.MediaPlayer2.Player";
    p_dbus_message_iter_append_basic(&it, DBUS_TYPE_STRING, &iface);
    p_dbus_message_iter_open_container(&it, DBUS_TYPE_ARRAY, "{sv}", &arr);
    dbus_append_dict_str(&arr, "PlaybackStatus", playing ? "Playing" : "Paused");
    p_dbus_message_iter_close_container(&it, &arr);
    p_dbus_message_iter_open_container(&it, DBUS_TYPE_ARRAY, "s", &inv);
    p_dbus_message_iter_close_container(&it, &inv);
    p_dbus_connection_send(conn, sig, NULL);
    p_dbus_connection_flush(conn);
    p_dbus_message_unref(sig);
}

static void *mpris_thread_fn(void *arg) {
    (void)arg;
    void *h = dlopen("libdbus-1.so.3", RTLD_LAZY);
    if (!h) return NULL;
    p_dbus_error_init                    = dlsym(h, "dbus_error_init");
    p_dbus_bus_get                       = dlsym(h, "dbus_bus_get");
    p_dbus_bus_request_name              = dlsym(h, "dbus_bus_request_name");
    p_dbus_connection_read_write         = dlsym(h, "dbus_connection_read_write");
    p_dbus_connection_pop_message        = dlsym(h, "dbus_connection_pop_message");
    p_dbus_message_is_method_call        = dlsym(h, "dbus_message_is_method_call");
    p_dbus_message_new_method_return     = dlsym(h, "dbus_message_new_method_return");
    p_dbus_message_new_error             = dlsym(h, "dbus_message_new_error");
    p_dbus_message_get_type              = dlsym(h, "dbus_message_get_type");
    p_dbus_message_new_signal            = dlsym(h, "dbus_message_new_signal");
    p_dbus_connection_send               = dlsym(h, "dbus_connection_send");
    p_dbus_connection_flush              = dlsym(h, "dbus_connection_flush");
    p_dbus_message_unref                 = dlsym(h, "dbus_message_unref");
    p_dbus_message_get_args              = dlsym(h, "dbus_message_get_args");
    p_dbus_message_iter_init_append      = dlsym(h, "dbus_message_iter_init_append");
    p_dbus_message_iter_open_container   = dlsym(h, "dbus_message_iter_open_container");
    p_dbus_message_iter_close_container  = dlsym(h, "dbus_message_iter_close_container");
    p_dbus_message_iter_append_basic     = dlsym(h, "dbus_message_iter_append_basic");
    if (!p_dbus_bus_get || !p_dbus_connection_pop_message) return NULL;

    DBusError err;
    p_dbus_error_init(&err);
    DBusConnection *conn = p_dbus_bus_get(DBUS_BUS_SESSION, &err);
    if (!conn) return NULL;
    p_dbus_bus_request_name(conn, "org.mpris.MediaPlayer2.spicyrift", 0, &err);

    bool last_playing = g_playing;
    mpris_emit_status(conn, last_playing);

    while (!g_quit) {
        if (g_playing != last_playing) {
            last_playing = g_playing;
            mpris_emit_status(conn, last_playing);
        }
        p_dbus_connection_read_write(conn, 50);
        DBusMessage *msg;
        while ((msg = p_dbus_connection_pop_message(conn)) != NULL) {
            DBusMessage *reply = NULL;
            if (p_dbus_message_is_method_call(msg, "org.freedesktop.DBus.Introspectable", "Introspect")) {
                reply = p_dbus_message_new_method_return(msg);
                DBusMessageIter it;
                p_dbus_message_iter_init_append(reply, &it);
                p_dbus_message_iter_append_basic(&it, DBUS_TYPE_STRING, &MPRIS_INTROSPECT_XML);
            } else if (p_dbus_message_is_method_call(msg, "org.mpris.MediaPlayer2.Player", "PlayPause")) {
                g_mpris_cmd = MPRIS_PLAYPAUSE;
                reply = p_dbus_message_new_method_return(msg);
            } else if (p_dbus_message_is_method_call(msg, "org.mpris.MediaPlayer2.Player", "Play")) {
                g_mpris_cmd = MPRIS_PLAY;
                reply = p_dbus_message_new_method_return(msg);
            } else if (p_dbus_message_is_method_call(msg, "org.mpris.MediaPlayer2.Player", "Pause")) {
                g_mpris_cmd = MPRIS_PAUSE;
                reply = p_dbus_message_new_method_return(msg);
            } else if (p_dbus_message_is_method_call(msg, "org.mpris.MediaPlayer2.Player", "Stop")) {
                g_mpris_cmd = MPRIS_STOP;
                reply = p_dbus_message_new_method_return(msg);
            } else if (p_dbus_message_is_method_call(msg, "org.mpris.MediaPlayer2.Player", "Next")) {
                g_mpris_cmd = MPRIS_NEXT;
                reply = p_dbus_message_new_method_return(msg);
            } else if (p_dbus_message_is_method_call(msg, "org.mpris.MediaPlayer2.Player", "Previous")) {
                g_mpris_cmd = MPRIS_PREV;
                reply = p_dbus_message_new_method_return(msg);
            } else if (p_dbus_message_is_method_call(msg, "org.mpris.MediaPlayer2.Player", "PlaybackStatus")) {
                reply = p_dbus_message_new_method_return(msg);
                DBusMessageIter it;
                const char *st = g_playing ? "Playing" : "Paused";
                p_dbus_message_iter_init_append(reply, &it);
                p_dbus_message_iter_append_basic(&it, DBUS_TYPE_STRING, &st);
            } else if (p_dbus_message_is_method_call(msg, "org.freedesktop.DBus.Properties", "Get")) {
                const char *iface = NULL, *prop = NULL;
                p_dbus_error_init(&err);
                if (p_dbus_message_get_args(msg, &err, DBUS_TYPE_STRING, &iface, DBUS_TYPE_STRING, &prop, 0)) {
                    reply = p_dbus_message_new_method_return(msg);
                    DBusMessageIter it, var;
                    p_dbus_message_iter_init_append(reply, &it);
                    if (strcmp(prop, "PlaybackStatus") == 0) {
                        const char *st = g_playing ? "Playing" : "Paused";
                        p_dbus_message_iter_open_container(&it, DBUS_TYPE_VARIANT, "s", &var);
                        p_dbus_message_iter_append_basic(&var, DBUS_TYPE_STRING, &st);
                        p_dbus_message_iter_close_container(&it, &var);
                    } else if (strcmp(prop, "Identity") == 0) {
                        const char *id = "SpicyRift";
                        p_dbus_message_iter_open_container(&it, DBUS_TYPE_VARIANT, "s", &var);
                        p_dbus_message_iter_append_basic(&var, DBUS_TYPE_STRING, &id);
                        p_dbus_message_iter_close_container(&it, &var);
                    } else {
                        dbus_bool_t t = 1;
                        p_dbus_message_iter_open_container(&it, DBUS_TYPE_VARIANT, "b", &var);
                        p_dbus_message_iter_append_basic(&var, DBUS_TYPE_BOOLEAN, &t);
                        p_dbus_message_iter_close_container(&it, &var);
                    }
                }
            } else if (p_dbus_message_is_method_call(msg, "org.freedesktop.DBus.Properties", "GetAll")) {
                const char *iface = NULL;
                p_dbus_error_init(&err);
                if (p_dbus_message_get_args(msg, &err, DBUS_TYPE_STRING, &iface, 0)) {
                    reply = p_dbus_message_new_method_return(msg);
                    DBusMessageIter it, arr;
                    p_dbus_message_iter_init_append(reply, &it);
                    p_dbus_message_iter_open_container(&it, DBUS_TYPE_ARRAY, "{sv}", &arr);
                    if (strcmp(iface, "org.mpris.MediaPlayer2.Player") == 0) {
                        dbus_append_dict_str(&arr, "PlaybackStatus", g_playing ? "Playing" : "Paused");
                        dbus_append_dict_bool(&arr, "CanControl", 1);
                        dbus_append_dict_bool(&arr, "CanPlay", 1);
                        dbus_append_dict_bool(&arr, "CanPause", 1);
                        dbus_append_dict_bool(&arr, "CanGoNext", 1);
                        dbus_append_dict_bool(&arr, "CanGoPrevious", 1);
                    } else {
                        dbus_append_dict_str(&arr, "Identity", "SpicyRift");
                        dbus_append_dict_bool(&arr, "CanQuit", 1);
                        dbus_append_dict_bool(&arr, "CanRaise", 0);
                    }
                    p_dbus_message_iter_close_container(&it, &arr);
                }
            }
            if (!reply && p_dbus_message_get_type && p_dbus_message_new_error && p_dbus_message_get_type(msg) == 1) {
                reply = p_dbus_message_new_error(msg, "org.freedesktop.DBus.Error.UnknownMethod", "Unknown method");
            }
            if (reply) {
                p_dbus_connection_send(conn, reply, NULL);
                p_dbus_connection_flush(conn);
                p_dbus_message_unref(reply);
            }
            p_dbus_message_unref(msg);
        }
    }
    return NULL;
}

static void save_current_lrc(void) {
    if (kr_queue_count(ST) == 0 || kr_lyrics_count(ST) == 0) return;
    uint64_t tid = kr_queue_slot_track(ST, kr_queue_cur_slot(ST));
    const char *mp3_path = (const char *)(uintptr_t)kr_queue_path(ST, tid);
    char lrc_out[300];
    strncpy(lrc_out, mp3_path, sizeof(lrc_out) - 5);
    lrc_out[sizeof(lrc_out) - 5] = 0;
    char *dot = strrchr(lrc_out, '.');
    if (dot) *dot = 0;
    strcat(lrc_out, ".lrc");

    FILE *f = fopen(lrc_out, "wb");
    if (!f) return;
    uint64_t n = kr_lyrics_count(ST);
    for (uint64_t i = 0; i < n; i++) {
        uint64_t ms = kr_lyrics_time_ms(ST, i);
        uint64_t mins = ms / 60000ULL;
        uint64_t secs = (ms / 1000ULL) % 60ULL;
        uint64_t cs   = (ms % 1000ULL) / 10ULL;
        const char *txt = (const char *)(uintptr_t)kr_lyrics_text(ST, i);
        fprintf(f, "[%02llu:%02llu.%02llu]%s\n",
                (unsigned long long)mins, (unsigned long long)secs, (unsigned long long)cs, txt);
    }
    fclose(f);
    fprintf(stderr, "Saved synced LRC: %s\n", lrc_out);
}

static uint64_t get_pos_ms(void) {
    pthread_mutex_lock(&g_audio_mtx);
    uint64_t ms = (g_audio.rate > 0) ? (uint64_t)((g_play_frame * 1000ULL) / g_audio.rate) : 0;
    pthread_mutex_unlock(&g_audio_mtx);
    return ms;
}

static uint64_t get_dur_ms(void) {
    pthread_mutex_lock(&g_audio_mtx);
    uint64_t ms = g_audio.dur_ms;
    pthread_mutex_unlock(&g_audio_mtx);
    return ms;
}

static void seek_to_ms(int64_t target_ms) {
    pthread_mutex_lock(&g_audio_mtx);
    if (g_audio.rate > 0 && g_audio.frames > 0) {
        if (target_ms < 0) target_ms = 0;
        size_t f = (size_t)(((uint64_t)target_ms * g_audio.rate) / 1000ULL);
        if (f >= g_audio.frames) f = g_audio.frames - 1;
        g_play_frame = f;
        g_track_ended = false;
    }
    pthread_mutex_unlock(&g_audio_mtx);
}

static void load_current_track(void) {
    if (kr_queue_count(ST) == 0) return;
    uint64_t slot = kr_queue_cur_slot(ST);
    uint64_t tid  = kr_queue_slot_track(ST, slot);
    const char *mp3_path = (const char *)(uintptr_t)kr_queue_path(ST, tid);
    const char *lrc_path = (const char *)(uintptr_t)kr_queue_lrc_path(ST, tid);

    DecodedAudio next = {0};
    if (!decode_mp3_file(mp3_path, &next)) {
        fprintf(stderr, "Failed to decode: %s\n", mp3_path);
        return;
    }

    kr_queue_set_dur(ST, tid, next.dur_ms);

    // Load matching .lrc / .txt lyrics into KernRift parser
    kr_lyrics_clear(ST);
    if (lrc_path && lrc_path[0]) {
        FILE *f = fopen(lrc_path, "rb");
        if (f) {
            fseek(f, 0, SEEK_END);
            long sz = ftell(f);
            fseek(f, 0, SEEK_SET);
            if (sz > 0 && sz < 512 * 1024) {
                uint8_t *buf = malloc((size_t)sz + 1);
                if (fread(buf, 1, (size_t)sz, f) == (size_t)sz) {
                    buf[sz] = 0;
                    kr_lyrics_parse(ST, (uint64_t)(uintptr_t)buf, (uint64_t)sz, next.dur_ms);
                }
                free(buf);
            }
            fclose(f);
        }
    }

    pthread_mutex_lock(&g_audio_mtx);
    free(g_audio.pcm);
    g_audio = next;
    g_play_frame = 0;
    g_track_ended = false;
    g_playing = true;
    pthread_mutex_unlock(&g_audio_mtx);
}

// ---------------------------------------------------------------------------
// ApexSans ARF1 Font Atlas Loader (Reads KernRift's embedded ARF1 blobs!)
// ---------------------------------------------------------------------------
typedef struct {
    uint32_t cp;
    uint16_t adv;
    int8_t   lb;
    int8_t   top;
    uint8_t  w, h;
    float    u0, v0, u1, v1;
} GlyphInfo;

typedef struct {
    GLuint     tex;
    int        atlas_w, atlas_h;
    int        px, ascent, descent, line_h;
    int        count, tofu_idx;
    GlyphInfo *glyphs;
} ArfFont;

static uint16_t rd_u16(const uint8_t *p) { return (uint16_t)p[0] | ((uint16_t)p[1] << 8); }
static uint32_t rd_u32(const uint8_t *p) { return (uint32_t)rd_u16(p) | ((uint32_t)rd_u16(p + 2) << 16); }

static bool load_arf1_font(ArfFont *f, uint64_t px_req) {
    const uint8_t *blob = (const uint8_t *)(uintptr_t)kr_font_blob(px_req);
    uint64_t len = kr_font_len(px_req);
    if (!blob || len < 16 || memcmp(blob, "ARF1", 4) != 0) return false;

    f->px       = rd_u16(blob + 4);
    f->ascent   = rd_u16(blob + 6);
    f->descent  = rd_u16(blob + 8);
    f->line_h   = rd_u16(blob + 10);
    f->count    = rd_u16(blob + 12);
    f->tofu_idx = rd_u16(blob + 14);
    f->glyphs   = calloc((size_t)f->count, sizeof(GlyphInfo));

    const uint8_t *tbl = blob + 16;
    const uint8_t *bmp_base = tbl + (size_t)f->count * 12;

    int aw = 1024, ah = 1024;
    uint8_t *atlas = calloc((size_t)(aw * ah), 1);
    int cx = 2, cy = 2, row_h = 0;

    for (int i = 0; i < f->count; i++) {
        const uint8_t *rec = tbl + i * 12;
        GlyphInfo *g = &f->glyphs[i];
        g->cp  = rd_u32(rec + 0);
        g->adv = rd_u16(rec + 4);
        g->lb  = (int8_t)rec[6];
        g->top = (int8_t)rec[7];
        g->w   = rec[8];
        g->h   = rec[9];
        uint32_t off = (uint32_t)rd_u16(rec + 10) * 4;

        if (g->w > 0 && g->h > 0) {
            if (cx + g->w + 2 >= aw) { cx = 2; cy += row_h + 2; row_h = 0; }
            if (cy + g->h + 2 >= ah) continue;
            if (g->h > row_h) row_h = g->h;

            int stride = (g->w + 3) / 4; // 2 bits/px, pixel 0 in bits 7:6
            const uint8_t *src = bmp_base + off;
            for (int y = 0; y < g->h; y++) {
                for (int x = 0; x < g->w; x++) {
                    uint8_t byte = src[y * stride + (x >> 2)];
                    uint8_t val = (byte >> (6 - 2 * (x & 3))) & 3;
                    uint8_t alpha = (uint8_t)(val * 85); // 0, 85, 170, 255
                    atlas[(cy + y) * aw + (cx + x)] = alpha;
                }
            }
            g->u0 = (float)cx / (float)aw;
            g->v0 = (float)cy / (float)ah;
            g->u1 = (float)(cx + g->w) / (float)aw;
            g->v1 = (float)(cy + g->h) / (float)ah;
            cx += g->w + 2;
        }
    }

    f->atlas_w = aw;
    f->atlas_h = ah;
    glGenTextures(1, &f->tex);
    glBindTexture(GL_TEXTURE_2D, f->tex);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_ALPHA, aw, ah, 0, GL_ALPHA, GL_UNSIGNED_BYTE, atlas);
    free(atlas);
    return true;
}

static const GlyphInfo *find_glyph(const ArfFont *f, uint32_t cp) {
    int lo = 0, hi = f->count - 2; // last entry is tofu
    while (lo <= hi) {
        int mid = (lo + hi) >> 1;
        if (f->glyphs[mid].cp == cp) return &f->glyphs[mid];
        if (f->glyphs[mid].cp < cp) lo = mid + 1;
        else hi = mid - 1;
    }
    return &f->glyphs[f->tofu_idx];
}

// Minimal UTF-8 decoder
static uint32_t utf8_next(const char **s) {
    const unsigned char *p = (const unsigned char *)(*s);
    if (!*p) return 0;
    if (*p < 0x80) { *s += 1; return *p; }
    if ((*p & 0xE0) == 0xC0 && p[1]) {
        uint32_t cp = ((*p & 0x1F) << 6) | (p[1] & 0x3F);
        *s += 2; return cp;
    }
    if ((*p & 0xF0) == 0xE0 && p[1] && p[2]) {
        uint32_t cp = ((*p & 0x0F) << 12) | ((p[1] & 0x3F) << 6) | (p[2] & 0x3F);
        *s += 3; return cp;
    }
    *s += 1; return '?';
}

static float measure_text(const ArfFont *f, const char *txt, float scale) {
    float w = 0.0f;
    const char *p = txt;
    while (*p) {
        uint32_t cp = utf8_next(&p);
        const GlyphInfo *g = find_glyph(f, cp);
        w += (float)g->adv * scale;
    }
    return w;
}

static void draw_text(const ArfFont *f, float x, float y, float scale,
                      float r, float g_c, float b, float a, const char *txt) {
    if (!txt || !*txt || a <= 0.01f) return;
    glEnable(GL_TEXTURE_2D);
    glBindTexture(GL_TEXTURE_2D, f->tex);
    glColor4f(r, g_c, b, a);
    glBegin(GL_QUADS);
    const char *p = txt;
    float pen_x = x;
    while (*p) {
        uint32_t cp = utf8_next(&p);
        const GlyphInfo *g = find_glyph(f, cp);
        if (g->w > 0 && g->h > 0) {
            float x0 = pen_x + (float)g->lb * scale;
            float y0 = y - (float)g->top * scale;
            float x1 = x0 + (float)g->w * scale;
            float y1 = y0 + (float)g->h * scale;
            glTexCoord2f(g->u0, g->v0); glVertex2f(x0, y0);
            glTexCoord2f(g->u1, g->v0); glVertex2f(x1, y0);
            glTexCoord2f(g->u1, g->v1); glVertex2f(x1, y1);
            glTexCoord2f(g->u0, g->v1); glVertex2f(x0, y1);
        }
        pen_x += (float)g->adv * scale;
    }
    glEnd();
    glDisable(GL_TEXTURE_2D);
}

static void draw_spicy_active_line(const ArfFont *f, float x, float y, float base_scale,
                                   uint64_t line_idx, uint64_t pos_ms, uint64_t dur_ms,
                                   float energy, float edge,
                                   float ar, float ag, float ab, const char *txt) {
    if (!txt || !*txt || edge <= 0.01f) return;
    int word_starts[64], word_lens[64], nwords = 0;
    const char *p = txt;
    int idx = 0;
    while (p[idx] && nwords < 64) {
        while (p[idx] == ' ') idx++;
        if (!p[idx]) break;
        word_starts[nwords] = idx;
        int len = 0;
        while (p[idx] && p[idx] != ' ') { idx++; len++; }
        word_lens[nwords] = len;
        nwords++;
    }
    if (nwords == 0) return;

    uint64_t elrc_words = kr_lyrics_word_count(ST, line_idx);
    float fallback_prog = (float)kr_lyrics_line_progress_fp(ST, line_idx, pos_ms, dur_ms) / 65536.0f;
    float space_adv = (float)find_glyph(f, ' ')->adv * base_scale;
    float pen_x = x;

    for (int w = 0; w < nwords; w++) {
        char wbuf[128];
        int len = word_lens[w];
        if (len > 127) len = 127;
        memcpy(wbuf, txt + word_starts[w], (size_t)len);
        wbuf[len] = 0;

        float w_prog;
        if (elrc_words > 0 && (uint64_t)w < elrc_words) {
            w_prog = (float)kr_lyrics_word_progress_fp(ST, line_idx, (uint64_t)w, pos_ms) / 65536.0f;
        } else {
            w_prog = fallback_prog * (float)nwords - (float)w;
            if (w_prog < 0.0f) w_prog = 0.0f;
            if (w_prog > 1.0f) w_prog = 1.0f;
        }

        // Smooth lift & pop on the exact word currently being spoken
        float active_peak = (w_prog > 0.0f && w_prog < 1.0f) ? sinf(w_prog * 3.14159265f) : 0.0f;
        float lift_y = -6.0f * active_peak - 2.0f * w_prog;
        float w_scale = base_scale * (1.0f + 0.075f * active_peak + 0.02f * energy);
        float alpha = (0.34f + 0.66f * w_prog) * edge;

        if (w_prog > 0.02f) {
            float glow_a = (0.22f * w_prog + 0.42f * active_peak + 0.14f * energy) * edge;
            float gr = 0.55f + 0.45f * ar;
            float gg = 0.55f + 0.45f * ag;
            float gb = 0.55f + 0.45f * ab;
            draw_text(f, pen_x - 1.5f, y + lift_y + 1.5f, w_scale, gr, gg, gb, glow_a, wbuf);
            draw_text(f, pen_x + 1.5f, y + lift_y - 1.5f, w_scale, gr, gg, gb, glow_a * 0.8f, wbuf);
        }

        draw_text(f, pen_x, y + lift_y, w_scale, 1.0f, 1.0f, 1.0f, alpha, wbuf);
        pen_x += measure_text(f, wbuf, w_scale) + space_adv;
    }
}

static int x11_ignore_err(Display *d, XErrorEvent *e) { (void)d; (void)e; return 0; }

static void grab_media_keys(Display *dpy, Window root) {
    KeySym media_syms[] = {
        XF86XK_AudioPlay, XF86XK_AudioPause, XF86XK_AudioStop,
        XF86XK_AudioNext, XF86XK_AudioPrev
    };
    unsigned int mods[] = { 0, Mod2Mask, LockMask, Mod2Mask | LockMask };
    for (size_t i = 0; i < sizeof(media_syms)/sizeof(media_syms[0]); i++) {
        KeyCode kc = XKeysymToKeycode(dpy, media_syms[i]);
        if (!kc) continue;
        for (size_t m = 0; m < 4; m++) {
            XGrabKey(dpy, kc, mods[m], root, False, GrabModeAsync, GrabModeAsync);
        }
    }
}

static void draw_rect(float x, float y, float w, float h, float r, float g, float b, float a) {
    glColor4f(r, g, b, a);
    glBegin(GL_QUADS);
    glVertex2f(x, y);
    glVertex2f(x + w, y);
    glVertex2f(x + w, y + h);
    glVertex2f(x, y + h);
    glEnd();
}

// ---------------------------------------------------------------------------
// OpenGL 2.1 GLSL Shader for Spicy-Lyrics Animated Blurred Fluid Background
// ---------------------------------------------------------------------------
static PFNGLCREATESHADERPROC        glCreateShader_p;
static PFNGLSHADERSOURCEPROC        glShaderSource_p;
static PFNGLCOMPILESHADERPROC       glCompileShader_p;
static PFNGLCREATEPROGRAMPROC       glCreateProgram_p;
static PFNGLATTACHSHADERPROC        glAttachShader_p;
static PFNGLLINKPROGRAMPROC         glLinkProgram_p;
static PFNGLUSEPROGRAMPROC          glUseProgram_p;
static PFNGLGETUNIFORMLOCATIONPROC  glGetUniformLocation_p;
static PFNGLUNIFORM1FPROC           glUniform1f_p;
static PFNGLUNIFORM2FPROC           glUniform2f_p;
static PFNGLUNIFORM3FPROC           glUniform3f_p;

static GLuint g_bg_prog = 0;

static const char *BG_FRAG_SRC =
    "#version 120\n"
    "uniform float u_time;\n"
    "uniform vec2  u_res;\n"
    "uniform float u_energy;\n"
    "uniform vec3  u_c0;\n"
    "uniform vec3  u_c1;\n"
    "uniform vec3  u_c2;\n"
    "void main() {\n"
    "  vec2 uv = gl_FragCoord.xy / u_res;\n"
    "  float t = u_time * 0.28;\n"
    "  vec2 p0 = vec2(0.28 + 0.22 * sin(t * 1.1), 0.62 + 0.20 * cos(t * 0.8));\n"
    "  vec2 p1 = vec2(0.72 + 0.20 * cos(t * 0.9), 0.36 + 0.24 * sin(t * 1.2));\n"
    "  vec2 p2 = vec2(0.50 + 0.26 * sin(t * 0.6 + 2.0), 0.50 + 0.22 * cos(t * 0.7 + 1.1));\n"
    "  float d0 = exp(-3.4 * dot(uv - p0, uv - p0));\n"
    "  float d1 = exp(-3.2 * dot(uv - p1, uv - p1));\n"
    "  float d2 = exp(-2.8 * dot(uv - p2, uv - p2));\n"
    "  float pulse = 0.88 + 0.55 * u_energy;\n"
    "  vec3 col = vec3(0.035, 0.03, 0.055);\n"
    "  col += u_c0 * d0 * 0.85 * pulse;\n"
    "  col += u_c1 * d1 * 0.78 * pulse;\n"
    "  col += u_c2 * d2 * 0.65 * pulse;\n"
    "  float vig = 1.0 - 0.52 * dot(uv - 0.5, uv - 0.5);\n"
    "  col *= vig;\n"
    "  gl_FragColor = vec4(col, 1.0);\n"
    "}\n";

static void init_bg_shader(void) {
    glCreateShader_p       = (PFNGLCREATESHADERPROC)glXGetProcAddress((const GLubyte *)"glCreateShader");
    glShaderSource_p       = (PFNGLSHADERSOURCEPROC)glXGetProcAddress((const GLubyte *)"glShaderSource");
    glCompileShader_p      = (PFNGLCOMPILESHADERPROC)glXGetProcAddress((const GLubyte *)"glCompileShader");
    glCreateProgram_p      = (PFNGLCREATEPROGRAMPROC)glXGetProcAddress((const GLubyte *)"glCreateProgram");
    glAttachShader_p       = (PFNGLATTACHSHADERPROC)glXGetProcAddress((const GLubyte *)"glAttachShader");
    glLinkProgram_p        = (PFNGLLINKPROGRAMPROC)glXGetProcAddress((const GLubyte *)"glLinkProgram");
    glUseProgram_p         = (PFNGLUSEPROGRAMPROC)glXGetProcAddress((const GLubyte *)"glUseProgram");
    glGetUniformLocation_p = (PFNGLGETUNIFORMLOCATIONPROC)glXGetProcAddress((const GLubyte *)"glGetUniformLocation");
    glUniform1f_p          = (PFNGLUNIFORM1FPROC)glXGetProcAddress((const GLubyte *)"glUniform1f");
    glUniform2f_p          = (PFNGLUNIFORM2FPROC)glXGetProcAddress((const GLubyte *)"glUniform2f");
    glUniform3f_p          = (PFNGLUNIFORM3FPROC)glXGetProcAddress((const GLubyte *)"glUniform3f");
    if (!glCreateShader_p || !glCreateProgram_p) return;

    GLuint fs = glCreateShader_p(GL_FRAGMENT_SHADER);
    glShaderSource_p(fs, 1, &BG_FRAG_SRC, NULL);
    glCompileShader_p(fs);
    g_bg_prog = glCreateProgram_p();
    glAttachShader_p(g_bg_prog, fs);
    glLinkProgram_p(g_bg_prog);
}

static void unpack_rgb(uint64_t hex, float *r, float *g, float *b) {
    *r = (float)((hex >> 16) & 255) / 255.0f;
    *g = (float)((hex >> 8) & 255) / 255.0f;
    *b = (float)(hex & 255) / 255.0f;
}

// ---------------------------------------------------------------------------
// Track Scanner (loads .mp3 files and pairs matching .lrc or .txt lyrics)
// ---------------------------------------------------------------------------
static bool has_ext_ci(const char *name, const char *ext) {
    size_t nl = strlen(name), el = strlen(ext);
    if (nl < el) return false;
    return strcasecmp(name + nl - el, ext) == 0;
}

static void add_mp3_path(const char *path) {
    const char *base = strrchr(path, '/');
    base = base ? base + 1 : path;
    char title[256];
    strncpy(title, base, sizeof(title) - 1);
    title[sizeof(title) - 1] = 0;
    char *dot = strrchr(title, '.');
    if (dot) *dot = 0;
    for (char *p = title; *p; p++) if (*p == '_') *p = ' ';

    // Look for sibling .lrc first, then .txt
    char lrc[256] = {0};
    char stem[248];
    strncpy(stem, path, sizeof(stem) - 1);
    stem[sizeof(stem) - 1] = 0;
    char *pdot = strrchr(stem, '.');
    if (pdot) *pdot = 0;

    snprintf(lrc, sizeof(lrc), "%s.lrc", stem);
    if (access(lrc, R_OK) != 0) {
        snprintf(lrc, sizeof(lrc), "%s.txt", stem);
        if (access(lrc, R_OK) != 0) lrc[0] = 0;
    }

    kr_queue_add(ST, (uint64_t)(uintptr_t)title, (uint64_t)(uintptr_t)path, (uint64_t)(uintptr_t)lrc, 0);
}

static int cmp_str_ptr(const void *a, const void *b) {
    return strcasecmp(*(const char *const *)a, *(const char *const *)b);
}

static void scan_path_arg(const char *arg) {
    struct stat st;
    if (stat(arg, &st) != 0) return;
    if (S_ISREG(st.st_mode)) {
        if (has_ext_ci(arg, ".mp3")) add_mp3_path(arg);
        return;
    }
    if (S_ISDIR(st.st_mode)) {
        DIR *d = opendir(arg);
        if (!d) return;
        char *list[128];
        int n = 0;
        struct dirent *ent;
        while ((ent = readdir(d)) != NULL && n < 128) {
            if (has_ext_ci(ent->d_name, ".mp3")) {
                char full[512];
                snprintf(full, sizeof(full), "%s/%s", arg, ent->d_name);
                list[n++] = strdup(full);
            }
        }
        closedir(d);
        qsort(list, (size_t)n, sizeof(char *), cmp_str_ptr);
        for (int i = 0; i < n; i++) {
            add_mp3_path(list[i]);
            free(list[i]);
        }
    }
}

static uint64_t now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000ULL + (uint64_t)ts.tv_nsec / 1000000ULL;
}

static void fmt_time(uint64_t ms, char *out, size_t cap) {
    uint64_t s = ms / 1000ULL;
    snprintf(out, cap, "%llu:%02llu", (unsigned long long)(s / 60ULL), (unsigned long long)(s % 60ULL));
}

// ---------------------------------------------------------------------------
// Main Application Loop (X11 + OpenGL)
// ---------------------------------------------------------------------------
int main(int argc, char **argv) {
    if (!init_mpg123() || !init_pulse()) return 1;

    kr_queue_clear(ST);
    if (argc > 1) {
        for (int i = 1; i < argc; i++) scan_path_arg(argv[i]);
    } else {
        scan_path_arg("./tracks");
    }

    Display *dpy = XOpenDisplay(NULL);
    if (!dpy) { fprintf(stderr, "Error: cannot open X11 display\n"); return 1; }

    int screen = DefaultScreen(dpy);
    static int gl_attrs[] = { GLX_RGBA, GLX_DEPTH_SIZE, 24, GLX_DOUBLEBUFFER, None };
    XVisualInfo *vi = glXChooseVisual(dpy, screen, gl_attrs);
    if (!vi) { fprintf(stderr, "Error: no GLX visual\n"); return 1; }

    Colormap cmap = XCreateColormap(dpy, RootWindow(dpy, screen), vi->visual, AllocNone);
    XSetWindowAttributes swa;
    swa.colormap = cmap;
    swa.event_mask = ExposureMask | KeyPressMask | ButtonPressMask | StructureNotifyMask;

    int win_w = 1120, win_h = 720;
    Window win = XCreateWindow(dpy, RootWindow(dpy, screen), 0, 0, (unsigned)win_w, (unsigned)win_h,
                               0, vi->depth, InputOutput, vi->visual, CWColormap | CWEventMask, &swa);
    XStoreName(dpy, win, "SpicyRift — Native KernRift MP3 & Lyrics Player");
    XClassHint ch = { "spicyrift", "SpicyRift" };
    XSetClassHint(dpy, win, &ch);
    Atom wm_delete = XInternAtom(dpy, "WM_DELETE_WINDOW", False);
    XSetWMProtocols(dpy, win, &wm_delete, 1);
    XSetErrorHandler(x11_ignore_err);
    grab_media_keys(dpy, RootWindow(dpy, screen));
    XMapWindow(dpy, win);

    GLXContext glc = glXCreateContext(dpy, vi, NULL, GL_TRUE);
    glXMakeCurrent(dpy, win, glc);
    init_bg_shader();

    ArfFont font16 = {0}, font24 = {0}, font32 = {0};
    load_arf1_font(&font16, 16);
    load_arf1_font(&font24, 24);
    load_arf1_font(&font32, 32);

    pthread_t audio_tid, mpris_tid;
    pthread_create(&audio_tid, NULL, audio_thread_fn, NULL);
    pthread_create(&mpris_tid, NULL, mpris_thread_fn, NULL);

    if (kr_queue_count(ST) > 0) load_current_track();

    bool show_queue = false;
    float queue_anim = 0.0f;
    bool sync_mode = false;
    uint64_t sync_idx = 0;
    uint64_t last_t = now_ms();
    uint64_t start_t = last_t;

    while (!g_quit) {
        // Handle global MPRIS2 D-Bus media key commands (Wayland/GNOME)
        int mcmd = g_mpris_cmd;
        if (mcmd != MPRIS_NONE) {
            g_mpris_cmd = MPRIS_NONE;
            if (mcmd == MPRIS_PLAYPAUSE) {
                pthread_mutex_lock(&g_audio_mtx); g_playing = !g_playing; pthread_mutex_unlock(&g_audio_mtx);
            } else if (mcmd == MPRIS_PLAY) {
                pthread_mutex_lock(&g_audio_mtx); g_playing = true; pthread_mutex_unlock(&g_audio_mtx);
            } else if (mcmd == MPRIS_PAUSE) {
                pthread_mutex_lock(&g_audio_mtx); g_playing = false; pthread_mutex_unlock(&g_audio_mtx);
            } else if (mcmd == MPRIS_STOP) {
                pthread_mutex_lock(&g_audio_mtx); g_playing = false; g_play_frame = 0; pthread_mutex_unlock(&g_audio_mtx);
            } else if (mcmd == MPRIS_NEXT) {
                sync_mode = false; kr_queue_next(ST); load_current_track();
            } else if (mcmd == MPRIS_PREV) {
                sync_mode = false; kr_queue_prev(ST); load_current_track();
            }
        }

        // Auto-advance infinite circular queue on track end
        pthread_mutex_lock(&g_audio_mtx);
        bool ended = g_track_ended;
        pthread_mutex_unlock(&g_audio_mtx);
        if (ended && kr_queue_count(ST) > 0) {
            kr_queue_next(ST);
            load_current_track();
        }

        // Process X11 events
        while (XPending(dpy)) {
            XEvent ev;
            XNextEvent(dpy, &ev);
            if (ev.type == ClientMessage && (Atom)ev.xclient.data.l[0] == wm_delete) {
                g_quit = true;
            } else if (ev.type == ConfigureNotify) {
                win_w = ev.xconfigure.width;
                win_h = ev.xconfigure.height;
            } else if (ev.type == KeyPress) {
                KeySym ks = XLookupKeysym(&ev.xkey, 0);
                if (ks == XK_Escape) {
                    g_quit = true;
                } else if (ks == XK_space || ks == XF86XK_AudioPlay || ks == XF86XK_AudioPause) {
                    pthread_mutex_lock(&g_audio_mtx);
                    g_playing = !g_playing;
                    pthread_mutex_unlock(&g_audio_mtx);
                } else if (ks == XF86XK_AudioStop) {
                    pthread_mutex_lock(&g_audio_mtx);
                    g_playing = false;
                    g_play_frame = 0;
                    pthread_mutex_unlock(&g_audio_mtx);
                } else if (ks == XK_n || ks == XK_N || ks == XF86XK_AudioNext) {
                    kr_queue_next(ST);
                    load_current_track();
                } else if (ks == XK_p || ks == XK_P || ks == XF86XK_AudioPrev) {
                    kr_queue_prev(ST);
                    load_current_track();
                } else if (ks == XK_Right) {
                    seek_to_ms((int64_t)get_pos_ms() + 5000);
                } else if (ks == XK_Left) {
                    seek_to_ms((int64_t)get_pos_ms() - 5000);
                } else if (ks == XK_Up) {
                    g_volume = fminf(1.0f, g_volume + 0.05f);
                } else if (ks == XK_Down) {
                    g_volume = fmaxf(0.0f, g_volume - 0.05f);
                } else if (ks == XK_s || ks == XK_S) {
                    kr_queue_toggle_shuffle(ST, now_ms());
                } else if (ks == XK_l || ks == XK_L) {
                    if (!sync_mode && kr_lyrics_count(ST) > 0) {
                        sync_mode = true;
                        sync_idx = 0;
                        seek_to_ms(0);
                        pthread_mutex_lock(&g_audio_mtx); g_playing = true; pthread_mutex_unlock(&g_audio_mtx);
                    } else if (sync_mode) {
                        save_current_lrc();
                        sync_mode = false;
                    }
                } else if ((ks == XK_Return || ks == XK_KP_Enter) && sync_mode) {
                    uint64_t lcnt = kr_lyrics_count(ST);
                    if (sync_idx < lcnt) {
                        kr_lyrics_set_time_ms(ST, sync_idx, get_pos_ms());
                        sync_idx++;
                        if (sync_idx >= lcnt) {
                            save_current_lrc();
                            sync_mode = false;
                        }
                    }
                } else if (ks == XK_BackSpace && sync_mode && sync_idx > 0) {
                    sync_idx--;
                } else if (ks == XK_q || ks == XK_Q || ks == XK_Tab) {
                    show_queue = !show_queue;
                } else if (ks == XK_bracketleft) {
                    kr_queue_move(ST, kr_queue_cur_slot(ST), 0);
                } else if (ks == XK_bracketright) {
                    kr_queue_move(ST, kr_queue_cur_slot(ST), 1);
                }
            } else if (ev.type == ButtonPress && ev.xbutton.button == Button1) {
                float mx = (float)ev.xbutton.x;
                float my = (float)ev.xbutton.y;
                float bar_y = (float)win_h - 92.0f;
                float q_w = 310.0f * queue_anim;
                float main_w = (float)win_w - q_w;

                // Top-right Queue retract/expand pill
                if (mx >= main_w - 112.0f && mx <= main_w - 16.0f && my >= 14.0f && my <= 46.0f) {
                    show_queue = !show_queue;
                }

                // Click progress bar to seek
                float pb_x = 40.0f, pb_w = main_w - 80.0f, pb_y = bar_y + 14.0f;
                if (mx >= pb_x && mx <= pb_x + pb_w && my >= pb_y - 10.0f && my <= pb_y + 18.0f) {
                    float frac = (mx - pb_x) / pb_w;
                    if (frac < 0.0f) frac = 0.0f;
                    if (frac > 1.0f) frac = 1.0f;
                    seek_to_ms((int64_t)((double)get_dur_ms() * (double)frac));
                }
                // Bottom transport buttons
                float btn_y = bar_y + 42.0f;
                if (my >= btn_y && my <= btn_y + 34.0f) {
                    float cx = main_w * 0.5f;
                    if (mx >= cx - 105 && mx <= cx - 45) { kr_queue_prev(ST); load_current_track(); }
                    else if (mx >= cx - 35 && mx <= cx + 35) {
                        pthread_mutex_lock(&g_audio_mtx); g_playing = !g_playing; pthread_mutex_unlock(&g_audio_mtx);
                    }
                    else if (mx >= cx + 45 && mx <= cx + 105) { kr_queue_next(ST); load_current_track(); }
                    else if (mx >= main_w - 190 && mx <= main_w - 110) { kr_queue_toggle_shuffle(ST, now_ms()); }
                    else if (mx >= main_w - 100 && mx <= main_w - 30) { show_queue = !show_queue; }
                }
                // Queue drawer clicks
                if (show_queue && mx >= main_w) {
                    uint64_t cnt = kr_queue_count(ST);
                    for (uint64_t s = 0; s < cnt; s++) {
                        float iy = 78.0f + (float)s * 44.0f;
                        if (my >= iy && my <= iy + 40.0f) {
                            if (mx >= (float)win_w - 74.0f && mx < (float)win_w - 44.0f) {
                                kr_queue_move(ST, s, 0); // Up
                            } else if (mx >= (float)win_w - 44.0f && mx < (float)win_w - 14.0f) {
                                kr_queue_move(ST, s, 1); // Down
                            } else {
                                kr_queue_jump(ST, s);
                                load_current_track();
                            }
                            break;
                        }
                    }
                }
                // Click a lyric line to seek to it
                if (mx < main_w && my < bar_y && kr_lyrics_count(ST) > 0) {
                    float scroll_f = (float)kr_anim_scroll_fp(ST) / 65536.0f;
                    float center_y = (bar_y) * 0.46f;
                    float line_step = 56.0f;
                    uint64_t lcnt = kr_lyrics_count(ST);
                    for (uint64_t i = 0; i < lcnt; i++) {
                        float ly = center_y + ((float)i - scroll_f) * line_step;
                        if (fabsf(my - (ly - 12.0f)) < 24.0f) {
                            seek_to_ms((int64_t)kr_lyrics_time_ms(ST, i));
                            break;
                        }
                    }
                }
            }
        }

        // Tick KernRift animation & palette engine + smooth queue drawer slide
        uint64_t t_now = now_ms();
        uint64_t dt = t_now - last_t;
        last_t = t_now;
        float q_tgt = show_queue ? 1.0f : 0.0f;
        float dt_f = (dt > 100 ? 100.0f : (float)dt) / 1000.0f;
        queue_anim += (q_tgt - queue_anim) * fminf(1.0f, dt_f * 12.0f);
        if (fabsf(q_tgt - queue_anim) < 0.002f) queue_anim = q_tgt;
        uint64_t pos_ms = get_pos_ms();
        uint64_t dur_ms = get_dur_ms();
        kr_anim_tick(ST, dt, pos_ms);

        // Render frame
        glViewport(0, 0, win_w, win_h);
        glMatrixMode(GL_PROJECTION);
        glLoadIdentity();
        glOrtho(0, win_w, win_h, 0, -1, 1);
        glMatrixMode(GL_MODELVIEW);
        glLoadIdentity();
        glEnable(GL_BLEND);
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);

        // 1. Spicy-Lyrics Animated Blurred Fluid Background
        if (g_bg_prog) {
            float r0,g0,b0, r1,g1,b1, r2,g2,b2;
            unpack_rgb(kr_palette_rgb(ST, 0), &r0, &g0, &b0);
            unpack_rgb(kr_palette_rgb(ST, 1), &r1, &g1, &b1);
            unpack_rgb(kr_palette_rgb(ST, 2), &r2, &g2, &b2);
            glUseProgram_p(g_bg_prog);
            glUniform1f_p(glGetUniformLocation_p(g_bg_prog, "u_time"), (float)(t_now - start_t) / 1000.0f);
            glUniform2f_p(glGetUniformLocation_p(g_bg_prog, "u_res"), (float)win_w, (float)win_h);
            glUniform1f_p(glGetUniformLocation_p(g_bg_prog, "u_energy"), g_rms_energy);
            glUniform3f_p(glGetUniformLocation_p(g_bg_prog, "u_c0"), r0, g0, b0);
            glUniform3f_p(glGetUniformLocation_p(g_bg_prog, "u_c1"), r1, g1, b1);
            glUniform3f_p(glGetUniformLocation_p(g_bg_prog, "u_c2"), r2, g2, b2);
            draw_rect(0, 0, (float)win_w, (float)win_h, 1, 1, 1, 1);
            glUseProgram_p(0);
        } else {
            glClearColor(0.05f, 0.04f, 0.09f, 1.0f);
            glClear(GL_COLOR_BUFFER_BIT);
        }

        float q_w = 310.0f * queue_anim;
        float main_w = (float)win_w - q_w;
        float bar_y = (float)win_h - 92.0f;

        // 2. Synced Lyrics Stage (Spicy Lyrics style, scissored & auto-fit to main_w)
        glEnable(GL_SCISSOR_TEST);
        glScissor(0, (int)(win_h - (int)bar_y), (int)main_w, (int)bar_y);
        if (sync_mode) {
            draw_rect(0, 0, main_w, 34.0f, 0.55f, 0.16f, 0.78f, 0.85f);
            char smsg[128];
            snprintf(smsg, sizeof(smsg), "SYNC MODE (%llu/%llu): Press ENTER right as each line starts  |  Press L to save .lrc",
                     (unsigned long long)(sync_idx + 1), (unsigned long long)kr_lyrics_count(ST));
            draw_text(&font16, 20.0f, 22.0f, 0.95f, 1.0f, 1.0f, 1.0f, 1.0f, smsg);
        }
        if (kr_queue_count(ST) == 0) {
            const char *msg = "Drop .mp3 + .txt/.lrc files into ./tracks/ or pass paths on CLI";
            float tw = measure_text(&font24, msg, 1.0f);
            draw_text(&font24, (main_w - tw) * 0.5f, bar_y * 0.48f, 1.0f, 0.9f, 0.9f, 0.95f, 0.85f, msg);
        } else if (kr_lyrics_count(ST) == 0) {
            uint64_t tid = kr_queue_slot_track(ST, kr_queue_cur_slot(ST));
            const char *title = (const char *)(uintptr_t)kr_queue_title(ST, tid);
            float tw = measure_text(&font32, title, 1.2f);
            draw_text(&font32, (main_w - tw) * 0.5f, bar_y * 0.46f, 1.2f, 1.0f, 1.0f, 1.0f, 0.95f, title);
            const char *sub = "(No .lrc or .txt lyrics file found alongside this MP3)";
            float sw = measure_text(&font16, sub, 1.0f);
            draw_text(&font16, (main_w - sw) * 0.5f, bar_y * 0.46f + 42.0f, 1.0f, 0.8f, 0.8f, 0.9f, 0.55f, sub);
        } else {
            float scroll_f = sync_mode ? (float)sync_idx : ((float)kr_anim_scroll_fp(ST) / 65536.0f);
            int64_t active = sync_mode ? (int64_t)sync_idx : kr_anim_active_line(ST);
            float center_y = bar_y * 0.46f;
            float line_step = 56.0f;
            uint64_t lcnt = kr_lyrics_count(ST);

            float r0,g0,b0;
            unpack_rgb(kr_palette_rgb(ST, 0), &r0, &g0, &b0);
            float max_lyric_w = fmaxf(200.0f, main_w - 116.0f);

            for (uint64_t i = 0; i < lcnt; i++) {
                float dist = (float)i - scroll_f;
                float ly = center_y + dist * line_step;
                if (ly < 38.0f || ly > bar_y - 18.0f) continue;

                const char *line = (const char *)(uintptr_t)kr_lyrics_text(ST, i);
                bool is_active = ((int64_t)i == active);

                // Edge fade near top and bottom
                float edge = 1.0f;
                if (ly < 110.0f) edge = (ly - 38.0f) / 72.0f;
                else if (ly > bar_y - 95.0f) edge = (bar_y - 18.0f - ly) / 77.0f;
                if (edge < 0.0f) edge = 0.0f;

                float lx = 58.0f;
                if (is_active) {
                    float base_sc = 1.12f;
                    float raw_w = measure_text(&font32, line, base_sc * 1.08f);
                    if (raw_w > max_lyric_w && raw_w > 1.0f) base_sc *= (max_lyric_w / raw_w);
                    draw_spicy_active_line(&font32, lx, ly, base_sc, i, pos_ms, dur_ms, g_rms_energy, edge, r0, g0, b0, line);
                } else {
                    float adist = fabsf(dist);
                    float base_a = (dist < 0.0f) ? 0.24f : fmaxf(0.16f, 0.56f - adist * 0.13f);
                    float sc = 0.90f;
                    float raw_w = measure_text(&font32, line, sc);
                    if (raw_w > max_lyric_w && raw_w > 1.0f) sc *= (max_lyric_w / raw_w);
                    draw_text(&font32, lx, ly, sc, 1.0f, 1.0f, 1.0f, base_a * edge, line);
                }
            }
        }
        // Top-right retractable Queue toggle pill
        draw_rect(main_w - 112.0f, 14.0f, 96.0f, 30.0f, 0.08f, 0.06f, 0.14f, 0.62f);
        draw_text(&font16, main_w - 98.0f, 34.0f, 0.92f, 0.92f, 0.90f, 1.0f, 0.88f, show_queue ? "HIDE >>" : "<< QUEUE");
        glDisable(GL_SCISSOR_TEST);

        // 3. Bottom Frosted Control Bar
        draw_rect(0, bar_y, main_w, 92.0f, 0.05f, 0.04f, 0.09f, 0.72f);
        draw_rect(0, bar_y, main_w, 1.0f, 1.0f, 1.0f, 1.0f, 0.12f);

        // Progress Bar
        float pb_x = 40.0f, pb_w = main_w - 80.0f, pb_y = bar_y + 16.0f;
        draw_rect(pb_x, pb_y, pb_w, 5.0f, 1.0f, 1.0f, 1.0f, 0.18f);
        float frac = (dur_ms > 0) ? ((float)pos_ms / (float)dur_ms) : 0.0f;
        if (frac > 1.0f) frac = 1.0f;
        draw_rect(pb_x, pb_y, pb_w * frac, 5.0f, 0.85f, 0.72f, 1.0f, 0.95f);

        // Now playing title & timestamps
        if (kr_queue_count(ST) > 0) {
            uint64_t tid = kr_queue_slot_track(ST, kr_queue_cur_slot(ST));
            const char *title = (const char *)(uintptr_t)kr_queue_title(ST, tid);
            draw_text(&font24, 40.0f, bar_y + 62.0f, 0.88f, 1.0f, 1.0f, 1.0f, 0.95f, title);
        }
        char t_cur[32], t_tot[32], t_lbl[128];
        fmt_time(pos_ms, t_cur, sizeof(t_cur));
        fmt_time(dur_ms, t_tot, sizeof(t_tot));
        snprintf(t_lbl, sizeof(t_lbl), "%s / %s   VOL %d%%", t_cur, t_tot, (int)(g_volume * 100.0f + 0.5f));
        draw_text(&font16, 40.0f, bar_y + 82.0f, 0.95f, 0.82f, 0.80f, 0.92f, 0.70f, t_lbl);

        // Transport Controls (Center)
        float cx = main_w * 0.5f;
        draw_text(&font24, cx - 88.0f, bar_y + 64.0f, 0.9f, 0.9f, 0.9f, 1.0f, 0.85f, "<<");
        draw_text(&font24, cx - 18.0f, bar_y + 64.0f, 1.0f, 1.0f, 1.0f, 1.0f, 1.0f, g_playing ? "||" : ">");
        draw_text(&font24, cx + 56.0f, bar_y + 64.0f, 0.9f, 0.9f, 0.9f, 1.0f, 0.85f, ">>");

        // Right Toggles (Shuffle, Loop ∞, Queue)
        bool shuf = kr_queue_is_shuffle(ST) != 0;
        draw_text(&font16, main_w - 185.0f, bar_y + 62.0f, 1.0f,
                  shuf ? 0.78f : 0.75f, shuf ? 0.52f : 0.75f, shuf ? 1.0f : 0.82f, shuf ? 1.0f : 0.55f,
                  shuf ? "SHUF ON" : "SHUF");
        draw_text(&font16, main_w - 95.0f, bar_y + 62.0f, 1.0f, 0.9f, 0.9f, 1.0f, 0.85f,
                  show_queue ? "QUEUE*" : "QUEUE");

        // 4. Right Retractable Infinite Circular Queue Drawer
        if (queue_anim > 0.01f) {
            float q_panel_w = 310.0f;
            draw_rect(main_w, 0, q_panel_w, (float)win_h, 0.04f, 0.03f, 0.07f, 0.82f);
            draw_rect(main_w, 0, 1.0f, (float)win_h, 1.0f, 1.0f, 1.0f, 0.12f);
            draw_text(&font24, main_w + 18.0f, 40.0f, 0.92f, 1.0f, 1.0f, 1.0f, 0.95f, "QUEUE  (LOOP ALL)");
            draw_text(&font16, main_w + 18.0f, 62.0f, 0.85f, 0.75f, 0.72f, 0.88f, 0.6f, "Click to play  |  ^ v reorder");

            uint64_t cnt = kr_queue_count(ST);
            uint64_t cur_slot = kr_queue_cur_slot(ST);
            for (uint64_t s = 0; s < cnt; s++) {
                float iy = 78.0f + (float)s * 44.0f;
                if (iy + 40.0f > (float)win_h - 10.0f) break;
                bool is_cur = (s == cur_slot);
                if (is_cur) {
                    draw_rect(main_w + 10.0f, iy, q_panel_w - 20.0f, 38.0f, 0.65f, 0.38f, 0.95f, 0.28f);
                } else {
                    draw_rect(main_w + 10.0f, iy, q_panel_w - 20.0f, 38.0f, 1.0f, 1.0f, 1.0f, 0.04f);
                }
                uint64_t tid = kr_queue_slot_track(ST, s);
                const char *title = (const char *)(uintptr_t)kr_queue_title(ST, tid);
                char row[64];
                snprintf(row, sizeof(row), "%llu. %.20s", (unsigned long long)(s + 1), title);
                draw_text(&font16, main_w + 20.0f, iy + 25.0f, 0.98f,
                          1.0f, 1.0f, 1.0f, is_cur ? 1.0f : 0.72f, row);
                draw_text(&font16, main_w + q_panel_w - 64.0f, iy + 25.0f, 0.95f, 0.8f, 0.8f, 0.95f, 0.65f, "^");
                draw_text(&font16, main_w + q_panel_w - 36.0f, iy + 25.0f, 0.95f, 0.8f, 0.8f, 0.95f, 0.65f, "v");
            }
        }

        glXSwapBuffers(dpy, win);
        usleep(14000); // ~60-70 FPS
    }

    pthread_join(audio_tid, NULL);
    pthread_join(mpris_tid, NULL);
    pthread_mutex_lock(&g_audio_mtx);
    free(g_audio.pcm);
    pthread_mutex_unlock(&g_audio_mtx);
    p_mpg123_exit();
    glXMakeCurrent(dpy, None, NULL);
    glXDestroyContext(dpy, glc);
    XDestroyWindow(dpy, win);
    XCloseDisplay(dpy);
    return 0;
}
